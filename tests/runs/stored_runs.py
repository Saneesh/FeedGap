"""Builders for run records used by the run store and report tests.

Every field has a default, so a test names only what it is about.
"""

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from types import MappingProxyType
from typing import Any

from feedgap.shop.agent import Outcome, RunRecord, Step, ToolCallRecord
from feedgap.shop.pick import Pick

START = datetime(2026, 12, 21, 9, 0, tzinfo=UTC)


def tool_call(name: str, result: str = '{"ok": true}', **args: Any) -> ToolCallRecord:
    return ToolCallRecord(name=name, args=MappingProxyType(args), result=result)


def a_step(*calls: ToolCallRecord, **fields: Any) -> Step:
    step = Step(
        reply_id="reply-1",
        started_at=START,
        duration_seconds=1.25,
        finish_reason="tool_calls",
        text="",
        tool_calls=calls,
        input_tokens=1200,
        output_tokens=60,
        reasoning_tokens=None,
        cache_read_tokens=None,
        cost=None,
        attempts=1,
        rate_limit_wait_seconds=0.0,
        cached=False,
    )
    return replace(step, **fields)


def a_run(*steps: Step, **fields: Any) -> RunRecord:
    record = RunRecord(
        run_id="run-1",
        trace_id=None,
        mission_id="family-dishwasher",
        provider="groq",
        model="openai/gpt-oss-20b",
        prompt_id="shopper/v1",
        prompt_fingerprint="0" * 64,
        tools_fingerprint="1" * 64,
        code_version="0.1.0",
        price_version=None,
        started_at=START,
        outcome=Outcome.NO_PICK,
        pick=None,
        error=None,
        steps=steps,
        runner="agent",
        persona_id=None,
        persona_fingerprint=None,
        batch_id=None,
        repeat=None,
        merchant_id="demo",
        feed_fingerprint=None,
    )
    return replace(record, **fields)


def picked_run(run_id: str = "run-1", **fields: Any) -> RunRecord:
    """A search, read and pick run with costs and reasoning tokens on every step."""
    steps = (
        a_step(
            tool_call("search_products", '{"results": []}', category="dishwasher"),
            reasoning_tokens=40,
            cache_read_tokens=1000,
            cost=Decimal("0.00047"),
        ),
        a_step(
            tool_call("get_product", product_id="DW-008"),
            reply_id=None,
            duration_seconds=2.5,
            reasoning_tokens=0,
            cost=Decimal("0.0006"),
        ),
        a_step(
            tool_call("submit_pick", "accepted", product_id="DW-008", reasons="Quiet."),
            finish_reason=None,
            text="Done.",
            reasoning_tokens=12,
            cost=Decimal("0.00012"),
        ),
    )
    pick = Pick(product_id="DW-008", confirmed=("noise: 44 dB",), reasons="Quiet.")
    record = a_run(
        *steps,
        run_id=run_id,
        trace_id="ab" * 16,
        price_version="2026-12-22",
        outcome=Outcome.PICKED,
        pick=pick,
    )
    return replace(record, **fields)
