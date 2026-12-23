"""Tests for the workflow shopper's prompt and its `make_plan` tool."""

import json
from pathlib import Path

import pytest
from langchain_core.utils.function_calling import convert_to_openai_tool

from feedgap.prompts.loader import Prompt, PromptError, load_prompt
from feedgap.shop.view import FeedView
from feedgap.shop.workflow import WORKFLOW_PROMPT_ID, make_plan_tool, workflow_sections

NARROW = {"field": "width", "operator": "max", "value": 45, "unit": "cm"}


def test_the_workflow_prompt_loads_with_its_id_and_both_sections() -> None:
    prompt = load_prompt(WORKFLOW_PROMPT_ID)

    plan, decide = workflow_sections(prompt)

    assert prompt.id == "workflow/v1"
    assert "make_plan" in plan
    assert "submit_pick" in decide
    # Each section is the text under its heading only.
    assert "## Decide" not in plan
    assert "## Plan" not in decide


def test_a_prompt_missing_a_section_is_refused_naming_it(tmp_path: Path) -> None:
    prompt = Prompt(id="workflow/v9", text="## Plan\n\nMake a plan.")

    with pytest.raises(PromptError, match="## Decide"):
        workflow_sections(prompt)


def test_make_plan_takes_a_category_filters_in_the_filter_shape_and_words(view: FeedView) -> None:
    # `convert_to_openai_tool` gives the schema exactly as `bind_tools` sends it to the model.
    schema = convert_to_openai_tool(make_plan_tool(view))["function"]["parameters"]

    assert set(schema["properties"]) == {"category", "filters", "words"}
    filters = schema["properties"]["filters"]
    assert filters["type"] == "array"
    # The items are the `Filter` model, the same shape `search_products` takes.
    assert set(filters["items"]["properties"]) == {"field", "operator", "value", "unit"}


def test_a_valid_plan_is_accepted(view: FeedView) -> None:
    plan = {"category": "dishwasher", "filters": [NARROW], "words": "slim quiet"}

    result = json.loads(make_plan_tool(view).invoke(plan))

    assert result == {"accepted": True}


def test_a_plan_with_an_unknown_field_is_an_error_result_naming_it(view: FeedView) -> None:
    depth = {"field": "depth_inches", "operator": "max", "value": 24, "unit": "in"}
    plan = {"category": "dishwasher", "filters": [depth], "words": "slim"}

    result = json.loads(make_plan_tool(view).invoke(plan))

    assert "depth_inches" in result["error"]


def test_a_plan_for_an_unknown_category_is_an_error_result(view: FeedView) -> None:
    plan = {"category": "toaster", "filters": [], "words": "toaster"}

    result = json.loads(make_plan_tool(view).invoke(plan))

    assert "toaster" in result["error"]
