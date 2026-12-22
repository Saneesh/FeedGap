"""Tracing setup: an exporter only when tracing is on, and a run that never waits on Phoenix."""

import json
import socket
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from feedgap.telemetry.logs import log_to_file
from feedgap.telemetry.settings import TelemetrySettings
from feedgap.telemetry.tracing import PROJECT_NAME, Tracing, setup_tracing

ON = TelemetrySettings(
    tracing=True, traces_endpoint="http://127.0.0.1:6006/v1/traces", log_level="info"
)
OFF = TelemetrySettings(tracing=False, traces_endpoint=ON.traces_endpoint, log_level="info")


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail any test that opens a network connection."""

    def refuse_connection(*args: Any, **kwargs: Any) -> socket.socket:
        raise AssertionError("tracing setup tests must not open a network connection")

    monkeypatch.setattr(socket, "socket", refuse_connection)
    monkeypatch.setattr(socket, "create_connection", refuse_connection)


class FailingExporter(SpanExporter):
    """Fails every export, as the OTLP exporter does when Phoenix isn't running."""

    def __init__(self, *, raises: bool = False, delay: float = 0.0) -> None:
        self.raises = raises
        self.delay = delay
        self.calls = 0

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        self.calls += 1
        time.sleep(self.delay)
        if self.raises:
            raise ConnectionError("Connection refused")
        return SpanExportResult.FAILURE


def _emit_spans(tracing: Tracing, count: int = 3) -> None:
    tracer = tracing.provider.get_tracer("test")
    for index in range(count):
        tracer.start_span(f"span-{index}").end()


def test_tracing_off_adds_no_exporter_but_still_gives_trace_ids() -> None:
    tracing = setup_tracing(OFF)

    with tracing.provider.get_tracer("test").start_as_current_span("run") as span:
        assert span.get_span_context().trace_id != 0
    tracing.close()

    assert tracing.exporter is None


def test_tracing_on_adds_an_otlp_http_exporter_for_the_endpoint() -> None:
    tracing = setup_tracing(ON)

    assert tracing.exporter is not None
    assert tracing.exporter.endpoint == ON.traces_endpoint
    assert isinstance(tracing.exporter.inner, OTLPSpanExporter)
    # Shut down without sending anything: closing the exporter opens no connection.
    tracing.exporter.shutdown()


def test_resource_names_the_feedgap_project() -> None:
    tracing = setup_tracing(OFF)

    attributes = tracing.provider.resource.attributes
    assert attributes["openinference.project.name"] == PROJECT_NAME == "feedgap"
    assert attributes["service.name"] == "feedgap"


def test_spans_reach_the_exporter_when_closed() -> None:
    collected = InMemorySpanExporter()
    tracing = setup_tracing(ON, exporter=collected)

    _emit_spans(tracing)
    tracing.close()

    assert [span.name for span in collected.get_finished_spans()] == ["span-0", "span-1", "span-2"]


@pytest.mark.parametrize("raises", [False, True])
def test_failed_exports_give_exactly_one_warning(raises: bool) -> None:
    warnings: list[str] = []
    failing = FailingExporter(raises=raises)
    tracing = setup_tracing(ON, exporter=failing, warn=warnings.append, max_batch_size=1)

    _emit_spans(tracing)
    tracing.close()

    assert failing.calls >= 2
    assert len(warnings) == 1
    assert ON.traces_endpoint in warnings[0]
    assert "uvx --from arize-phoenix phoenix serve" in warnings[0]


def test_close_returns_within_its_limit_when_the_export_hangs() -> None:
    hanging = FailingExporter(delay=3.0)
    tracing = setup_tracing(ON, exporter=hanging, warn=lambda message: None, close_limit=0.3)

    _emit_spans(tracing)
    started = time.perf_counter()
    tracing.close()

    assert time.perf_counter() - started < 1.0


def test_the_default_close_limit_is_five_seconds() -> None:
    assert Tracing.DEFAULT_CLOSE_LIMIT == 5.0


def test_default_warning_also_logs_trace_export_failed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    log = tmp_path / "feedgap.log.jsonl"
    with log_to_file(log, "info"):
        tracing = setup_tracing(ON, exporter=FailingExporter())
        _emit_spans(tracing)
        tracing.close()

    lines = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert [line["event"] for line in lines] == ["trace_export_failed"]
    assert lines[0]["level"] == "warning"
    assert lines[0]["endpoint"] == ON.traces_endpoint
    assert ON.traces_endpoint in capsys.readouterr().err
