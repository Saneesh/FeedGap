"""Tests for what `feedgap shop` keeps after a run: the stored run, its log lines and its trace.

Spans are collected in memory by swapping the command's `setup_tracing` for one with an in-memory
exporter, the same way the other shop tests swap in the scripted model.
"""

import json
import re
from collections.abc import Sequence
from pathlib import Path

import pytest
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from scripted_model import ScriptedChatModel, tool_reply
from test_run_cost import PRICES
from test_shop_cli import MISSION, PICK, SEARCH, refuse_model, runner, use_model
from typer.testing import Result

from feedgap import cli
from feedgap.runs.store import RunStore
from feedgap.telemetry.settings import TelemetrySettings
from feedgap.telemetry.tracing import Tracing, setup_tracing

ENDPOINT = "http://127.0.0.1:6006/v1/traces"

# Every test here runs in an empty folder with tracing off and no network (see conftest.py).
pytestmark = pytest.mark.usefixtures("no_network", "isolated")


class FailingExporter(SpanExporter):
    """An exporter whose every export fails, as when Phoenix isn't running."""

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        return SpanExportResult.FAILURE


def trace_with(monkeypatch: pytest.MonkeyPatch, exporter: SpanExporter) -> None:
    """Make the command trace with tracing on, sending spans to `exporter`."""

    def setup(settings: TelemetrySettings) -> Tracing:
        on = TelemetrySettings(tracing=True, traces_endpoint=ENDPOINT, log_level="info")
        return setup_tracing(on, exporter=exporter)

    monkeypatch.setattr(cli, "setup_tracing", setup)


def run_picking_mission(monkeypatch: pytest.MonkeyPatch, feed: Path, *args: str) -> Result:
    monkeypatch.setattr(cli, "load_shipped_prices", lambda: PRICES)
    model = ScriptedChatModel(
        replies=[
            tool_reply(SEARCH, input_tokens=900, output_tokens=40),
            tool_reply(PICK, input_tokens=1100, output_tokens=60),
        ]
    )
    use_model(monkeypatch, model)
    return runner.invoke(cli.app, ["shop", MISSION, "--feed", str(feed), *args])


def printed(result: Result, label: str) -> str:
    match = re.search(rf"^{label}:\s+(\S+)$", result.stdout, flags=re.MULTILINE)
    assert match is not None, result.stdout
    return match.group(1)


@pytest.mark.usefixtures("configured")
def test_the_run_is_saved_logged_and_traced(
    monkeypatch: pytest.MonkeyPatch, feed: Path, tmp_path: Path
) -> None:
    exporter = InMemorySpanExporter()
    trace_with(monkeypatch, exporter)
    store = tmp_path / "runs" / "runs.sqlite"

    result = run_picking_mission(monkeypatch, feed, "--store", str(store))

    assert result.exit_code == 0, result.output
    run_id = printed(result, "Run ID")
    trace_id = printed(result, "Trace ID")
    # (900 × 0.50 + 40 × 2.00) / 1M + (1100 × 0.50 + 60 × 2.00) / 1M = 0.00053 + 0.00067.
    assert "Cost:     $0.0012" in result.stdout

    saved = RunStore.open(store).load(run_id)
    assert saved.trace_id == trace_id
    assert len(saved.steps) == 2

    lines = [
        json.loads(line) for line in (store.parent / "feedgap.log.jsonl").read_text().splitlines()
    ]
    events = [line["event"] for line in lines if line["run_id"] == run_id]
    assert events[0] == "run_started"
    assert events[-1] == "run_finished"
    assert all(line["trace_id"] == trace_id for line in lines if line["run_id"] == run_id)

    spans = exporter.get_finished_spans()
    assert spans
    contexts = [span.context for span in spans]
    assert {format(c.trace_id, "032x") for c in contexts if c is not None} == {trace_id}
    assert None not in contexts


@pytest.mark.usefixtures("configured")
def test_the_default_store_is_under_data_runs(
    monkeypatch: pytest.MonkeyPatch, feed: Path, tmp_path: Path
) -> None:
    result = run_picking_mission(monkeypatch, feed)

    assert result.exit_code == 0, result.output
    store = tmp_path / "data" / "runs" / "runs.sqlite"
    assert RunStore.open(store).run_ids() == (printed(result, "Run ID"),)
    assert (store.parent / "feedgap.log.jsonl").is_file()


@pytest.mark.usefixtures("configured")
def test_a_run_that_cant_be_saved_is_printed_then_exits_1(
    monkeypatch: pytest.MonkeyPatch, feed: Path, tmp_path: Path
) -> None:
    # A folder where the store file should be: SQLite can't open it.
    folder = tmp_path / "runs.sqlite"
    folder.mkdir()

    result = run_picking_mission(monkeypatch, feed, "--store", str(folder))

    assert result.exit_code == 1
    assert "Outcome:  picked" in result.stdout
    assert "Run ID:" in result.stdout
    assert str(folder) in result.stderr


@pytest.mark.usefixtures("configured")
def test_a_failing_exporter_gives_one_warning_and_changes_nothing_else(
    monkeypatch: pytest.MonkeyPatch, feed: Path, tmp_path: Path
) -> None:
    trace_with(monkeypatch, FailingExporter())
    store = tmp_path / "runs.sqlite"

    result = run_picking_mission(monkeypatch, feed, "--store", str(store))

    assert result.exit_code == 0, result.output
    assert "Outcome:  picked" in result.stdout
    assert RunStore.open(store).run_ids() == (printed(result, "Run ID"),)
    assert result.stderr.count("Couldn't send traces") == 1
    assert ENDPOINT in result.stderr


@pytest.mark.usefixtures("configured")
def test_a_bad_telemetry_setting_fails_before_any_model(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    monkeypatch.setenv("FEEDGAP_TRACING", "maybe")
    refuse_model(monkeypatch)

    result = runner.invoke(cli.app, ["shop", MISSION, "--feed", str(feed)])

    assert result.exit_code == 1
    assert "FEEDGAP_TRACING" in result.output
