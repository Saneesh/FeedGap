"""Tests for the response cache: the same call within a repeat is answered from a SQLite file."""

from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

import pytest
from fake_clock import FakeClock
from fake_model import PRICE, FakeModel, context, reply
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

from feedgap.gateway.cache import ResponseCache, cache_key
from feedgap.gateway.gateway import Gateway
from feedgap.gateway.rate_limit import RateLimiter

MESSAGES = [SystemMessage("You are a shopper."), HumanMessage("A 45 cm dishwasher.")]


def _gateway(tmp_path: Path) -> Gateway:
    return Gateway(cache=ResponseCache(tmp_path / "cache" / "responses.sqlite"))


def test_the_same_call_twice_reaches_the_model_once(tmp_path: Path) -> None:
    gateway = _gateway(tmp_path)
    model = FakeModel([reply("first", input_tokens=1200, output_tokens=80)])

    first = gateway.call(model, MESSAGES, context(repeat=1), PRICE)
    second = gateway.call(model, MESSAGES, context(repeat=1), PRICE)

    assert len(model.received) == 1
    assert first.cached is False
    assert second.cached is True
    assert second.reply.text == "first"
    assert second.cost == Decimal(0)
    assert second.attempts == 0
    assert second.rate_limit_wait_seconds == 0
    # The cached step keeps the reply's own token counts, so a cached batch isn't mistaken for a
    # small one.
    assert (second.tokens.input, second.tokens.output) == (1200, 80)


def test_another_repeat_is_not_a_hit(tmp_path: Path) -> None:
    gateway = _gateway(tmp_path)
    model = FakeModel([reply("one"), reply("two")])

    gateway.call(model, MESSAGES, context(repeat=1), PRICE)
    second = gateway.call(model, MESSAGES, context(repeat=2), PRICE)

    assert len(model.received) == 2
    assert second.cached is False


def test_without_a_cache_the_model_is_called_twice() -> None:
    model = FakeModel([reply(), reply()])

    Gateway().call(model, MESSAGES, context(), PRICE)
    Gateway().call(model, MESSAGES, context(), PRICE)

    assert len(model.received) == 2


def test_the_cache_survives_reopening_its_file(tmp_path: Path) -> None:
    _gateway(tmp_path).call(FakeModel([reply("kept")]), MESSAGES, context(), PRICE)
    model = FakeModel([])

    result = _gateway(tmp_path).call(model, MESSAGES, context(), PRICE)

    assert result.reply.text == "kept"
    assert model.received == []


def test_a_cache_hit_takes_no_room_in_the_rate_limit(tmp_path: Path) -> None:
    clock = FakeClock()
    limiter = RateLimiter(rpm=1, tpm=1_000_000, clock=clock, sleep=clock.sleep)
    gateway = Gateway(cache=ResponseCache(tmp_path / "c.sqlite"), limiter=limiter)
    model = FakeModel([reply()])

    gateway.call(model, MESSAGES, context(), PRICE)
    hit = gateway.call(model, MESSAGES, context(), PRICE)

    assert hit.cached is True
    assert clock.slept == []


def test_a_cached_reply_keeps_its_tool_calls(tmp_path: Path) -> None:
    gateway = _gateway(tmp_path)
    asked = AIMessage(
        content="",
        tool_calls=[{"name": "get_product", "args": {"product_id": "DW-001"}, "id": "c1"}],
        usage_metadata={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
    )
    gateway.call(FakeModel([asked]), MESSAGES, context(), PRICE)

    hit = gateway.call(FakeModel([]), MESSAGES, context(), PRICE)

    assert hit.reply.tool_calls[0]["args"] == {"product_id": "DW-001"}


def test_message_ids_and_provider_metadata_dont_change_the_key() -> None:
    def history(reply_id: str, fingerprint: str) -> list[BaseMessage]:
        return [
            *MESSAGES,
            AIMessage(
                content="",
                id=reply_id,
                tool_calls=[{"name": "list_fields", "args": {}, "id": "c1"}],
                response_metadata={"system_fingerprint": fingerprint},
            ),
            ToolMessage(content="{}", tool_call_id="c1"),
        ]

    first = cache_key(history("run-a", "fp_1"), context(), {"temperature": 0})
    second = cache_key(history("run-b", "fp_2"), context(), {"temperature": 0})

    assert first == second


@pytest.mark.parametrize(
    "change",
    [
        lambda: cache_key([*MESSAGES, HumanMessage("more")], context(), {"temperature": 0}),
        lambda: cache_key(MESSAGES, context(repeat=3), {"temperature": 0}),
        lambda: cache_key(MESSAGES, context(), {"temperature": 0.7}),
    ],
)
def test_messages_repeat_and_call_settings_each_change_the_key(change: Callable[[], str]) -> None:
    assert change() != cache_key(MESSAGES, context(), {"temperature": 0})


# The reasoning effort changes the reply, and what it costs, so replies made at different efforts
# must never answer for each other.


def test_low_and_high_effort_give_different_keys() -> None:
    low = cache_key(MESSAGES, context(reasoning_effort="low"), {"temperature": 0})
    high = cache_key(MESSAGES, context(reasoning_effort="high"), {"temperature": 0})

    assert low != high


def test_no_effort_is_hashed_as_null_so_it_differs_from_any_set_effort() -> None:
    unset = cache_key(MESSAGES, context(), {"temperature": 0})

    for effort in ("low", "medium", "high"):
        assert unset != cache_key(MESSAGES, context(reasoning_effort=effort), {"temperature": 0})
    # Saying "no effort" in the settings is the same call as leaving it out: both hash as null.
    assert unset == cache_key(MESSAGES, context(), {"temperature": 0, "reasoning_effort": None})


def test_the_same_messages_at_another_effort_are_not_a_hit(tmp_path: Path) -> None:
    gateway = _gateway(tmp_path)
    model = FakeModel([reply("low"), reply("high")])

    gateway.call(model, MESSAGES, context(reasoning_effort="low"), PRICE)
    second = gateway.call(model, MESSAGES, context(reasoning_effort="high"), PRICE)

    assert len(model.received) == 2
    assert second.cached is False
