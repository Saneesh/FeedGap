"""Tracing setup: a tracer for every run, and an exporter to Phoenix when tracing is on.

A tracer always exists, so every run has a trace ID that its record and log lines share, even
with `FEEDGAP_TRACING=off`. "Off" only means no exporter: the spans are made and then dropped.

Phoenix not running must never fail or slow down a run. Spans are sent from a background thread
(`BatchSpanProcessor`), each export gives up after 5 seconds, a failed export gives one warning
instead of OpenTelemetry's repeated errors, and `close()` waits at most 5 seconds.
"""

import logging
import sys
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import partial
from typing import ClassVar

from openinference.semconv.resource import ResourceAttributes
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import SERVICE_NAME, Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter, SpanExportResult

from feedgap.telemetry.logs import log_event
from feedgap.telemetry.settings import TelemetrySettings
from feedgap.telemetry.spans import SpanTelemetry

PROJECT_NAME = "feedgap"
EXPORT_TIMEOUT_SECONDS = 5.0
START_PHOENIX = "uvx --from arize-phoenix phoenix serve"


def _warn_on_stderr(message: str, *, endpoint: str) -> None:
    # The terminal shows the warning; the log keeps it, with the endpoint, as `trace_export_failed`.
    print(f"Warning: {message}", file=sys.stderr)
    log_event(
        logging.WARNING,
        "trace_export_failed",
        run_id=None,
        trace_id=None,
        endpoint=endpoint,
        message=message,
    )


class WarnOnceExporter(SpanExporter):
    """Wraps an exporter so failed exports never raise and give a single warning."""

    def __init__(self, inner: SpanExporter, endpoint: str, warn: Callable[[str], None]) -> None:
        self.inner = inner
        self.endpoint = endpoint
        self._warn = warn
        self._warned = False

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        try:
            result = self.inner.export(spans)
        # Any error here is a failed export, never a failed run.
        except Exception:
            result = SpanExportResult.FAILURE
        if result is SpanExportResult.FAILURE and not self._warned:
            self._warned = True
            self._warn(
                f"Couldn't send traces to {self.endpoint}. To see them, start Phoenix with "
                f"`{START_PHOENIX}`, or set FEEDGAP_TRACING=off. The run itself is unaffected."
            )
        return result

    def shutdown(self) -> None:
        self.inner.shutdown()

    def force_flush(self, timeout_millis: int = 30_000) -> bool:
        return self.inner.force_flush(timeout_millis)


@dataclass(frozen=True)
class Tracing:
    """The tracer provider for this process, and the exporter when tracing is on."""

    DEFAULT_CLOSE_LIMIT: ClassVar[float] = 5.0

    provider: TracerProvider
    exporter: WarnOnceExporter | None
    close_limit: float = DEFAULT_CLOSE_LIMIT

    @property
    def telemetry(self) -> SpanTelemetry:
        """Telemetry that records runs as spans from this provider."""
        return SpanTelemetry(self.provider.get_tracer("feedgap"))

    def close(self) -> None:
        """Send the spans still waiting, then stop, waiting at most `close_limit` seconds."""
        # The provider's `shutdown` sends what is queued, but has no time limit of its own. Run it
        # on a daemon thread (one that doesn't keep Python running at exit) and wait for it at
        # most `close_limit` seconds; spans not sent by then are dropped.
        closer = threading.Thread(target=self.provider.shutdown, name="feedgap-close", daemon=True)
        closer.start()
        closer.join(self.close_limit)


def setup_tracing(
    settings: TelemetrySettings,
    *,
    exporter: SpanExporter | None = None,
    warn: Callable[[str], None] | None = None,
    close_limit: float = Tracing.DEFAULT_CLOSE_LIMIT,
    max_batch_size: int = 512,
) -> Tracing:
    """Tracing as `settings` say. Tests pass `exporter` to collect spans instead of sending them.

    `warn` receives the one warning for failed exports; by default it goes to the terminal and the
    log.
    """
    # The resource describes who sent the spans; Phoenix files them under the project name.
    resource = Resource.create(
        {SERVICE_NAME: PROJECT_NAME, ResourceAttributes.PROJECT_NAME: PROJECT_NAME}
    )
    provider = TracerProvider(resource=resource)
    if not settings.tracing:
        return Tracing(provider=provider, exporter=None, close_limit=close_limit)
    _silence_exporter_logs()
    inner = exporter or OTLPSpanExporter(
        endpoint=settings.traces_endpoint, timeout=EXPORT_TIMEOUT_SECONDS
    )
    # `partial` fills in the endpoint, giving a function that takes just the message.
    notify = warn or partial(_warn_on_stderr, endpoint=settings.traces_endpoint)
    wrapped = WarnOnceExporter(inner, settings.traces_endpoint, notify)
    batches = BatchSpanProcessor(wrapped, max_export_batch_size=max_batch_size)
    provider.add_span_processor(batches)
    return Tracing(provider=provider, exporter=wrapped, close_limit=close_limit)


def _silence_exporter_logs() -> None:
    # The OTLP exporter logs an error for every failed batch and retry; WarnOnceExporter's single
    # warning replaces them. Child loggers inherit this level.
    logging.getLogger("opentelemetry.exporter.otlp").setLevel(logging.CRITICAL)
