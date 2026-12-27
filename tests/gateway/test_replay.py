"""Replay mode (task 7.2): every call is answered from recorded replies by cache key, never by
the model, with no rate-limit wait, no retry and no API key."""

from decimal import Decimal
from pathlib import Path

import pytest
from fake_model import PRICE, FakeModel, context, reply
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from feedgap.gateway.cache import ResponseCache
from feedgap.gateway.context import CallContext
from feedgap.gateway.gateway import Gateway, Unrecorded
from feedgap.gateway.rate_limit import RateLimiter, Ticket
from feedgap.gateway.retry import RetryPolicy

MESSAGES = [SystemMessage("You are a shopper."), HumanMessage("A 45 cm dishwasher.")]


class NoLimiter(RateLimiter):
    """A rate limit that fails the test if replay ever asks it for room."""

    def __init__(self) -> None:
        super().__init__(rpm=1, tpm=1)

    def acquire(self, estimated_tokens: int) -> Ticket:
        raise AssertionError("replay must not wait for the rate limit")


def no_sleep(seconds: float) -> None:
    raise AssertionError("replay must not wait or retry")


def recorded_gateway(recordings: dict[str, object] | None = None) -> Gateway:
    return Gateway(
        replay={} if recordings is None else recordings,  # pyright: ignore[reportArgumentType]
        limiter=NoLimiter(),
        retry=RetryPolicy(retries=3),
        sleep=no_sleep,
    )


def test_a_recorded_call_returns_its_reply_with_1_attempt_and_todays_cost(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    key = Gateway().call_key(MESSAGES, context(repeat=1))
    gateway = recorded_gateway({key: reply("recorded", input_tokens=1000, output_tokens=100)})
    # An empty script: any call to the model fails the test.
    model = FakeModel([])

    result = gateway.call(model, MESSAGES, context(repeat=1), PRICE)

    assert result.reply.text == "recorded"
    assert result.attempts == 1
    assert result.rate_limit_wait_seconds == 0
    assert result.cached is False
    # 1000 input tokens at $0.50 and 100 output at $2.00 per million.
    assert result.cost == Decimal("0.0007")
    assert model.received == []


def test_the_cost_follows_todays_price_not_the_recorded_one() -> None:
    key = Gateway().call_key(MESSAGES, context(repeat=1))
    gateway = recorded_gateway({key: reply(input_tokens=1000, output_tokens=100)})
    raised = PRICE.model_copy(update={"input": Decimal("0.60")})

    result = gateway.call(FakeModel([]), MESSAGES, context(repeat=1), raised)

    assert result.cost == Decimal("0.0008")


def test_an_unrecorded_call_raises_naming_the_run_and_calls_no_model() -> None:
    model = FakeModel([reply()])

    with pytest.raises(Unrecorded, match="run-7"):
        recorded_gateway().call(model, MESSAGES, context(run_id="run-7"), PRICE)

    assert model.received == []


def test_another_repeat_is_another_call() -> None:
    key = Gateway().call_key(MESSAGES, context(repeat=1))

    with pytest.raises(Unrecorded):
        recorded_gateway({key: reply()}).call(FakeModel([]), MESSAGES, context(repeat=2), PRICE)


def test_every_reply_is_passed_to_the_hook_with_its_key(tmp_path: Path) -> None:
    seen: list[tuple[str, str, str]] = []

    def hook(key: str, call: CallContext, message: AIMessage) -> None:
        seen.append((key, call.run_id, message.text))

    gateway = Gateway(cache=ResponseCache(tmp_path / "responses.sqlite"), on_reply=hook)
    model = FakeModel([reply("live")])
    key = gateway.call_key(MESSAGES, context(repeat=1))

    gateway.call(model, MESSAGES, context(repeat=1), PRICE)
    # The second time it comes from the cache, and is passed on all the same.
    gateway.call(model, MESSAGES, context(repeat=1), PRICE)
    replaying = Gateway(replay={key: reply("replayed")}, on_reply=hook)
    replaying.call(FakeModel([]), MESSAGES, context(run_id="run-2", repeat=1), PRICE)

    assert seen == [(key, "run-1", "live"), (key, "run-1", "live"), (key, "run-2", "replayed")]
