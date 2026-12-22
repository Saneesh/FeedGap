"""Tests for the text `feedgap shop` prints after a run."""

from datetime import UTC, datetime

from feedgap.shop.agent import Outcome, RunRecord, Step, ToolCallRecord
from feedgap.shop.pick import Pick
from feedgap.shop.report import MAX_RESULT_CHARS, run_report

START = datetime(2026, 12, 21, 9, 0, tzinfo=UTC)


def step(*calls: ToolCallRecord, text: str = "") -> Step:
    return Step(
        reply_id=None,
        started_at=START,
        duration_seconds=1.25,
        finish_reason=None,
        text=text,
        tool_calls=calls,
        input_tokens=None,
        output_tokens=None,
        reasoning_tokens=None,
        cache_read_tokens=None,
        cost=None,
        attempts=1,
        rate_limit_wait_seconds=0.0,
        cached=False,
    )


def record(
    *steps: Step, outcome: Outcome, pick: Pick | None = None, error: str | None = None
) -> RunRecord:
    return RunRecord(
        run_id="run-1",
        trace_id=None,
        mission_id="m",
        provider="groq",
        model="test-model",
        prompt_id="shopper/v1",
        prompt_fingerprint="0" * 64,
        tools_fingerprint="1" * 64,
        code_version="0.1.0",
        price_version=None,
        started_at=START,
        outcome=outcome,
        pick=pick,
        error=error,
        steps=steps,
        runner="agent",
        persona_id=None,
        persona_fingerprint=None,
        batch_id=None,
        repeat=None,
        merchant_id="demo",
        feed_fingerprint=None,
    )


def test_a_long_result_is_shortened_and_says_by_how_much() -> None:
    long = "x" * (MAX_RESULT_CHARS + 50)
    lines = run_report(
        record(step(ToolCallRecord("list_fields", {}, long)), outcome=Outcome.STEP_LIMIT)
    )

    shown = next(line for line in lines if line.strip().startswith("->"))
    assert shown.count("x") == MAX_RESULT_CHARS
    assert "(50 more characters)" in shown


def test_a_text_reply_shows_the_text_and_the_reminder() -> None:
    lines = run_report(record(step(text="Let me think."), outcome=Outcome.STEP_LIMIT))

    assert "  says: Let me think." in lines
    assert any("reminder" in line for line in lines)
    assert any("tokens not reported" in line for line in lines)


def test_an_error_run_shows_the_error() -> None:
    lines = run_report(record(outcome=Outcome.ERROR, error="APIError: rate limited"))

    assert "Outcome:  error" in lines
    assert "Error:    APIError: rate limited" in lines


def test_no_pick_says_no_product_and_lists_what_was_unconfirmed() -> None:
    pick = Pick(unconfirmed=("noise",), reasons="No dishwasher lists its noise.")

    lines = run_report(record(outcome=Outcome.NO_PICK, pick=pick))

    assert "Pick:     no product" in lines
    assert "  unconfirmed: noise" in lines
    assert "  reasons:     No dishwasher lists its noise." in lines
