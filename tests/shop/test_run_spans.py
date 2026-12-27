"""The span tree of a run: one AGENT span, an LLM span per model call, a TOOL span per tool call.

Spans are collected in memory: `SimpleSpanProcessor` hands each finished span straight to the
`InMemorySpanExporter`, so the test can read them without any network.
"""

import json

import pytest
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode
from scripted_model import ScriptedChatModel, tool_reply
from test_agent_run import MISSION, MODEL, PICK, PROMPT, READ, SEARCH, fake_clock, fake_timer

from feedgap.shop.agent import RunRecord, run_shopper
from feedgap.shop.view import FeedView
from feedgap.telemetry.spans import SpanTelemetry


@pytest.fixture
def exporter() -> InMemorySpanExporter:
    return InMemorySpanExporter()


def _run(model: ScriptedChatModel, view: FeedView, exporter: InMemorySpanExporter) -> RunRecord:
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    return run_shopper(
        model,
        MODEL,
        PROMPT,
        MISSION,
        view,
        clock=fake_clock(),
        timer=fake_timer(),
        code_version=lambda: "0.1.0",
        telemetry=SpanTelemetry(provider.get_tracer("feedgap")),
    )


def _picked(view: FeedView, exporter: InMemorySpanExporter) -> RunRecord:
    model = ScriptedChatModel(replies=[tool_reply(SEARCH), tool_reply(READ), tool_reply(PICK)])
    return _run(model, view, exporter)


def _kind(span: ReadableSpan) -> object:
    return (span.attributes or {}).get("openinference.span.kind")


def _children(spans: tuple[ReadableSpan, ...], parent: ReadableSpan) -> list[ReadableSpan]:
    parent_id = parent.context.span_id if parent.context else None
    children = [span for span in spans if span.parent and span.parent.span_id == parent_id]
    return sorted(children, key=lambda span: span.start_time or 0)


def _metadata(span: ReadableSpan) -> dict[str, object]:
    return json.loads(str((span.attributes or {})["metadata"]))


def test_run_gives_one_agent_span_with_model_and_tool_spans(
    view: FeedView, exporter: InMemorySpanExporter
) -> None:
    _picked(view, exporter)

    spans = exporter.get_finished_spans()
    roots = [span for span in spans if span.parent is None]
    assert len(roots) == 1
    run_span = roots[0]
    assert run_span.name == "shopper_run"
    assert _kind(run_span) == "AGENT"
    model_spans = _children(spans, run_span)
    assert [span.name for span in model_spans] == ["model_call"] * 3
    assert all(_kind(span) == "LLM" for span in model_spans)
    tool_names = [[tool.name for tool in _children(spans, span)] for span in model_spans]
    assert tool_names == [["search_products"], ["get_product"], ["submit_pick"]]
    assert all(_kind(_children(spans, span)[0]) == "TOOL" for span in model_spans)
    assert len(spans) == 7


def test_record_trace_id_is_the_traces_id(view: FeedView, exporter: InMemorySpanExporter) -> None:
    record = _picked(view, exporter)

    trace_ids = {span.context.trace_id for span in exporter.get_finished_spans() if span.context}
    assert len(trace_ids) == 1
    assert record.trace_id == format(trace_ids.pop(), "032x")


def test_run_span_has_run_mission_prompt_outcome_request_and_pick(
    view: FeedView, exporter: InMemorySpanExporter
) -> None:
    record = _picked(view, exporter)

    run_span = next(span for span in exporter.get_finished_spans() if span.parent is None)
    attributes = run_span.attributes or {}
    assert _metadata(run_span) == {
        "run_id": record.run_id,
        "mission_id": "narrow-dishwasher",
        "prompt_id": "shopper/v1",
        "outcome": "picked",
        "runner": "agent",
        "merchant_id": "demo",
        # Stage 6: the run's step limit. No effort was set, so `reasoning_effort` is left out.
        "max_steps": 8,
    }
    assert attributes["input.value"] == MISSION.request
    assert json.loads(str(attributes["output.value"]))["product_id"] == "DW-001"
    assert run_span.status.status_code is not StatusCode.ERROR


def test_error_run_span_has_error_status_and_text(
    view: FeedView, exporter: InMemorySpanExporter
) -> None:
    model = ScriptedChatModel(replies=[tool_reply(SEARCH), RuntimeError("429 rate limit reached")])

    _run(model, view, exporter)

    spans = exporter.get_finished_spans()
    run_span = next(span for span in spans if span.parent is None)
    assert run_span.status.status_code is StatusCode.ERROR
    assert run_span.status.description == "RuntimeError: 429 rate limit reached"
    assert _metadata(run_span)["outcome"] == "error"
    failed_call = _children(spans, run_span)[-1]
    assert failed_call.status.status_code is StatusCode.ERROR
