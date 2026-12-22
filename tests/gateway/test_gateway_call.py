"""Tests for one call through the gateway, with nothing in the way: no retries, limits or cache."""

from decimal import Decimal

from fake_model import PRICE, FakeModel, context, reply
from langchain_core.messages import HumanMessage
from test_retry import rate_limit

from feedgap.gateway.gateway import Gateway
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
