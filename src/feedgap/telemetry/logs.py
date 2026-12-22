"""Run events as JSON lines, through Python's standard `logging` module.

Each event is one line holding one JSON object, such as:

    {"time": "2026-12-22T09:30:00.250Z", "level": "info", "event": "model_call_finished",
     "run_id": "...", "trace_id": "...", "step": 2, "cost": "0.00047", ...}

One object per line can be filtered by any field with `grep` or `jq`, and the trace ID leads from
a line to its trace in Phoenix. Lines hold only event fields, never settings, so a key can't
reach the log.
"""

import json
import logging
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from feedgap.telemetry.settings import LogLevel

# The log file every command writes, next to the run store.
LOG_FILE_NAME = "feedgap.log.jsonl"

# One logger for all of FeedGap's events. `getLogger` returns the same object for the same name,
# wherever it is called. Without a handler, Python would print warnings and errors to the
# terminal as a last resort; the NullHandler stops that, so events go only where a handler sends
# them.
LOGGER = logging.getLogger("feedgap")
LOGGER.addHandler(logging.NullHandler())

_LEVELS: dict[LogLevel, int] = {
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "warning": logging.WARNING,
    "error": logging.ERROR,
}


def log_event(
    level: int, event: str, *, run_id: str | None, trace_id: str | None, **fields: Any
) -> None:
    """Log one event. `fields` (keyword arguments collected into a dict) become JSON fields."""
    # `extra` adds attributes to the LogRecord, where JsonLineFormatter reads them.
    LOGGER.log(
        level,
        event,
        extra={"event": event, "run_id": run_id, "trace_id": trace_id, "fields": fields},
    )


class JsonLineFormatter(logging.Formatter):
    """Formats each record as one line of JSON."""

    def format(self, record: logging.LogRecord) -> str:
        created = datetime.fromtimestamp(record.created, UTC)
        line: dict[str, Any] = {
            "time": created.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "level": record.levelname.lower(),
            "event": getattr(record, "event", record.getMessage()),
            "run_id": getattr(record, "run_id", None),
            "trace_id": getattr(record, "trace_id", None),
        }
        line |= getattr(record, "fields", {})
        return json.dumps(line, ensure_ascii=False, default=str)


@contextmanager
def log_to_file(path: Path, level: LogLevel) -> Generator[None]:
    """Append FeedGap's events at `level` and above to `path` inside the `with` block."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(path, mode="a", encoding="utf-8")
    handler.setFormatter(JsonLineFormatter())
    previous = LOGGER.level
    LOGGER.setLevel(_LEVELS[level])
    LOGGER.addHandler(handler)
    try:
        yield
    finally:
        LOGGER.removeHandler(handler)
        LOGGER.setLevel(previous)
        handler.close()
