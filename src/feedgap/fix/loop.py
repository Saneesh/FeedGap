"""The Fixer–Critic loop: one fix job through the Fixer, the evidence check and the Critic.

A round is a Fixer call, the evidence check and, when the check passes, a Critic call. When the
check fails or the Critic rejects in round 1, the Fixer gets a second round with every reason; a
job never runs a third (design.md, decision 5). The steps form a LangGraph graph, as the shopper
workflow does:

    fix -> check -> critique -> (refused in round 1: fix again)
     |       |
     |       +-> (failed in round 1: fix again)
     +-> (not found, or the call failed: end)

Each job ends with one outcome: `proposed`, `not_found`, `rejected` or `error`.

Each job is one trace (tracing spec, "One trace per fix job"): a `fix_job` span (kind CHAIN) with a
`model_call` span (kind LLM) for each Fixer or Critic call, labelled with its role and round.

Libraries:
- `opentelemetry` records the spans, with OpenInference attribute names that Phoenix reads.
- `langgraph` builds and runs the graph: each node reads the job's state and returns the keys it
  changes, and conditional edges choose the next node from that state.
- `langchain-core`'s `StructuredTool` turns `SubmitAnswer` and `SubmitVerdict` into tool schemas,
  and `bind_tools(..., tool_choice=...)` makes the model call that one tool.
"""

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.tools import BaseTool, StructuredTool

# langgraph's types reach pyright only partly: see `_graph`.
from langgraph.graph import END, START, StateGraph  # pyright: ignore[reportMissingTypeStubs]
from openinference.semconv.trace import OpenInferenceSpanKindValues, SpanAttributes
from opentelemetry import trace
from opentelemetry.context import Context
from opentelemetry.trace import NoOpTracer, Span, Status, StatusCode, Tracer
from pydantic import BaseModel

from feedgap.catalog.product import Product
from feedgap.config.model_ref import ModelRef
from feedgap.config.roles import Role
from feedgap.config.settings import Settings
from feedgap.fix.claim import Answer, Claim, NotFound
from feedgap.fix.critic import (
    CRITIC_PROMPT_ID,
    SUBMIT_VERDICT,
    SubmitVerdict,
    Verdict,
    critic_messages,
    parse_verdict,
)
from feedgap.fix.evidence import CheckResult, check_claim
from feedgap.fix.fixer import (
    FIXER_PROMPT_ID,
    SUBMIT_ANSWER,
    SubmitAnswer,
    Unreadable,
    fixer_messages,
    parse_answer,
    retry_messages,
)
from feedgap.fix.jobs import FixJob
from feedgap.gateway.budget import BudgetReached
from feedgap.gateway.context import CallContext
from feedgap.gateway.gateway import ChatCall, Gateway
from feedgap.gateway.retry import RateLimited
from feedgap.models.clients import chat_model_for
from feedgap.packs.pack import CategoryPack
from feedgap.packs.units import plain
from feedgap.pricing.prices import ModelPrice, PriceFile
from feedgap.prompts.loader import Prompt, load_prompt
from feedgap.shop.agent import step_of, utc_now
from feedgap.shop.run_context import RunContext
from feedgap.telemetry.attributes import messages_attributes, step_attributes, to_json
from feedgap.telemetry.fingerprints import tools_chars, tools_fingerprint

MAX_ROUNDS = 2
KIND = SpanAttributes.OPENINFERENCE_SPAN_KIND


class Outcome(StrEnum):
    """How a fix job ended."""

    PROPOSED = "proposed"
    NOT_FOUND = "not_found"
    REJECTED = "rejected"
    ERROR = "error"


@dataclass(frozen=True)
class RoleModel:
    """A role's chat model, its reference (for prices and records) and its prompt."""

    model: BaseChatModel
    ref: ModelRef
    prompt: Prompt


@dataclass(frozen=True)
class CallRecord:
    """One Fixer or Critic call: who made it, what it cost and what it answered.

    `answer` is the parsed answer as plain JSON values, so the proposals file can hold it. A value
    the provider didn't report is None, which is not the same as 0.
    """

    role: str
    round: int
    prompt_id: str
    model: str
    started_at: datetime
    duration_seconds: float
    input_tokens: int | None
    output_tokens: int | None
    reasoning_tokens: int | None
    cost: Decimal | None
    attempts: int
    cached: bool
    answer: dict[str, Any]


@dataclass(frozen=True)
class Round:
    """One round: its calls, the evidence check's result, and the Critic's verdict if it ran."""

    number: int
    calls: tuple[CallRecord, ...]
    check: CheckResult | None
    verdict: Verdict | None


@dataclass(frozen=True)
class JobResult:
    """How a job ended, with the claim when it is `proposed`, and every round."""

    job: FixJob
    run_id: str
    outcome: Outcome
    claim: Claim | None
    rounds: tuple[Round, ...]
    error: str | None = None
    trace_id: str | None = None


def role_models(
    settings: Settings,
    chat_model: Callable[[Role, Settings], BaseChatModel] = chat_model_for,
) -> tuple[RoleModel, RoleModel]:
    """The Fixer and the Critic, each with its role's model and prompt.

    Both clients are built with no reasoning effort, whatever `FEEDGAP_REASONING_EFFORT` says:
    that setting is the shopper's, chosen by stage 6's sweep (design.md, decision 10).
    """
    without_effort = replace(settings, reasoning_effort=None)
    return (
        RoleModel(
            model=chat_model(Role.FIXER, without_effort),
            ref=settings.models[Role.FIXER],
            prompt=load_prompt(FIXER_PROMPT_ID),
        ),
        RoleModel(
            model=chat_model(Role.CRITIC, without_effort),
            ref=settings.models[Role.CRITIC],
            prompt=load_prompt(CRITIC_PROMPT_ID),
        ),
    )


def run_fix_job(
    job: FixJob,
    product: Product,
    pack: CategoryPack,
    *,
    fixer: RoleModel,
    critic: RoleModel,
    gateway: Gateway | None = None,
    prices: PriceFile | None = None,
    clock: Callable[[], datetime] = utc_now,
    timer: Callable[[], float] = time.perf_counter,
    tracer: Tracer | None = None,
) -> JobResult:
    """Run one job through at most two rounds, and return how it ended.

    A failed call or the run's budget cap ends the job `error`. `RateLimited`, the provider's
    daily limit, is raised to the caller, which stops the fix run. Without `tracer` no spans are
    recorded, and the result has no trace ID.
    """
    run_id = str(uuid.uuid4())
    spans = tracer or NoOpTracer()
    request = f"{job.product_id} {job.field}"
    with spans.start_as_current_span(
        "fix_job",
        attributes={
            KIND: OpenInferenceSpanKindValues.CHAIN.value,
            SpanAttributes.INPUT_VALUE: request,
        },
    ) as span:
        result = _run(
            job, product, pack, run_id, fixer, critic, gateway, prices, clock, timer, spans, span
        )
        _finish_span(span, result)
    return result


def _run(
    job: FixJob,
    product: Product,
    pack: CategoryPack,
    run_id: str,
    fixer: RoleModel,
    critic: RoleModel,
    gateway: Gateway | None,
    prices: PriceFile | None,
    clock: Callable[[], datetime],
    timer: Callable[[], float],
    tracer: Tracer,
    span: Span,
) -> JobResult:
    """The job inside its span: the graph, run from round 1."""
    answer_tool = submit_answer_tool()
    verdict_tool = submit_verdict_tool()
    steps = _Steps(
        job=job,
        product=product,
        pack=pack,
        fixer=_Caller(
            "fixer", fixer, answer_tool, _context(run_id, fixer.ref, answer_tool, "fixer", job)
        ),
        critic=_Caller(
            "critic",
            critic,
            verdict_tool,
            _context(run_id, critic.ref, verdict_tool, "critic", job),
        ),
        gateway=gateway or Gateway(),
        prices=prices,
        clock=clock,
        timer=timer,
        tracer=tracer,
        # Given explicitly, so each call's span has the job's span as its parent whichever
        # thread langgraph runs the node on.
        parent=trace.set_span_in_context(span),
    )
    first = fixer_messages(fixer.prompt, pack.field(job.field), product)
    final: _State = _graph(steps).invoke(_initial_state(first))
    outcome = final["outcome"]
    assert outcome is not None  # Every path to the graph's end sets an outcome.
    return JobResult(
        job=job,
        run_id=run_id,
        outcome=outcome,
        claim=final["claim"],
        rounds=final["rounds"],
        error=final["error"],
        trace_id=_trace_id(span),
    )


def _finish_span(span: Span, result: JobResult) -> None:
    """The job's outcome on its span, with the claim as its output when one is proposed."""
    job = result.job
    metadata = {
        "run_id": result.run_id,
        "merchant_id": job.merchant_id,
        "product_id": job.product_id,
        "field": job.field,
        "gap_kind": job.gap_kind.value,
        "outcome": result.outcome.value,
    }
    span.set_attribute(SpanAttributes.METADATA, to_json(metadata))
    if result.claim is not None:
        span.set_attribute(SpanAttributes.OUTPUT_VALUE, to_json(_answer_json(result.claim)))
        span.set_attribute(SpanAttributes.OUTPUT_MIME_TYPE, "application/json")
    if result.error is not None:
        span.set_status(Status(StatusCode.ERROR, result.error))


def _trace_id(span: Span) -> str | None:
    """The trace's ID as 32 hex digits, as Phoenix shows it; None when nothing is recorded."""
    context = span.get_span_context()
    return format(context.trace_id, "032x") if context.is_valid else None


class _State(TypedDict):
    """What the job knows so far. Each node returns only the keys it changes."""

    round: int
    messages: tuple[BaseMessage, ...]
    reply: AIMessage | None
    answer: Answer | Unreadable | None
    calls: tuple[CallRecord, ...]
    rounds: tuple[Round, ...]
    outcome: Outcome | None
    claim: Claim | None
    error: str | None


_Update = dict[str, Any]


def _initial_state(messages: tuple[BaseMessage, ...]) -> _State:
    return {
        "round": 1,
        "messages": messages,
        "reply": None,
        "answer": None,
        "calls": (),
        "rounds": (),
        "outcome": None,
        "claim": None,
        "error": None,
    }


@dataclass(frozen=True)
class _Caller:
    """One role ready to call: the model bound to its one tool, and the gateway's context."""

    role: str
    setup: RoleModel
    tool: BaseTool
    context: CallContext

    def bound(self) -> ChatCall:
        # `tool_choice` makes the model call this tool, so each call gets its one answer.
        return self.setup.model.bind_tools([self.tool], tool_choice=self.tool.name)


@dataclass(frozen=True)
class _Called:
    """A call that got a reply, and its record without the answer, filled in once parsed."""

    reply: AIMessage
    record: CallRecord


class _Failed(Exception):
    """A call that failed or met the run's budget cap: the job ends `error` with `message`."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class _Steps:
    """The graph's nodes, with what they share: the job, both roles and the gateway."""

    job: FixJob
    product: Product
    pack: CategoryPack
    fixer: _Caller
    critic: _Caller
    gateway: Gateway
    prices: PriceFile | None
    clock: Callable[[], datetime]
    timer: Callable[[], float]
    tracer: Tracer
    parent: Context

    def fix(self, state: _State) -> _Update:
        """Ask the Fixer; a not found answer ends the job, anything else goes to the check."""
        try:
            called = self._call(self.fixer, state["messages"], state["round"])
        except _Failed as failed:
            return self._error(state, failed.message)
        answer = parse_answer(called.reply)
        record = replace(called.record, answer=_answer_json(answer))
        calls = (*state["calls"], record)
        if isinstance(answer, NotFound):
            return {
                "outcome": Outcome.NOT_FOUND,
                "rounds": (*state["rounds"], _round(state, calls, None, None)),
            }
        return {"reply": called.reply, "answer": answer, "calls": calls}

    def check(self, state: _State) -> _Update:
        """The code-only evidence check. An unreadable answer fails it with its reason."""
        answer = state["answer"]
        result = (
            CheckResult(reasons=(answer.reason,))
            if isinstance(answer, Unreadable)
            else check_claim(answer or NotFound(reason=""), self.product, self.pack, self.job.field)
        )
        if result.passed:
            # Nothing changes: the Critic's node closes the round, as a round that passed.
            return {}
        return self._refused(state, state["calls"], result, None, result.reasons)

    def critique(self, state: _State) -> _Update:
        """Ask the Critic about the checked claim; accept proposes it, reject refuses the round."""
        claim = state["answer"]
        assert isinstance(claim, Claim)  # Only a claim that passed the check reaches the Critic.
        messages = critic_messages(
            self.critic.setup.prompt, self.pack.field(self.job.field), claim, self.product
        )
        try:
            called = self._call(self.critic, messages, state["round"])
        except _Failed as failed:
            return self._error(state, failed.message, CheckResult(reasons=()))
        verdict = parse_verdict(called.reply)
        record = replace(called.record, answer={"accept": verdict.accept, "reason": verdict.reason})
        calls = (*state["calls"], record)
        passed = CheckResult(reasons=())
        if verdict.accept:
            return {
                "outcome": Outcome.PROPOSED,
                "claim": claim,
                "rounds": (*state["rounds"], _round(state, calls, passed, verdict)),
            }
        reasons = (f"The Critic rejected it: {verdict.reason}",)
        return self._refused(state, calls, passed, verdict, reasons)

    def _refused(
        self,
        state: _State,
        calls: tuple[CallRecord, ...],
        check: CheckResult,
        verdict: Verdict | None,
        reasons: tuple[str, ...],
    ) -> _Update:
        """Close a refused round: end the job after round 2, else start round 2 with the reasons."""
        rounds = (*state["rounds"], _round(state, calls, check, verdict))
        if state["round"] >= MAX_ROUNDS:
            return {"outcome": Outcome.REJECTED, "rounds": rounds}
        reply = state["reply"]
        assert reply is not None  # A round is refused only after the Fixer replied.
        return {
            "round": state["round"] + 1,
            "messages": retry_messages(state["messages"], reply, reasons),
            "reply": None,
            "answer": None,
            "calls": (),
            "rounds": rounds,
        }

    def _error(self, state: _State, message: str, check: CheckResult | None = None) -> _Update:
        return {
            "outcome": Outcome.ERROR,
            "error": message,
            "rounds": (*state["rounds"], _round(state, state["calls"], check, None)),
        }

    def _call(self, caller: _Caller, messages: tuple[BaseMessage, ...], number: int) -> _Called:
        """One model call through the gateway, timed and priced."""
        ref = caller.setup.ref
        price = self.prices.price_for(ref.provider, ref.model_id) if self.prices else None
        attributes = {
            KIND: OpenInferenceSpanKindValues.LLM.value,
            SpanAttributes.LLM_MODEL_NAME: ref.model_id,
            SpanAttributes.LLM_PROVIDER: ref.provider,
            SpanAttributes.LLM_PROMPT_TEMPLATE_VERSION: caller.setup.prompt.id,
            **messages_attributes(SpanAttributes.LLM_INPUT_MESSAGES, messages),
        }
        with self.tracer.start_as_current_span(
            "model_call", context=self.parent, attributes=attributes
        ) as span:
            return self._traced_call(caller, messages, number, price, span)

    def _traced_call(
        self,
        caller: _Caller,
        messages: tuple[BaseMessage, ...],
        number: int,
        price: ModelPrice | None,
        span: Span,
    ) -> _Called:
        ref = caller.setup.ref
        started = self.clock()
        before = self.timer()
        try:
            result = self.gateway.call(caller.bound(), messages, caller.context, price)
        except BudgetReached as exc:
            message = f"{exc} Raise FEEDGAP_RUN_BUDGET to allow more."
            span.set_status(Status(StatusCode.ERROR, message))
            raise _Failed(message) from exc
        except RateLimited:
            # A daily limit stops the whole fix run, not just this job: the job isn't written, so
            # running the command again redoes it (fix-loop spec, "A daily limit stops the run").
            raise
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            span.set_status(Status(StatusCode.ERROR, message))
            raise _Failed(message) from exc
        duration = self.timer() - before
        step = step_of(result, started, duration)
        span.set_attributes(messages_attributes(SpanAttributes.LLM_OUTPUT_MESSAGES, [result.reply]))
        span.set_attributes(step_attributes(number, step))
        metadata = {
            "role": caller.role,
            "round": number,
            "prompt_id": caller.setup.prompt.id,
            "attempts": result.attempts,
            "rate_limit_wait_seconds": result.rate_limit_wait_seconds,
            "cached": result.cached,
        }
        span.set_attribute(SpanAttributes.METADATA, to_json(metadata))
        record = CallRecord(
            role=caller.role,
            round=number,
            prompt_id=caller.setup.prompt.id,
            model=f"{ref.provider}:{ref.model_id}",
            started_at=started,
            duration_seconds=duration,
            input_tokens=result.tokens.input,
            output_tokens=result.tokens.output,
            reasoning_tokens=result.tokens.reasoning,
            cost=result.cost,
            attempts=result.attempts,
            cached=result.cached,
            answer={},
        )
        return _Called(reply=result.reply, record=record)


def _round(
    state: _State,
    calls: tuple[CallRecord, ...],
    check: CheckResult | None,
    verdict: Verdict | None,
) -> Round:
    return Round(number=state["round"], calls=calls, check=check, verdict=verdict)


def _answer_json(answer: Answer | Unreadable) -> dict[str, Any]:
    """The Fixer's answer as plain JSON values, for the record."""
    if isinstance(answer, Claim):
        return {
            "found": True,
            "value": str(plain(answer.value)),
            "unit": answer.unit,
            "source": answer.source,
            "quote": answer.quote,
        }
    if isinstance(answer, NotFound):
        return {"found": False, "reason": answer.reason}
    return {"unreadable": answer.reason}


def submit_answer_tool() -> BaseTool:
    """The Fixer's one tool."""
    return _tool(SUBMIT_ANSWER, SubmitAnswer)


def submit_verdict_tool() -> BaseTool:
    """The Critic's one tool."""
    return _tool(SUBMIT_VERDICT, SubmitVerdict)


def _tool(name: str, schema: type[BaseModel]) -> BaseTool:
    """A tool the model is made to call. It never runs: the loop reads the call's arguments."""

    def unused(**_: object) -> str:
        return ""

    return StructuredTool.from_function(
        func=unused, name=name, description=schema.__doc__ or name, args_schema=schema
    )


def _context(run_id: str, ref: ModelRef, tool: BaseTool, runner: str, job: FixJob) -> CallContext:
    """The gateway's context: the job's run ID, labelled with the role as the runner.

    No reasoning effort is sent: the shopper's setting is the shopper's choice (design.md,
    decision 10).
    """
    return CallContext(
        run_id=run_id,
        model=ref,
        tools_fingerprint=tools_fingerprint((tool,)),
        tools_chars=tools_chars((tool,)),
        run=RunContext(
            runner=runner,
            persona_id=None,
            batch_id=None,
            repeat=None,
            merchant_id=job.merchant_id,
        ),
    )


def _graph(steps: _Steps) -> Any:
    """The compiled graph. langgraph's own signatures leave some generic types unresolved, so
    pyright's strict mode can't fully type `add_node` and `compile`; the ignores cover only that."""
    graph = StateGraph(_State)
    graph.add_node("fix", steps.fix)  # pyright: ignore[reportUnknownMemberType]
    graph.add_node("check", steps.check)  # pyright: ignore[reportUnknownMemberType]
    graph.add_node("critique", steps.critique)  # pyright: ignore[reportUnknownMemberType]
    graph.add_edge(START, "fix")
    graph.add_conditional_edges("fix", _after_fix, {"check": "check", END: END})
    graph.add_conditional_edges(
        "check", _after_check, {"critique": "critique", "fix": "fix", END: END}
    )
    graph.add_conditional_edges("critique", _after_critique, {"fix": "fix", END: END})
    return graph.compile()  # pyright: ignore[reportUnknownMemberType]


def _after_fix(state: _State) -> str:
    return END if state["outcome"] else "check"


def _after_check(state: _State) -> str:
    if state["outcome"]:
        return END
    # A refused round resets the answer for the next round; a passed check keeps it.
    return "critique" if state["answer"] is not None else "fix"


def _after_critique(state: _State) -> str:
    return END if state["outcome"] else "fix"
