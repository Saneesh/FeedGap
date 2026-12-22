"""Tests for the prompts that ship with FeedGap."""

import pytest

from feedgap.prompts.loader import load_prompt
from feedgap.shop.agent import SHOPPER_PROMPT_ID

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


V2_TOOLS = ("list_fields", "search_products", "search_text", "get_product", "submit_pick")


def test_shopper_v2_loads_with_its_id() -> None:
    prompt = load_prompt("shopper/v2")

    assert prompt.id == "shopper/v2"
    assert len(prompt.text) > len(load_prompt("shopper/v1").text)


@pytest.mark.parametrize("tool", V2_TOOLS)
def test_shopper_v2_names_all_five_tools(tool: str) -> None:
    assert tool in load_prompt("shopper/v2").text


def test_shopper_v2_says_to_confirm_text_search_finds_by_reading_the_listing() -> None:
    text = load_prompt("shopper/v2").text.lower()

    assert "search_text" in text
    assert "few or no products" in text
    assert "no product" in text


def test_the_shop_default_is_shopper_v2() -> None:
    assert SHOPPER_PROMPT_ID == "shopper/v2"
