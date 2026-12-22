"""Tests for `feedgap shop --persona`, and the persona, runner and merchant in spans and logs."""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from scripted_model import ScriptedChatModel, tool_reply
from test_agent_run import MISSION, MODEL, PICK, PROMPT, READ, SEARCH, fake_clock, fake_timer
from test_shop_cli import refuse_model, runner
from test_shop_records import printed, run_picking_mission

from feedgap import cli
from feedgap.personas import loader as persona_loader
from feedgap.personas.loader import persona_ids, shipped_personas_folder
from feedgap.prompts.loader import Prompt
from feedgap.runs.store import RunStore
from feedgap.shop.agent import RunRecord, run_shopper
from feedgap.shop.view import FeedView
from feedgap.telemetry.logs import log_to_file
from feedgap.telemetry.spans import SpanTelemetry

pytestmark = pytest.mark.usefixtures("no_network", "isolated", "configured")

CAREFUL = Prompt(id="careful/v1", text="Confirm every requirement.")


def test_shop_with_a_persona_prints_and_records_it(
    monkeypatch: pytest.MonkeyPatch, feed: Path, tmp_path: Path
) -> None:
    store = tmp_path / "runs.sqlite"

    result = run_picking_mission(
        monkeypatch, feed, "--persona", "careful/v1", "--store", str(store)
    )

    assert result.exit_code == 0, result.output
    assert printed(result, "Persona") == "careful/v1"
    saved = RunStore.open(store).load(printed(result, "Run ID"))
    assert saved.persona_id == "careful/v1"
    assert saved.runner == "agent"


def test_shop_without_a_persona_prints_none(monkeypatch: pytest.MonkeyPatch, feed: Path) -> None:
    result = run_picking_mission(monkeypatch, feed)

    assert result.exit_code == 0, result.output
    assert printed(result, "Persona") == "none"


def test_an_unknown_persona_fails_naming_every_persona_with_no_model_call(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    refuse_model(monkeypatch)

    result = runner.invoke(
        cli.app, ["shop", "slim-quiet-dishwasher", "--feed", str(feed), "--persona", "picky/v1"]
    )

    assert result.exit_code != 0
    assert "picky/v1" in result.output
    for persona_id in persona_ids():
        assert persona_id in result.output


def test_a_new_persona_folder_is_accepted_with_no_code_change(
    monkeypatch: pytest.MonkeyPatch, feed: Path, tmp_path: Path
) -> None:
    # The shipped personas, with one more folder next to them.
    folder = tmp_path / "personas"
    shutil.copytree(shipped_personas_folder(), folder)
    (folder / "bargain").mkdir()
    (folder / "bargain" / "v1.md").write_text("prompt: bargain/v1\n\nPick the cheapest.\n", "utf-8")
    monkeypatch.setattr(persona_loader, "shipped_personas_folder", lambda: folder)

    result = run_picking_mission(monkeypatch, feed, "--persona", "bargain/v1")

    assert result.exit_code == 0, result.output
    assert printed(result, "Persona") == "bargain/v1"


def _traced(view: FeedView, persona: Prompt | None, log: Path) -> tuple[RunRecord, ReadableSpan]:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    model = ScriptedChatModel(replies=[tool_reply(SEARCH), tool_reply(READ), tool_reply(PICK)])
    with log_to_file(log, "info"):
        record = run_shopper(
            model,
            MODEL,
            PROMPT,
            MISSION,
            view,
            clock=fake_clock(),
            timer=fake_timer(),
            code_version=lambda: "0.1.0",
            telemetry=SpanTelemetry(provider.get_tracer("feedgap")),
            persona=persona,
        )
    run_span = next(span for span in exporter.get_finished_spans() if span.parent is None)
    return record, run_span


def _metadata(span: ReadableSpan) -> dict[str, Any]:
    return json.loads(str((span.attributes or {})["metadata"]))


def _lines(log: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def test_the_run_span_carries_the_persona_runner_and_merchant(
    view: FeedView, tmp_path: Path
) -> None:
    _, span = _traced(view, CAREFUL, tmp_path / "log.jsonl")

    metadata = _metadata(span)
    assert metadata["persona_id"] == "careful/v1"
    assert metadata["runner"] == "agent"
    assert metadata["merchant_id"] == "demo"
    assert "batch_id" not in metadata


def test_a_run_without_a_persona_has_no_persona_on_its_span(view: FeedView, tmp_path: Path) -> None:
    _, span = _traced(view, None, tmp_path / "log.jsonl")

    assert "persona_id" not in _metadata(span)


def test_every_log_line_carries_the_persona_runner_and_merchant(
    view: FeedView, tmp_path: Path
) -> None:
    log = tmp_path / "log.jsonl"

    _traced(view, CAREFUL, log)

    lines = _lines(log)
    assert len(lines) == 8  # run_started, 3 model calls, 3 tool calls, run_finished
    for line in lines:
        assert line["persona_id"] == "careful/v1"
        assert line["runner"] == "agent"
        assert line["merchant_id"] == "demo"
        assert "batch_id" not in line


def test_log_lines_leave_the_persona_out_when_there_is_none(view: FeedView, tmp_path: Path) -> None:
    log = tmp_path / "log.jsonl"

    _traced(view, None, log)

    assert all("persona_id" not in line for line in _lines(log))
    assert all(line["runner"] == "agent" for line in _lines(log))
