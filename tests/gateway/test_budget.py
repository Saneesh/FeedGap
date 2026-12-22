"""Tests for the run budget: a call that could take a run past its cap is never made."""

import math
from decimal import Decimal

import pytest
from fake_model import PRICE, FakeModel, context, reply
from langchain_core.messages import HumanMessage

from feedgap.gateway.budget import BudgetReached, RunBudget, most_call_cost
from feedgap.gateway.estimate import estimated_input_tokens
from feedgap.gateway.gateway import Gateway

MESSAGES = [HumanMessage("A 45 cm dishwasher, please.")]


def test_the_most_a_call_can_cost_is_its_estimated_input_plus_the_output_cap() -> None:
    most = most_call_cost(MESSAGES, tools_chars=300, max_output_tokens=1024, price=PRICE)

    tokens = estimated_input_tokens(MESSAGES, tools_chars=300)
    assert most == (tokens * PRICE.input + 1024 * PRICE.output) / Decimal(1_000_000)
    assert tokens == math.ceil(tokens)


def test_a_call_that_could_pass_the_cap_is_refused_before_it_is_made() -> None:
    # The first call costs $0.0008. The second could cost up to about $0.0002 more, which would
    # take the run past its $0.001 cap, so it isn't made.
    gateway = Gateway(budget=RunBudget(Decimal("0.001")), max_output_tokens=100)
    model = FakeModel([reply(input_tokens=1000, output_tokens=150), reply()])

    first = gateway.call(model, MESSAGES, context(), PRICE)
    with pytest.raises(BudgetReached) as raised:
        gateway.call(model, MESSAGES, context(), PRICE)

    assert first.cost == Decimal("0.0008")
    assert len(model.received) == 1
    assert raised.value.spent == Decimal("0.0008")
    assert raised.value.cap == Decimal("0.001")
    assert "$0.001" in str(raised.value)


def test_each_run_has_its_own_spending() -> None:
    gateway = Gateway(budget=RunBudget(Decimal("0.001")), max_output_tokens=100)
    model = FakeModel([reply(input_tokens=1000, output_tokens=150)] * 2)

    gateway.call(model, MESSAGES, context("run-1"), PRICE)
    other = gateway.call(model, MESSAGES, context("run-2"), PRICE)

    assert other.cost == Decimal("0.0008")


def test_an_unpriced_model_has_no_cap() -> None:
    gateway = Gateway(budget=RunBudget(Decimal(0)))

    result = gateway.call(FakeModel([reply()]), MESSAGES, context(), None)

    assert result.cost is None


def test_check_budget_refuses_without_calling_the_model() -> None:
    gateway = Gateway(budget=RunBudget(Decimal(0)))

    with pytest.raises(BudgetReached):
        gateway.check_budget(MESSAGES, context(), PRICE)
