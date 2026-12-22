"""Telemetry that turns a run into OpenTelemetry spans, with OpenInference attribute names.

OpenTelemetry is the standard way to record traces: a trace is a tree of spans, each a named,
timed piece of work with attributes. OpenInference is a set of attribute names for LLM work
(span kinds, tokens, messages, cost) that Phoenix reads, from `openinference-semantic-conventions`.

The tree for one run:

    shopper_run (AGENT)
    ├── model_call (LLM)       one per step; covers the model call only
    │   └── search_products (TOOL)   one per tool call the reply asked for
    └── model_call (LLM)
        └── submit_pick (TOOL)

A tool span starts after its model call's span has ended, so its parent is set explicitly rather
than taken from the "current" span.

The same calls write the run's log lines (see `logs.py`), so a span and its log line always come
from one place and agree.
"""

import logging
from collections.abc import Generator, Iterable, Sequence
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from decimal import Decimal

from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.messages.tool import ToolCall
from openinference.semconv.trace import OpenInferenceSpanKindValues, SpanAttributes
from opentelemetry import trace
from opentelemetry.trace import Span, Status, StatusCode, Tracer

from feedgap.config.model_ref import ModelRef
from feedgap.pricing.cost import decimal_text, total_cost
from feedgap.prompts.loader import Prompt
from feedgap.shop.agent import RunRecord, Step, ToolCallRecord
from feedgap.shop.missions import Mission
from feedgap.shop.run_context import RunContext
from feedgap.shop.run_telemetry import ModelCallTelemetry, RunTelemetry, ToolCallTelemetry
from feedgap.telemetry.attributes import (
    Attributes,
    messages_attributes,
    step_attributes,
    to_json,
)
from feedgap.telemetry.logs import log_event

KIND = SpanAttributes.OPENINFERENCE_SPAN_KIND


@dataclass(frozen=True)
class _RunIds:
    """What every log line of a run carries: its IDs, and its context (persona, runner, batch,
    merchant), so log lines can be filtered the way the run report filters runs."""

    run_id: str
    trace_id: str
    context: RunContext

    def log(self, level: int, event: str, **fields: object) -> None:
        log_event(
            level,
            event,
            run_id=self.run_id,
            trace_id=self.trace_id,
            **self.context.fields(),
            **fields,
        )


class _ToolCallSpan:
    def __init__(self, span: Span, ids: _RunIds, step_number: int) -> None:
        self._span = span
        self._ids = ids
        self._step_number = step_number

    def finished(self, record: ToolCallRecord, *, is_error: bool) -> None:
        self._ids.log(
            logging.INFO,
            "tool_call_finished",
            step=self._step_number,
            tool=record.name,
            is_error=is_error,
        )
        self._span.set_attribute(SpanAttributes.OUTPUT_VALUE, record.result)
        self._span.set_attribute(SpanAttributes.OUTPUT_MIME_TYPE, "application/json")
        if is_error:
            self._span.set_status(Status(StatusCode.ERROR, "The tool returned an error result."))


class _ModelCallSpan:
    def __init__(self, tracer: Tracer, span: Span, ids: _RunIds, step_number: int) -> None:
        self._tracer = tracer
        self._span = span
        self._ids = ids
        self._step_number = step_number

    def waited(self, wait_seconds: float) -> None:
        self._ids.log(
            logging.INFO, "rate_limit_waited", step=self._step_number, wait_seconds=wait_seconds
        )

    def retried(self, attempt: int, error: str, wait_seconds: float) -> None:
        # A warning, not info: a retry worked out this time, but many of them mean trouble.
        self._ids.log(
            logging.WARNING,
            "model_call_retried",
            step=self._step_number,
            attempt=attempt,
            error=error,
            wait_seconds=wait_seconds,
        )

    def replied(self, reply: AIMessage, step: Step) -> None:
        if step.cached:
            self._ids.log(logging.INFO, "cache_hit", step=self._step_number)
        self._span.set_attributes(messages_attributes(SpanAttributes.LLM_OUTPUT_MESSAGES, [reply]))
        self._span.set_attributes(step_attributes(self._step_number, step))
        self._ids.log(
            logging.INFO,
            "model_call_finished",
            step=self._step_number,
            duration_seconds=step.duration_seconds,
            finish_reason=step.finish_reason,
            input_tokens=step.input_tokens,
            output_tokens=step.output_tokens,
            reasoning_tokens=step.reasoning_tokens,
            cache_read_tokens=step.cache_read_tokens,
            cost=_cost_text(step.cost),
        )

    def failed(self, error: str) -> None:
        self._span.set_status(Status(StatusCode.ERROR, error))
        self._ids.log(logging.ERROR, "model_call_failed", step=self._step_number, error=error)

    @contextmanager
    def tool_call(self, call: ToolCall) -> Generator[ToolCallTelemetry]:
        parent = trace.set_span_in_context(self._span)
        attributes: Attributes = {
            KIND: OpenInferenceSpanKindValues.TOOL.value,
            SpanAttributes.TOOL_NAME: call["name"],
            SpanAttributes.INPUT_VALUE: to_json(call["args"]),
            SpanAttributes.INPUT_MIME_TYPE: "application/json",
        }
        with self._tracer.start_as_current_span(
            call["name"], context=parent, attributes=attributes
        ) as span:
            yield _ToolCallSpan(span, self._ids, self._step_number)


class _RunSpan:
    def __init__(
        self, tracer: Tracer, span: Span, ids: _RunIds, prompt: Prompt, model_ref: ModelRef
    ) -> None:
        self._tracer = tracer
        self._span = span
        self._ids = ids
        self._prompt = prompt
        self._model_ref = model_ref

    @property
    def trace_id(self) -> str | None:
        return self._ids.trace_id

    @contextmanager
    def _model_call(
        self, step_number: int, messages: Sequence[BaseMessage]
    ) -> Generator[ModelCallTelemetry]:
        parent = trace.set_span_in_context(self._span)
        attributes: Attributes = {
            KIND: OpenInferenceSpanKindValues.LLM.value,
            SpanAttributes.LLM_MODEL_NAME: self._model_ref.model_id,
            SpanAttributes.LLM_PROVIDER: self._model_ref.provider,
            SpanAttributes.LLM_PROMPT_TEMPLATE_VERSION: self._prompt.id,
            **messages_attributes(SpanAttributes.LLM_INPUT_MESSAGES, messages),
        }
        with self._tracer.start_as_current_span(
            "model_call", context=parent, attributes=attributes
        ) as span:
            yield _ModelCallSpan(self._tracer, span, self._ids, step_number)

    def model_call(
        self, step_number: int, messages: Sequence[BaseMessage]
    ) -> AbstractContextManager[ModelCallTelemetry]:
        return self._model_call(step_number, messages)

    def budget_reached(
        self, step_number: int, spent: Decimal, cap: Decimal, most_next_call: Decimal
    ) -> None:
        self._ids.log(
            logging.WARNING,
            "budget_reached",
            step=step_number,
            spent=decimal_text(spent),
            cap=decimal_text(cap),
            most_next_call=decimal_text(most_next_call),
        )

    def finished(self, record: RunRecord) -> None:
        metadata = {
            "run_id": record.run_id,
            "mission_id": record.mission_id,
            "prompt_id": record.prompt_id,
            "outcome": record.outcome.value,
            **self._ids.context.fields(),
        }
        self._span.set_attribute(SpanAttributes.METADATA, to_json(metadata))
        if record.pick is not None:
            self._span.set_attribute(SpanAttributes.OUTPUT_VALUE, record.pick.model_dump_json())
            self._span.set_attribute(SpanAttributes.OUTPUT_MIME_TYPE, "application/json")
        if record.error is not None:
            self._span.set_status(Status(StatusCode.ERROR, record.error))
        self._ids.log(
            logging.INFO,
            "run_finished",
            outcome=record.outcome.value,
            steps=len(record.steps),
            input_tokens=_sum(step.input_tokens for step in record.steps),
            output_tokens=_sum(step.output_tokens for step in record.steps),
            reasoning_tokens=_sum(step.reasoning_tokens for step in record.steps),
            cost=_cost_text(total_cost(step.cost for step in record.steps)),
        )


class SpanTelemetry:
    """Telemetry that records each run as one trace, using `tracer`."""

    def __init__(self, tracer: Tracer) -> None:
        self._tracer = tracer

    @contextmanager
    def _run(
        self,
        run_id: str,
        mission: Mission,
        prompt: Prompt,
        model_ref: ModelRef,
        context: RunContext,
    ) -> Generator[RunTelemetry]:
        attributes = {
            KIND: OpenInferenceSpanKindValues.AGENT.value,
            SpanAttributes.INPUT_VALUE: mission.request,
        }
        with self._tracer.start_as_current_span("shopper_run", attributes=attributes) as span:
            # Trace IDs are 128-bit numbers; the usual text form is 32 hex digits, as Phoenix
            # shows them.
            ids = _RunIds(run_id, format(span.get_span_context().trace_id, "032x"), context)
            ids.log(
                logging.INFO,
                "run_started",
                mission_id=mission.id,
                prompt_id=prompt.id,
                provider=model_ref.provider,
                model=model_ref.model_id,
            )
            yield _RunSpan(self._tracer, span, ids, prompt, model_ref)

    def run(
        self,
        run_id: str,
        mission: Mission,
        prompt: Prompt,
        model_ref: ModelRef,
        context: RunContext,
    ) -> AbstractContextManager[RunTelemetry]:
        return self._run(run_id, mission, prompt, model_ref, context)


def _cost_text(cost: Decimal | None) -> str | None:
    # As text, so the log keeps the exact decimal rather than a rounded float.
    return None if cost is None else decimal_text(cost)


def _sum(counts: Iterable[int | None]) -> int | None:
    """The sum of the counts that were reported; None when none were."""
    known = [count for count in counts if count is not None]
    return sum(known) if known else None
