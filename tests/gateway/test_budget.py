"""Tests for the run budget: a call that could take a run past its cap is never made."""

import base64
import math
from dataclasses import replace
from decimal import Decimal

import pytest
from fake_model import PRICE, FakeModel, context, reply
from langchain_core.messages import BaseMessage, HumanMessage

from feedgap.config.model_ref import ModelRef
from feedgap.gateway.budget import BudgetReached, RunBudget, most_call_cost
from feedgap.gateway.estimate import estimated_input_tokens
from feedgap.gateway.gateway import Gateway
from feedgap.pricing.prices import ModelPrice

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


# Images (stage 8): the budget takes what one image counts as from the call's model.

QWEN = ModelRef(provider="groq", model_id="qwen/qwen3.8-27b")
QWEN_PRICE = ModelPrice(input=Decimal("0.80"), cached_input=Decimal("0.80"), output=Decimal("4.00"))


def _spec_image_call() -> list[BaseMessage]:
    data = base64.b64encode(b"\x89" * 30_000).decode("ascii")
    image = {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{data}"}}
    return [HumanMessage([{"type": "text", "text": "Copy the text of this image."}, image])]


def test_a_vision_call_is_bounded_by_the_models_image_tokens_not_the_image_data() -> None:
    # By characters, a 30 KB image could cost about $0.015 with the output cap, so a $0.01 cap would
    # refuse it. At Qwen's 2,048 tokens an image, the bound is about $0.006.
    gateway = Gateway(budget=RunBudget(Decimal("0.01")), max_output_tokens=1024)
    vision_context = replace(context(), model=QWEN)

    gateway.check_budget(_spec_image_call(), vision_context, QWEN_PRICE)

    by_characters = most_call_cost(
        _spec_image_call(), tools_chars=0, max_output_tokens=1024, price=QWEN_PRICE
    )
    assert by_characters > Decimal("0.01")


def test_a_model_that_reads_no_images_keeps_the_character_bound() -> None:
    gateway = Gateway(budget=RunBudget(Decimal("0.01")), max_output_tokens=1024)

    with pytest.raises(BudgetReached):
        gateway.check_budget(_spec_image_call(), context(), QWEN_PRICE)
