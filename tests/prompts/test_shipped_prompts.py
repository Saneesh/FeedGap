"""Tests for the prompts that ship with FeedGap."""

import pytest

from feedgap.prompts.loader import load_prompt

SHOPPER_TOOLS = ("list_fields", "search_products", "get_product", "submit_pick")


def test_shipped_shopper_prompt_loads() -> None:
    prompt = load_prompt("shopper/v1")

    assert prompt.id == "shopper/v1"
    assert len(prompt.text) > 200


@pytest.mark.parametrize("tool", SHOPPER_TOOLS)
def test_shopper_prompt_names_every_tool(tool: str) -> None:
    assert tool in load_prompt("shopper/v1").text


def test_shopper_prompt_says_it_may_pick_nothing() -> None:
    text = load_prompt("shopper/v1").text.lower()

    assert "no product" in text
