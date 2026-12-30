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

An image job (stage 8) first transcribes the product's spec image, once, before round 1: the
transcription is round 1's first call, on the `vision` role's model. The Fixer then sees the
transcript too and may quote it as source `image`; such a claim goes to the image Critic, which
reads the image itself, while a claim from the listing's text still goes to the stage 7 Critic. No
image, or an empty transcript, ends the job `not_found` with no Fixer call.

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
from pathlib import Path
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
from feedgap.fix.claim import IMAGE_SOURCE, Answer, Claim, NotFound
from feedgap.fix.critic import (
    CRITIC_PROMPT_ID,
    IMAGE_CRITIC_FORCES_TOOL,
    IMAGE_CRITIC_PROMPT_ID,
    IMAGE_CRITIC_RECORD_ROLE,
    SUBMIT_VERDICT,
    SubmitVerdict,
    Verdict,
    bind_tool,
    critic_messages,
    image_critic_messages,
    parse_verdict,
)
from feedgap.fix.evidence import CheckResult, check_claim
from feedgap.fix.fixer import (
    FIXER_IMAGE_PROMPT_ID,
    FIXER_PROMPT_ID,
    SUBMIT_ANSWER,
    Unreadable,
    answer_schema,
    fixer_messages,
    parse_answer,
    retry_messages,
)
from feedgap.fix.jobs import FixJob
from feedgap.fix.vision import (
    TRANSCRIBER_PROMPT_ID,
    NoImage,
    SpecImage,
    Transcript,
    UnreadableImage,
    parse_transcript,
    spec_image,
    transcription_messages,
)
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
class ImagePass:
    """What an image job needs beyond a text job: the feed (its images are relative to it), the
    transcription on the vision model, and the image Critic on the vision model."""

    feed: Path
    transcriber: RoleModel
    critic: RoleModel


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
    # An image job's image (as the feed names it) and transcript, and why it ended `not_found`
    # with no Fixer answer to say so (no image, or an empty transcript). None in a text job.
    image: str | None = None
    transcript: str | None = None
    reason: str | None = None
    image_job: bool = False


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


@dataclass(frozen=True)
class ImageRoles:
    """An image job's four roles: the Fixer on `fixer/v2`, the stage 7 Critic for text claims,
    and, on the vision role's one model, the transcription and the image Critic."""

    fixer: RoleModel
    critic: RoleModel
    transcriber: RoleModel
    image_critic: RoleModel

    def image_pass(self, feed: Path) -> ImagePass:
        """The image side of a job on `feed`'s products."""
        return ImagePass(feed=feed, transcriber=self.transcriber, critic=self.image_critic)


def image_role_models(
    settings: Settings,
    chat_model: Callable[[Role, Settings], BaseChatModel] = chat_model_for,
) -> ImageRoles:
    """The roles of an image job, built as `role_models` builds the text job's, with no effort.

    The vision client is built once, for both the transcription and the image Critic. Building it
    fails, before any call, when the vision role's model reads no images (`chat_model_for`).
    """
    fixer, critic = role_models(settings, chat_model)
    without_effort = replace(settings, reasoning_effort=None)
    vision = chat_model(Role.VISION, without_effort)
    vision_ref = settings.models[Role.VISION]
    return ImageRoles(
        fixer=replace(fixer, prompt=load_prompt(FIXER_IMAGE_PROMPT_ID)),
        critic=critic,
        transcriber=RoleModel(
            model=vision, ref=vision_ref, prompt=load_prompt(TRANSCRIBER_PROMPT_ID)
        ),
        image_critic=RoleModel(
            model=vision, ref=vision_ref, prompt=load_prompt(IMAGE_CRITIC_PROMPT_ID)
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
    image: ImagePass | None = None,
) -> JobResult:
    """Run one job through at most two rounds, and return how it ended.

    A failed call or the run's budget cap ends the job `error`. `RateLimited`, the provider's
    daily limit, is raised to the caller, which stops the fix run. Without `tracer` no spans are
    recorded, and the result has no trace ID. With `image` it is an image job: the transcription
    comes first, and `fixer` should carry the `fixer/v2` prompt.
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
            job,
            product,
            pack,
            run_id,
            (fixer, critic, image),
            gateway,
            prices,
            clock,
            timer,
            spans,
            span,
        )
        _finish_span(span, result)
    return result


def _run(
    job: FixJob,
    product: Product,
    pack: CategoryPack,
    run_id: str,
    setups: tuple[RoleModel, RoleModel, ImagePass | None],
    gateway: Gateway | None,
    prices: PriceFile | None,
    clock: Callable[[], datetime],
    timer: Callable[[], float],
    tracer: Tracer,
    span: Span,
) -> JobResult:
    """The job inside its span: an image job's transcription, then the graph, run from round 1."""
    fixer, critic, image = setups
    answer_tool = submit_answer_tool(image_job=image is not None)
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
    start = _Start(job=job, run_id=run_id, trace_id=_trace_id(span))
    calls: tuple[CallRecord, ...] = ()
    transcript: Transcript | None = None
    if image is not None:
        read = _read_image(steps, image, verdict_tool, start)
        if isinstance(read, JobResult):
            return read
        steps, transcript, calls = read
    first = fixer_messages(fixer.prompt, pack.field(job.field), product, transcript)
    final: _State = _graph(steps).invoke(_initial_state(first, calls))
    outcome = final["outcome"]
    assert outcome is not None  # Every path to the graph's end sets an outcome.
    return JobResult(
        job=job,
        run_id=run_id,
        outcome=outcome,
        claim=final["claim"],
        rounds=final["rounds"],
        error=final["error"],
        trace_id=start.trace_id,
        image=steps.image.image.name if steps.image else None,
        transcript=transcript.text if transcript else None,
        image_job=image is not None,
    )


@dataclass(frozen=True)
class _Start:
    """What an image job's early end needs to make its result."""

    job: FixJob
    run_id: str
    trace_id: str | None

    def ended(
        self,
        outcome: Outcome,
        rounds: tuple[Round, ...],
        *,
        image: str | None,
        reason: str | None = None,
        error: str | None = None,
    ) -> JobResult:
        return JobResult(
            job=self.job,
            run_id=self.run_id,
            outcome=outcome,
            claim=None,
            rounds=rounds,
            error=error,
            trace_id=self.trace_id,
            image=image,
            reason=reason,
            image_job=True,
        )


def _read_image(
    steps: "_Steps", image: ImagePass, verdict_tool: BaseTool, start: _Start
) -> "JobResult | tuple[_Steps, Transcript, tuple[CallRecord, ...]]":
    """An image job's first step: find the image and transcribe it, before round 1.

    Returns the job's result when it ends here (no image, a failed call, an empty transcript), or
    the steps with the image Critic added, the transcript, and the transcription's record, which
    becomes round 1's first call.
    """
    found = spec_image(steps.product, image.feed)
    if isinstance(found, NoImage):
        return start.ended(Outcome.NOT_FOUND, (), image=None, reason=found.reason)
    transcriber = _Caller(
        "vision",
        image.transcriber,
        None,
        _context(start.run_id, image.transcriber.ref, None, "vision", start.job),
    )
    messages = transcription_messages(image.transcriber.prompt, found)
    try:
        called = steps.call(transcriber, messages, 1)
    except _Failed as failed:
        empty = Round(number=1, calls=(), check=None, verdict=None)
        return start.ended(Outcome.ERROR, (empty,), image=found.name, error=failed.message)
    transcript = parse_transcript(called.reply)
    if isinstance(transcript, UnreadableImage):
        record = replace(called.record, answer={"unreadable": transcript.reason})
        only = Round(number=1, calls=(record,), check=None, verdict=None)
        return start.ended(Outcome.NOT_FOUND, (only,), image=found.name, reason=transcript.reason)
    record = replace(called.record, answer={"lines": len(transcript.text.splitlines())})
    image_critic = _Caller(
        IMAGE_CRITIC_RECORD_ROLE,
        image.critic,
        verdict_tool,
        _context(start.run_id, image.critic.ref, verdict_tool, "critic", start.job),
        forced=IMAGE_CRITIC_FORCES_TOOL,
    )
    with_image = replace(
        steps, image=_ImageSteps(image=found, transcript=transcript, critic=image_critic)
    )
    return with_image, transcript, (record,)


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
    if result.image_job:
        # Text jobs keep stage 7's metadata as it was; image jobs say so, and name their image.
        metadata["pass"] = "image"
        if result.image is not None:
            metadata["image"] = result.image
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


def _initial_state(messages: tuple[BaseMessage, ...], calls: tuple[CallRecord, ...] = ()) -> _State:
    return {
        "round": 1,
        "messages": messages,
        "reply": None,
        "answer": None,
        "calls": calls,
        "rounds": (),
        "outcome": None,
        "claim": None,
        "error": None,
    }


@dataclass(frozen=True)
class _Caller:
    """One role ready to call: the model bound to its one tool, and the gateway's context.

    The transcription has no tool (`tool` None): its reply's text is the transcript. `forced`
    False leaves the model to choose whether to call its tool, for the image Critic if Groq
    refuses a forced tool with an image (critic.py, `IMAGE_CRITIC_FORCES_TOOL`).
    """

    role: str
    setup: RoleModel
    tool: BaseTool | None
    context: CallContext
    forced: bool = True

    def bound(self) -> ChatCall:
        if self.tool is None:
            return self.setup.model
        return bind_tool(self.setup.model, self.tool, forced=self.forced)


@dataclass(frozen=True)
class _ImageSteps:
    """An image job's image, its transcript, and the image Critic ready to call."""

    image: SpecImage
    transcript: Transcript
    critic: _Caller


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
    image: _ImageSteps | None = None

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
            else check_claim(
                answer or NotFound(reason=""),
                self.product,
                self.pack,
                self.job.field,
                self.image.transcript if self.image else None,
            )
        )
        if result.passed:
            # Nothing changes: the Critic's node closes the round, as a round that passed.
            return {}
        return self._refused(state, state["calls"], result, None, result.reasons)

    def critique(self, state: _State) -> _Update:
        """Ask the Critic about the checked claim; accept proposes it, reject refuses the round."""
        claim = state["answer"]
        assert isinstance(claim, Claim)  # Only a claim that passed the check reaches the Critic.
        spec = self.pack.field(self.job.field)
        critic = self.critic
        if self.image is not None and claim.source == IMAGE_SOURCE:
            # A claim from the transcript is judged against the image itself (decision 3).
            critic = self.image.critic
            messages = image_critic_messages(
                critic.setup.prompt, spec, claim, self.product, self.image.image
            )
        else:
            messages = critic_messages(critic.setup.prompt, spec, claim, self.product)
        try:
            called = self._call(critic, messages, state["round"])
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

    def call(self, caller: _Caller, messages: tuple[BaseMessage, ...], number: int) -> _Called:
        """One model call, for a step outside the graph (an image job's transcription)."""
        return self._call(caller, messages, number)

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


def submit_answer_tool(*, image_job: bool = False) -> BaseTool:
    """The Fixer's one tool; in an image job its `source` description names `image` too."""
    return _tool(SUBMIT_ANSWER, answer_schema(image_job=image_job))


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


def _context(
    run_id: str, ref: ModelRef, tool: BaseTool | None, runner: str, job: FixJob
) -> CallContext:
    """The gateway's context: the job's run ID, labelled with the role as the runner.

    No reasoning effort is sent: the shopper's setting is the shopper's choice (design.md,
    decision 10). A call with no tool (the transcription) has an empty tool list.
    """
    tools = (tool,) if tool is not None else ()
    return CallContext(
        run_id=run_id,
        model=ref,
        tools_fingerprint=tools_fingerprint(tools),
        tools_chars=tools_chars(tools),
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
