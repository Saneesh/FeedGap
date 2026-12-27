"""The agent loop: one shopper, one mission, one feed.

The loop is the whole agent. It sends the model the prompt, the customer's request and every
earlier step; runs each tool the model asks for; sends the results back; and repeats until the
model submits a valid pick or the step limit is reached. One step is one model call and the tool
calls it asks for.

Every run returns a `RunRecord`: what was asked, what the model did at each step, how long each
model call took, the tokens it used, and how the run ended.
"""

import json
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from types import MappingProxyType
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.messages.tool import ToolCall
from langchain_core.tools import BaseTool

from feedgap.config.model_ref import ModelRef
from feedgap.gateway.budget import BudgetReached
from feedgap.gateway.context import CallContext
from feedgap.gateway.gateway import CallResult, Gateway
from feedgap.pricing.prices import PriceFile
from feedgap.prompts.loader import Prompt
from feedgap.retrieval.embeddings import Embedder
from feedgap.retrieval.rerank import Reranker
from feedgap.shop.agent_tools import shopper_tools
from feedgap.shop.missions import Mission
from feedgap.shop.pick import Pick
from feedgap.shop.run_context import RunContext
from feedgap.shop.run_telemetry import ModelCallTelemetry, NoTelemetry, Telemetry
from feedgap.shop.view import FeedView
from feedgap.telemetry.code_version import code_version as current_code_version
from feedgap.telemetry.fingerprints import prompt_fingerprint, tools_chars, tools_fingerprint

DEFAULT_MAX_STEPS = 8

# The prompt version the shopper runs with. A new prompt version is a new file and a change here.
SHOPPER_PROMPT_ID = "shopper/v2"

# The heading a persona's text goes under, after the shopper prompt.
PERSONA_HEADING = "## Your shopping style"

# Sent after a reply with no tool call, so a model that starts chatting gets back to work.
REMINDER = (
    "Use the tools to check the catalog, or call submit_pick with your answer. "
    "Reply with a tool call."
)


class Outcome(StrEnum):
    """How a run ended."""

    PICKED = "picked"  # a valid pick naming a product
    NO_PICK = "no_pick"  # a valid pick saying no product meets the request
    STEP_LIMIT = "step_limit"  # the model never submitted a valid pick
    BUDGET = "budget"  # the run's budget cap stopped it before the next model call
    ERROR = "error"  # a model call failed


@dataclass(frozen=True)
class ToolCallRecord:
    """One tool call the model asked for, and the result it was sent back."""

    name: str
    args: Mapping[str, Any]
    result: str


@dataclass(frozen=True)
class Step:
    """One model call and the tool calls it asked for.

    A value is None when the provider didn't report it; for a token count that is not the same as
    0 used. `cost` is in US dollars, None when the model is unpriced or a token count is
    missing. `finish_reason` says why the reply ended: `tool_calls`, `stop`, or `length` when it hit
    the output token cap. `reply_id` is the ID on the reply message (see the design for Groq).
    """

    reply_id: str | None
    started_at: datetime
    duration_seconds: float
    finish_reason: str | None
    text: str
    tool_calls: tuple[ToolCallRecord, ...]
    input_tokens: int | None
    output_tokens: int | None
    reasoning_tokens: int | None
    cache_read_tokens: int | None
    cost: Decimal | None
    # Filled in by the model gateway from stage 5: how many times the call was sent (1 when it
    # worked first time, 0 when the reply came from the cache), how long it waited for the rate
    # limit, and whether the reply came from the response cache.
    attempts: int
    rate_limit_wait_seconds: float
    cached: bool


@dataclass(frozen=True)
class RunRecord:
    """Everything about one run: who ran, what happened at each step, and how it ended.

    The fingerprints and code version tell apart three causes of a change in behaviour: the
    prompt text, the tools' descriptions, and the code. `price_version` names the price file the
    costs came from; None when the run had no prices. `trace_id` links the record to its trace;
    None when the run had no telemetry.

    The run context says which slice of a comparison the run belongs to. `runner` is `agent` or
    `workflow`; the persona fields are None without a persona; `batch_id` and `repeat` are None
    outside a swarm batch. `merchant_id` and `feed_fingerprint` identify the feed searched;
    `feed_fingerprint` is None only for runs stored before stage 5, which didn't record it.
    `reasoning_effort` is None when the run sent none; `max_steps` is its step limit, None only for
    runs stored before stage 6.
    """

    run_id: str
    trace_id: str | None
    mission_id: str
    provider: str
    model: str
    prompt_id: str
    prompt_fingerprint: str
    tools_fingerprint: str
    code_version: str
    price_version: str | None
    started_at: datetime
    outcome: Outcome
    pick: Pick | None
    error: str | None
    steps: tuple[Step, ...]
    runner: str
    persona_id: str | None
    persona_fingerprint: str | None
    batch_id: str | None
    repeat: int | None
    merchant_id: str
    feed_fingerprint: str | None
    reasoning_effort: str | None = None
    max_steps: int | None = None


def utc_now() -> datetime:
    """The current time in UTC."""
    return datetime.now(UTC)


def run_shopper(
    model: BaseChatModel,
    model_ref: ModelRef,
    prompt: Prompt,
    mission: Mission,
    view: FeedView,
    *,
    max_steps: int = DEFAULT_MAX_STEPS,
    prices: PriceFile | None = None,
    clock: Callable[[], datetime] = utc_now,
    timer: Callable[[], float] = time.perf_counter,
    code_version: Callable[[], str] = current_code_version,
    telemetry: Telemetry | None = None,
    embedder: Embedder | None = None,
    reranker: Reranker | None = None,
    persona: Prompt | None = None,
    gateway: Gateway | None = None,
    batch_id: str | None = None,
    repeat: int | None = None,
    raise_on: tuple[type[Exception], ...] = (),
    reasoning_effort: str | None = None,
) -> RunRecord:
    """Run one shopper on `mission` and return the record of the run.

    `clock` gives the wall-clock start times; `timer` measures durations. `time.perf_counter` is a
    monotonic timer: it never jumps when the system clock is adjusted. Tests pass fakes for both,
    and for `code_version`, which otherwise asks git. Each step's cost uses the model's price in
    `prices`; without prices, or for a model the file doesn't list, costs are empty. `telemetry`
    is told about each model call and tool call, for traces and logs; by default nothing is.
    `embedder` and `reranker` make the shopper's `search_text` hybrid and reranked; by default it
    is keyword only. `persona`, a shopping style, is added to the system message after the
    prompt; nothing else about the run changes. Every model call goes through `gateway`; by default
    a plain one that adds nothing. A swarm run passes its `batch_id` and `repeat` number; the
    repeat is part of the cache key, so each repeat makes its own calls. A model-call error of a
    type in `raise_on` is raised instead of ending the run `error`: the swarm stops on a daily rate
    limit and runs the cell again later. `reasoning_effort` is the effort `model` was built with
    (None: none): it goes into each call's cache key and onto the record, so it must match the
    client. (The `*` in the signature makes every parameter after it
    keyword-only.)
    """
    # A random UUID: unique without any coordination, so records from many runs never collide.
    run_id = str(uuid.uuid4())
    started_at = clock()
    tool_list = shopper_tools(view, mission, embedder, reranker)
    tools = {tool.name: tool for tool in tool_list}
    # `bind_tools` returns a model that sends the tools' schemas with every request.
    bound = model.bind_tools(tool_list)
    price = prices.price_for(model_ref.provider, model_ref.model_id) if prices else None
    messages: list[BaseMessage] = [
        SystemMessage(content=system_text(prompt, persona)),
        HumanMessage(content=mission.request),
    ]
    steps: list[Step] = []
    pick: Pick | None = None
    error: str | None = None
    # Set when the gateway refuses a call at the run's budget cap.
    budget_stop: str | None = None
    context = RunContext(
        runner="agent",
        persona_id=persona.id if persona else None,
        batch_id=batch_id,
        repeat=repeat,
        merchant_id=view.merchant_id,
        reasoning_effort=reasoning_effort,
        max_steps=max_steps,
    )

    call_context = CallContext(
        run_id=run_id,
        model=model_ref,
        tools_fingerprint=tools_fingerprint(tool_list),
        tools_chars=tools_chars(tool_list),
        run=context,
        reasoning_effort=reasoning_effort,
    )
    model_gateway = gateway or Gateway()
    reporter = telemetry or NoTelemetry()
    with reporter.run(run_id, mission, prompt, model_ref, context) as run_telemetry:
        for step_number in range(1, max_steps + 1):
            step_start = clock()
            before = timer()
            # A tuple is a snapshot: `messages` grows later, but the telemetry sees this call's.
            try:
                # Checked before the model-call span opens: a call that isn't made has no span.
                model_gateway.check_budget(messages, call_context, price)
            except BudgetReached as exc:
                budget_stop = str(exc)
                run_telemetry.budget_reached(step_number, exc.spent, exc.cap, exc.most_next_call)
                break
            with run_telemetry.model_call(step_number, tuple(messages)) as call_telemetry:
                try:
                    result = model_gateway.call(
                        bound, messages, call_context, price, observer=call_telemetry
                    )
                # Not expected: `check_budget` above already passed this call. Kept so that a
                # budget stop can never be reported as an error.
                except BudgetReached as exc:
                    budget_stop = str(exc)
                    run_telemetry.budget_reached(
                        step_number, exc.spent, exc.cap, exc.most_next_call
                    )
                    break
                # The gateway has already retried what can be retried. Any failure left ends the
                # run cleanly, keeping its steps, rather than losing them in a crash.
                except Exception as exc:
                    error = f"{type(exc).__name__}: {exc}"
                    call_telemetry.failed(error)
                    if isinstance(exc, raise_on):
                        raise
                    break
                reply = result.reply
                step = step_of(result, step_start, timer() - before)
                call_telemetry.replied(reply, step)
            messages.append(reply)
            calls = tuple(run_tool(tools, call, call_telemetry) for call in reply.tool_calls)
            messages.extend(message for message, _ in calls)
            if not calls:
                messages.append(HumanMessage(content=REMINDER))
            # `replace` returns a copy of the frozen step with its tool calls filled in.
            steps.append(replace(step, tool_calls=tuple(record for _, record in calls)))
            pick = accepted_pick(reply.tool_calls, calls)
            if pick is not None:
                break

        record = RunRecord(
            run_id=run_id,
            trace_id=run_telemetry.trace_id,
            mission_id=mission.id,
            provider=model_ref.provider,
            model=model_ref.model_id,
            prompt_id=prompt.id,
            prompt_fingerprint=prompt_fingerprint(prompt.text),
            tools_fingerprint=call_context.tools_fingerprint,
            code_version=code_version(),
            price_version=prices.version if prices else None,
            started_at=started_at,
            outcome=final_outcome(pick, error=error, budget_stop=budget_stop),
            pick=pick,
            error=error or budget_stop,
            steps=tuple(steps),
            runner=context.runner,
            persona_id=context.persona_id,
            persona_fingerprint=prompt_fingerprint(persona.text) if persona else None,
            batch_id=context.batch_id,
            repeat=context.repeat,
            merchant_id=context.merchant_id,
            feed_fingerprint=view.fingerprint,
            reasoning_effort=context.reasoning_effort,
            max_steps=context.max_steps,
        )
        run_telemetry.finished(record)
    return record


def system_text(prompt: Prompt, persona: Prompt | None) -> str:
    """The system message: the shopper prompt, then the persona under its heading if there is one.

    The persona is appended, never woven in, so a run with a persona differs from one without only
    by this ending, and the prompt's own fingerprint still compares runs by prompt.
    """
    if persona is None:
        return prompt.text
    return f"{prompt.text}\n\n{PERSONA_HEADING}\n\n{persona.text}"


def final_outcome(pick: Pick | None, *, error: str | None, budget_stop: str | None) -> Outcome:
    """How the run ended: an error or a budget stop first, else what the shopper did."""
    if error:
        return Outcome.ERROR
    if budget_stop:
        return Outcome.BUDGET
    return _outcome(pick)


def _outcome(pick: Pick | None) -> Outcome:
    if pick is None:
        return Outcome.STEP_LIMIT
    return Outcome.NO_PICK if pick.product_id is None else Outcome.PICKED


def run_tool(
    tools: Mapping[str, BaseTool], call: ToolCall, call_telemetry: ModelCallTelemetry
) -> tuple[ToolMessage, ToolCallRecord]:
    """Run one tool call; the ToolMessage goes back to the model, the record into the step."""
    # Invoked with the whole call (not just its arguments), a tool returns a ToolMessage that
    # carries the call's ID, which is how the model matches each result to its request.
    with call_telemetry.tool_call(call) as tool_telemetry:
        tool = tools.get(call["name"])
        if tool is None:
            known = ", ".join(tools)
            error = {"error": f"There is no tool {call['name']!r}. Your tools: {known}."}
            message = ToolMessage(content=json.dumps(error), tool_call_id=call["id"] or "")
        else:
            message = tool.invoke(call)
        content = str(message.content)
        record = ToolCallRecord(
            name=call["name"], args=MappingProxyType(dict(call["args"])), result=content
        )
        tool_telemetry.finished(record, is_error=is_error_result(content))
    return message, record


def is_error_result(result: str) -> bool:
    """Whether a tool result is an error: every tool reports one as `{"error": "..."}`."""
    try:
        parsed = json.loads(result)
    except json.JSONDecodeError:
        return False
    return isinstance(parsed, dict) and "error" in parsed


def accepted_pick(
    requested: list[ToolCall], calls: tuple[tuple[ToolMessage, ToolCallRecord], ...]
) -> Pick | None:
    """The pick from an accepted `submit_pick` call in this step, if there was one."""
    for call, (_, record) in zip(requested, calls, strict=True):
        if record.name == "submit_pick" and json.loads(record.result).get("accepted") is True:
            return Pick.model_validate(call["args"])
    return None


def step_of(result: CallResult, started_at: datetime, duration: float) -> Step:
    """The step for one gateway call. Its tool calls are added once they have run.

    `duration` is the whole gateway call, including any retries and rate-limit wait; the wait is
    also recorded on its own.
    """
    reply = result.reply
    finish_reason = reply.response_metadata.get("finish_reason")
    return Step(
        reply_id=reply.id,
        started_at=started_at,
        duration_seconds=duration,
        finish_reason=str(finish_reason) if finish_reason is not None else None,
        text=reply.text,
        tool_calls=(),
        input_tokens=result.tokens.input,
        output_tokens=result.tokens.output,
        reasoning_tokens=result.tokens.reasoning,
        cache_read_tokens=result.tokens.cache_read,
        cost=result.cost,
        attempts=result.attempts,
        rate_limit_wait_seconds=result.rate_limit_wait_seconds,
        cached=result.cached,
    )
