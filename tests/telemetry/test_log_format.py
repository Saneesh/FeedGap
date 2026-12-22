import json
import logging
from datetime import UTC, datetime

from feedgap.telemetry.logs import JsonLineFormatter


def _record(level: int = logging.INFO) -> logging.LogRecord:
    record = logging.LogRecord("feedgap", level, __file__, 1, "model_call_finished", None, None)
    record.created = datetime(2026, 12, 22, 9, 30, 0, 250_000, tzinfo=UTC).timestamp()
    record.event = "model_call_finished"
    record.run_id = "run-1"
    record.trace_id = "0af7651916cd43dd8448eb211c80319c"
    record.fields = {"step": 2, "cost": "0.00047", "finish_reason": None}
    return record


def test_formatter_writes_one_json_object_on_one_line() -> None:
    line = JsonLineFormatter().format(_record())

    assert "\n" not in line
    assert json.loads(line) == {
        "time": "2026-12-22T09:30:00.250Z",
        "level": "info",
        "event": "model_call_finished",
        "run_id": "run-1",
        "trace_id": "0af7651916cd43dd8448eb211c80319c",
        "step": 2,
        "cost": "0.00047",
        "finish_reason": None,
    }


def test_level_name_is_lower_case() -> None:
    assert json.loads(JsonLineFormatter().format(_record(logging.ERROR)))["level"] == "error"


def test_a_record_without_event_fields_uses_its_message() -> None:
    record = logging.LogRecord("feedgap", logging.WARNING, __file__, 1, "plain %s", ("text",), None)

    line = json.loads(JsonLineFormatter().format(record))

    assert line["event"] == "plain text"
    assert line["run_id"] is None
