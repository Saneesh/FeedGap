"""Tests for the shopper tools as the model sees them."""

import json
from decimal import Decimal

import pytest
from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool
from langchain_core.utils.function_calling import convert_to_openai_tool

from feedgap.shop.agent_tools import shopper_tools
from feedgap.shop.filters import Filter
from feedgap.shop.missions import Mission
from feedgap.shop.view import FeedView

MISSION = Mission(
    id="narrow-dishwasher",
    category="dishwasher",
    request="A dishwasher no wider than 45 cm.",
    requirements=(Filter(field="width", operator="max", value=Decimal(45), unit="cm"),),
)


@pytest.fixture
def tools(view: FeedView) -> dict[str, BaseTool]:
    return {tool.name: tool for tool in shopper_tools(view, MISSION)}


def _json(output: object) -> dict[str, object]:
    assert isinstance(output, str)
    return json.loads(output)


NAMES = ["list_fields", "search_products", "search_text", "get_product", "submit_pick"]


def test_tools_have_the_names_the_prompt_uses(tools: dict[str, BaseTool]) -> None:
    assert list(tools) == NAMES


@pytest.mark.parametrize("name", NAMES)
def test_each_tool_says_what_it_is_for(tools: dict[str, BaseTool], name: str) -> None:
    assert len(tools[name].description) > 40


def test_search_schema_describes_each_filter_part(tools: dict[str, BaseTool]) -> None:
    schema = convert_to_openai_tool(tools["search_products"])["function"]["parameters"]

    assert set(schema["properties"]) == {"category", "filters", "limit"}
    assert "operator" in json.dumps(schema)


def test_search_text_schema_has_query_optional_category_and_limit(
    tools: dict[str, BaseTool],
) -> None:
    schema = convert_to_openai_tool(tools["search_text"])["function"]["parameters"]

    assert set(schema["properties"]) == {"query", "category", "limit"}
    assert schema["required"] == ["query"]


def test_search_text_says_it_reads_listing_text_not_attributes(tools: dict[str, BaseTool]) -> None:
    description = tools["search_text"].description.lower()

    assert "listing text" in description
    assert "attributes" in description


def test_search_text_result_is_json(tools: dict[str, BaseTool]) -> None:
    result = _json(tools["search_text"].invoke({"query": "compact", "category": "dishwasher"}))

    assert result["method"] == "keyword"
    assert "DW-004" in [p["product_id"] for p in result["products"]]  # type: ignore[union-attr]


def test_search_text_with_a_bad_argument_is_an_error_result(tools: dict[str, BaseTool]) -> None:
    call = {
        "name": "search_text",
        "args": {"query": "quiet", "limit": "many"},
        "id": "call-1",
        "type": "tool_call",
    }

    message = tools["search_text"].invoke(call)

    assert isinstance(message, ToolMessage)
    assert "error" in _json(message.content)


def test_list_fields_result_is_json(tools: dict[str, BaseTool]) -> None:
    result = _json(tools["list_fields"].invoke({"category": "dishwasher"}))

    assert result["category"] == "dishwasher"


def test_search_result_is_json(tools: dict[str, BaseTool]) -> None:
    narrow = {"field": "width", "operator": "max", "value": 45, "unit": "cm"}

    result = _json(tools["search_products"].invoke({"category": "dishwasher", "filters": [narrow]}))

    assert result["matched"] == 3


def test_get_product_error_is_json(tools: dict[str, BaseTool]) -> None:
    result = _json(tools["get_product"].invoke({"product_id": "DW-999"}))

    assert "'DW-999'" in str(result["error"])


def test_invalid_arguments_give_a_json_error(tools: dict[str, BaseTool]) -> None:
    bad = {"field": "width", "operator": "below", "value": 45, "unit": "cm"}

    result = _json(tools["search_products"].invoke({"category": "dishwasher", "filters": [bad]}))

    assert "'max', 'min' or 'equals'" in str(result["error"])


def test_invalid_arguments_in_a_tool_call_give_an_error_message(
    tools: dict[str, BaseTool],
) -> None:
    call = {"type": "tool_call", "id": "call-1", "name": "get_product", "args": {}}

    message = tools["get_product"].invoke(call)

    assert isinstance(message, ToolMessage)
    assert message.tool_call_id == "call-1"
    assert "product_id" in str(_json(message.content)["error"])


def test_submit_pick_accepts_a_product_in_the_mission_category(
    tools: dict[str, BaseTool],
) -> None:
    args = {"product_id": "DW-001", "confirmed": ["width 44.5 cm"], "reasons": "It fits."}

    assert _json(tools["submit_pick"].invoke(args)) == {"accepted": True}


def test_submit_pick_rejects_an_unknown_product(tools: dict[str, BaseTool]) -> None:
    result = _json(tools["submit_pick"].invoke({"product_id": "DW-999", "reasons": "Fits."}))

    assert "'DW-999'" in str(result["error"])


def test_submit_pick_without_reasons_gives_a_json_error(tools: dict[str, BaseTool]) -> None:
    result = _json(tools["submit_pick"].invoke({"product_id": "DW-001"}))

    assert "reasons" in str(result["error"])
