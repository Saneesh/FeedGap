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
"""

from collections.abc import Generator, Sequence
from contextlib import AbstractContextManager, contextmanager

from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.messages.tool import ToolCall
from openinference.semconv.trace import OpenInferenceSpanKindValues, SpanAttributes
from opentelemetry import trace
from opentelemetry.trace import Span, Status, StatusCode, Tracer

from feedgap.config.model_ref import ModelRef
from feedgap.prompts.loader import Prompt
from feedgap.shop.agent import RunRecord, Step, ToolCallRecord
from feedgap.shop.missions import Mission
from feedgap.shop.run_telemetry import ModelCallTelemetry, RunTelemetry, ToolCallTelemetry
from feedgap.telemetry.attributes import (
    Attributes,
    messages_attributes,
    step_attributes,
    to_json,
)

KIND = SpanAttributes.OPENINFERENCE_SPAN_KIND


class _ToolCallSpan:
    def __init__(self, span: Span) -> None:
        self._span = span

    def finished(self, record: ToolCallRecord, *, is_error: bool) -> None:
        self._span.set_attribute(SpanAttributes.OUTPUT_VALUE, record.result)
        self._span.set_attribute(SpanAttributes.OUTPUT_MIME_TYPE, "application/json")
        if is_error:
            self._span.set_status(Status(StatusCode.ERROR, "The tool returned an error result."))


class _ModelCallSpan:
    def __init__(self, tracer: Tracer, span: Span, step_number: int) -> None:
        self._tracer = tracer
        self._span = span
        self._step_number = step_number

    def replied(self, reply: AIMessage, step: Step) -> None:
        self._span.set_attributes(messages_attributes(SpanAttributes.LLM_OUTPUT_MESSAGES, [reply]))
        self._span.set_attributes(step_attributes(self._step_number, step))

    def failed(self, error: str) -> None:
        self._span.set_status(Status(StatusCode.ERROR, error))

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
            yield _ToolCallSpan(span)


class _RunSpan:
    def __init__(self, tracer: Tracer, span: Span, prompt: Prompt, model_ref: ModelRef) -> None:
        self._tracer = tracer
        self._span = span
        self._prompt = prompt
        self._model_ref = model_ref

    @property
    def trace_id(self) -> str | None:
        # Trace IDs are 128-bit numbers; the usual text form is 32 hex digits, as Phoenix shows.
        return format(self._span.get_span_context().trace_id, "032x")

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
            yield _ModelCallSpan(self._tracer, span, step_number)

    def model_call(
        self, step_number: int, messages: Sequence[BaseMessage]
    ) -> AbstractContextManager[ModelCallTelemetry]:
        return self._model_call(step_number, messages)

    def finished(self, record: RunRecord) -> None:
        metadata = {
            "run_id": record.run_id,
            "mission_id": record.mission_id,
            "prompt_id": record.prompt_id,
            "outcome": record.outcome.value,
        }
        self._span.set_attribute(SpanAttributes.METADATA, to_json(metadata))
        if record.pick is not None:
            self._span.set_attribute(SpanAttributes.OUTPUT_VALUE, record.pick.model_dump_json())
            self._span.set_attribute(SpanAttributes.OUTPUT_MIME_TYPE, "application/json")
        if record.error is not None:
            self._span.set_status(Status(StatusCode.ERROR, record.error))


class SpanTelemetry:
    """Telemetry that records each run as one trace, using `tracer`."""

    def __init__(self, tracer: Tracer) -> None:
        self._tracer = tracer

    @contextmanager
    def _run(
        self, run_id: str, mission: Mission, prompt: Prompt, model_ref: ModelRef
    ) -> Generator[RunTelemetry]:
        attributes = {
            KIND: OpenInferenceSpanKindValues.AGENT.value,
            SpanAttributes.INPUT_VALUE: mission.request,
        }
        with self._tracer.start_as_current_span("shopper_run", attributes=attributes) as span:
            yield _RunSpan(self._tracer, span, prompt, model_ref)

    def run(
        self, run_id: str, mission: Mission, prompt: Prompt, model_ref: ModelRef
    ) -> AbstractContextManager[RunTelemetry]:
        return self._run(run_id, mission, prompt, model_ref)
