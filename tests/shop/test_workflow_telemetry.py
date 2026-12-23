"""The workflow's trace and log lines: the agent's shape, with the code's tool calls under the plan.

As in `test_run_spans.py`, spans are collected in memory, with no network.
"""

import json
from pathlib import Path
from typing import Any

from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from scripted_model import ScriptedChatModel
from test_agent_run import MISSION, MODEL, fake_clock, fake_timer
from test_workflow_run import PROMPT, pick, plan, width_at_most

from feedgap.shop.agent import RunRecord
from feedgap.shop.view import FeedView
from feedgap.shop.workflow import run_workflow
from feedgap.telemetry.logs import log_to_file
from feedgap.telemetry.spans import SpanTelemetry


def _run(view: FeedView, provider: TracerProvider) -> RunRecord:
    model = ScriptedChatModel(replies=[plan(width_at_most(45)), pick("DW-001")])
    return run_workflow(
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


def _children(spans: tuple[ReadableSpan, ...], parent: ReadableSpan) -> list[ReadableSpan]:
    parent_id = parent.context.span_id if parent.context else None
    children = [span for span in spans if span.parent and span.parent.span_id == parent_id]
    return sorted(children, key=lambda span: span.start_time or 0)


def test_a_workflow_run_has_the_agents_span_tree_with_code_calls_under_the_plan(
    view: FeedView,
) -> None:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))

    record = _run(view, provider)

    spans = exporter.get_finished_spans()
    [run_span] = [span for span in spans if span.parent is None]
    assert run_span.name == "shopper_run"
    metadata: dict[str, Any] = json.loads(str((run_span.attributes or {})["metadata"]))
    assert metadata["runner"] == "workflow"
    assert metadata["prompt_id"] == "workflow/v1"
    model_spans = _children(spans, run_span)
    assert [span.name for span in model_spans] == ["model_call"] * 2
    tools = [[tool.name for tool in _children(spans, span)] for span in model_spans]
    assert tools == [
        ["make_plan", "search_products", "get_product", "get_product", "get_product"],
        ["submit_pick"],
    ]
    assert run_span.context is not None
    assert record.trace_id == format(run_span.context.trace_id, "032x")


def test_a_workflow_run_logs_the_agents_events(view: FeedView, tmp_path: Path) -> None:
    log = tmp_path / "feedgap.log.jsonl"

    with log_to_file(log, "info"):
        record = _run(view, TracerProvider())

    lines = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert [line["event"] for line in lines] == [
        "run_started",
        "model_call_finished",
        *["tool_call_finished"] * 5,
        "model_call_finished",
        "tool_call_finished",
        "run_finished",
    ]
    assert {line["runner"] for line in lines} == {"workflow"}
    assert {line["run_id"] for line in lines} == {record.run_id}
