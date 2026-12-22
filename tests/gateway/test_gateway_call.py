"""Tests for one call through the gateway, with nothing in the way: no retries, limits or cache."""

from decimal import Decimal

import pytest
from fake_clock import FakeClock
from fake_model import PRICE, FakeModel, context, reply
from langchain_core.messages import HumanMessage
from test_retry import rate_limit

from feedgap.gateway.gateway import Gateway
from feedgap.gateway.rate_limit import RateLimiter
from feedgap.gateway.retry import RetryPolicy
from feedgap.pricing.cost import call_cost


def test_a_call_that_works_first_time_has_one_attempt_no_wait_and_its_cost() -> None:
    model = FakeModel([reply(input_tokens=1000, output_tokens=100)])

    result = Gateway().call(model, [HumanMessage("hello")], context(), PRICE)

    assert result.reply.text == "ok"
    assert result.attempts == 1
    assert result.rate_limit_wait_seconds == 0
    assert result.cached is False
    expected = call_cost(PRICE, input_tokens=1000, output_tokens=100, cache_read_tokens=None)
    assert result.cost == expected == Decimal("0.0007")
    assert model.received == [[HumanMessage("hello")]]


def test_an_unpriced_call_has_no_cost() -> None:
    result = Gateway().call(FakeModel([reply()]), [HumanMessage("hi")], context(), None)

    assert result.cost is None


def test_a_retried_call_records_its_attempts() -> None:
    model = FakeModel([rate_limit(), reply()])
    sleeps: list[float] = []
    gateway = Gateway(
        retry=RetryPolicy(retries=3, max_wait_seconds=60), sleep=sleeps.append, random=lambda: 0
    )

    result = gateway.call(model, [HumanMessage("hi")], context(), PRICE)

    assert result.attempts == 2
    assert sleeps == [1.0]
    assert len(model.received) == 2


def test_a_call_over_the_rate_limit_records_its_wait() -> None:
    clock = FakeClock()
    limiter = RateLimiter(rpm=1, tpm=1_000_000, clock=clock, sleep=clock.sleep)
    gateway = Gateway(limiter=limiter)
    model = FakeModel([reply(), reply()])

    first = gateway.call(model, [HumanMessage("a")], context(), PRICE)
    second = gateway.call(model, [HumanMessage("b")], context(), PRICE)

    assert first.rate_limit_wait_seconds == 0
    assert second.rate_limit_wait_seconds == pytest.approx(60)


def test_each_attempt_counts_as_a_request_against_the_limit() -> None:
    clock = FakeClock()
    limiter = RateLimiter(rpm=1, tpm=1_000_000, clock=clock, sleep=clock.sleep)
    gateway = Gateway(
        limiter=limiter,
        retry=RetryPolicy(retries=1, max_wait_seconds=60),
        sleep=clock.sleep,
        random=lambda: 0,
    )

    result = gateway.call(FakeModel([rate_limit(), reply()]), [HumanMessage("a")], context(), PRICE)

    # The retry backed off 1 s, then waited out the rest of the minute for the limit.
    assert result.attempts == 2
    assert result.rate_limit_wait_seconds == pytest.approx(59)


def test_the_reported_tokens_replace_the_estimate_in_the_window() -> None:
    clock = FakeClock()
    limiter = RateLimiter(rpm=100, tpm=2000, clock=clock, sleep=clock.sleep)
    gateway = Gateway(limiter=limiter)
    model = FakeModel([reply(input_tokens=100, output_tokens=10), reply()])

    gateway.call(model, [HumanMessage("a")], context(), PRICE)
    # Each call is estimated at over 1024 tokens (its output cap), so two estimates don't fit in
    # 2000. The first used only 110, so the second fits at once.
    second = gateway.call(model, [HumanMessage("b")], context(), PRICE)

    assert second.rate_limit_wait_seconds == 0
