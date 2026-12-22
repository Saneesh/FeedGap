"""The JSON log lines a run writes, from the same telemetry as its spans."""

import json
from pathlib import Path
from typing import Any

import pytest
from opentelemetry.sdk.trace import TracerProvider
from scripted_model import ScriptedChatModel, tool_reply
from test_agent_run import MISSION, MODEL, PICK, PROMPT, READ, SEARCH, fake_clock, fake_timer
from test_run_cost import PRICES

from feedgap.shop.agent import RunRecord, run_shopper
from feedgap.shop.view import FeedView
from feedgap.telemetry.logs import log_to_file
from feedgap.telemetry.settings import LogLevel
from feedgap.telemetry.spans import SpanTelemetry


def _run(model: ScriptedChatModel, view: FeedView, log: Path, level: LogLevel) -> RunRecord:
    with log_to_file(log, level):
        return run_shopper(
            model,
            MODEL,
            PROMPT,
            MISSION,
            view,
            prices=PRICES,
            clock=fake_clock(),
            timer=fake_timer(),
            code_version=lambda: "0.1.0",
            telemetry=SpanTelemetry(TracerProvider().get_tracer("feedgap")),
        )


def _lines(log: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def _picked_model() -> ScriptedChatModel:
    return ScriptedChatModel(
        replies=[
            tool_reply(SEARCH, input_tokens=1200, output_tokens=60, cache_read_tokens=1000),
            tool_reply(READ, input_tokens=1000, output_tokens=500, reasoning_tokens=40),
            tool_reply(PICK, input_tokens=800, output_tokens=40),
        ]
    )


def test_picked_run_logs_its_events_in_order(view: FeedView, tmp_path: Path) -> None:
    log = tmp_path / "runs" / "feedgap.log.jsonl"

    record = _run(_picked_model(), view, log, "info")

    lines = _lines(log)
    assert [line["event"] for line in lines] == [
        "run_started",
        "model_call_finished",
        "tool_call_finished",
        "model_call_finished",
        "tool_call_finished",
        "model_call_finished",
        "tool_call_finished",
        "run_finished",
    ]
    assert {line["run_id"] for line in lines} == {record.run_id}
    assert {line["trace_id"] for line in lines} == {record.trace_id}
    assert all(line["level"] == "info" for line in lines)


def test_event_fields(view: FeedView, tmp_path: Path) -> None:
    log = tmp_path / "feedgap.log.jsonl"

    _run(_picked_model(), view, log, "info")

    lines = _lines(log)
    started, first_call, first_tool = lines[0], lines[1], lines[2]
    assert started["mission_id"] == "narrow-dishwasher"
    assert started["prompt_id"] == "shopper/v1"
    assert started["provider"] == "groq"
    assert started["model"] == "test-model"
    assert first_call["step"] == 1
    assert first_call["duration_seconds"] == 2.0
    assert first_call["input_tokens"] == 1200
    assert first_call["output_tokens"] == 60
    assert first_call["cache_read_tokens"] == 1000
    assert first_call["reasoning_tokens"] is None
    assert first_call["cost"] == "0.00047"
    assert first_tool == first_tool | {"step": 1, "tool": "search_products", "is_error": False}
    finished = lines[-1]
    assert finished["outcome"] == "picked"
    assert finished["steps"] == 3
    assert finished["input_tokens"] == 3000
    assert finished["output_tokens"] == 600
    assert finished["reasoning_tokens"] == 40
    assert finished["cost"] == "0.00245"


def test_failed_model_call_logs_an_error_line(view: FeedView, tmp_path: Path) -> None:
    log = tmp_path / "feedgap.log.jsonl"
    model = ScriptedChatModel(replies=[tool_reply(SEARCH), RuntimeError("429 rate limit reached")])

    _run(model, view, log, "info")

    lines = _lines(log)
    failed = next(line for line in lines if line["event"] == "model_call_failed")
    assert failed["level"] == "error"
    assert failed["step"] == 2
    assert failed["error"] == "RuntimeError: 429 rate limit reached"
    assert lines[-1]["event"] == "run_finished"
    assert lines[-1]["outcome"] == "error"


def test_warning_level_hides_a_clean_run(view: FeedView, tmp_path: Path) -> None:
    log = tmp_path / "feedgap.log.jsonl"

    _run(_picked_model(), view, log, "warning")

    assert log.read_text(encoding="utf-8") == ""


def test_two_runs_append_to_one_file(view: FeedView, tmp_path: Path) -> None:
    log = tmp_path / "feedgap.log.jsonl"

    first = _run(_picked_model(), view, log, "info")
    second = _run(_picked_model(), view, log, "info")

    assert {line["run_id"] for line in _lines(log)} == {first.run_id, second.run_id}


def test_api_key_never_reaches_the_log(
    view: FeedView, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "gsk-test-secret-123")
    log = tmp_path / "feedgap.log.jsonl"

    _run(_picked_model(), view, log, "debug")

    assert "gsk-test-secret-123" not in log.read_text(encoding="utf-8")


def test_logging_stops_when_the_block_ends(view: FeedView, tmp_path: Path) -> None:
    log = tmp_path / "feedgap.log.jsonl"
    _run(_picked_model(), view, log, "info")
    size = log.stat().st_size

    run_shopper(
        _picked_model(),
        MODEL,
        PROMPT,
        MISSION,
        view,
        code_version=lambda: "0.1.0",
        telemetry=SpanTelemetry(TracerProvider().get_tracer("feedgap")),
    )

    assert log.stat().st_size == size
