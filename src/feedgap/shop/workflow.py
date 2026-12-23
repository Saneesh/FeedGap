"""The workflow shopper: code fixes the order of the steps, and the model only plans and decides.

Where the agent (`agent.py`) lets the model choose every tool call, the workflow runs the same
steps every time: plan the search (one model call), search and read listings (code), then pick
(one model call). It is cheaper and predictable, but can't adapt, for example by searching again
with other words. The swarm runs both on the same feed to measure what each one loses (design
decision 8).

This module holds the prompt's two sections and the plan step's `make_plan` tool.

Libraries:
- `langchain-core`'s `@tool` turns a function into a tool the model can call, with a JSON schema
  built from its arguments.
"""

import json
import re

from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from feedgap.prompts.loader import Prompt, PromptError
from feedgap.shop.filters import Filter, filter_problem
from feedgap.shop.tools import ToolResult, describe_validation
from feedgap.shop.view import FeedView

WORKFLOW_PROMPT_ID = "workflow/v1"

# The headings that split the workflow prompt, in the order the steps use them.
_SECTIONS = ("Plan", "Decide")
# `re.MULTILINE` makes `^` match at the start of every line, not only the first.
_HEADING = re.compile(r"^## (?P<name>.+)$", re.MULTILINE)


def workflow_sections(prompt: Prompt) -> tuple[str, str]:
    """The plan and decide system texts: each section, after the text before the first heading.

    The opening text is shared, so both steps describe the shopper the same way. Raises
    `PromptError` naming any section the prompt lacks.
    """
    headings = list(_HEADING.finditer(prompt.text))
    opening = prompt.text[: headings[0].start()].strip() if headings else prompt.text.strip()
    sections: dict[str, str] = {}
    # `zip(headings, headings[1:] + [None])` pairs each heading with the next one, or None for
    # the last, so each section runs up to the next heading or the end of the text.
    for heading, following in zip(headings, [*headings[1:], None], strict=True):
        end = following.start() if following else len(prompt.text)
        sections[heading["name"].strip()] = prompt.text[heading.end() : end].strip()
    missing = [name for name in _SECTIONS if not sections.get(name)]
    if missing:
        listed = ", ".join(f"'## {name}'" for name in missing)
        raise PromptError(f"Prompt {prompt.id!r} has no {listed} section.")
    plan, decide = (f"{opening}\n\n{sections[name]}".strip() for name in _SECTIONS)
    return plan, decide


class SearchPlan(BaseModel):
    """The plan step's answer: where to search, the filters, and words for a text search."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    category: str = Field(description="The product category, such as 'dishwasher'.")
    filters: tuple[Filter, ...] = Field(
        default=(),
        description="One filter for each requirement with a number, such as width at most 45 cm.",
    )
    words: str = Field(
        min_length=1, description="A few words from the request, such as 'slim quiet'."
    )


def plan_problem(plan: SearchPlan, view: FeedView) -> str | None:
    """Why `plan` can't be searched in `view`, or None when it can.

    The checks are the ones `search_products` makes, so an accepted plan never fails there.
    """
    pack = view.packs.get(plan.category)
    if pack is None:
        return f"Unknown category {plan.category!r}. Known: {', '.join(sorted(view.packs))}."
    for index, condition in enumerate(plan.filters, start=1):
        problem = filter_problem(condition, pack)
        if problem is not None:
            return f"Filter {index}: {problem}"
    return None


def make_plan_tool(view: FeedView) -> BaseTool:
    """The plan step's one tool. Its result says whether the plan can be searched in `view`."""

    # `args_schema=SearchPlan` makes the plan's fields, with their descriptions, the arguments.
    @tool("make_plan", args_schema=SearchPlan)
    def make_plan(category: str, words: str, filters: tuple[Filter, ...] = ()) -> str:
        """Plan the search: the category, a filter for each requirement, and search words."""
        problem = plan_problem(SearchPlan(category=category, filters=filters, words=words), view)
        return _text({"error": problem} if problem else {"accepted": True})

    # A plan that doesn't match the schema is an error result too, as for the agent's tools.
    return make_plan.model_copy(update={"handle_validation_error": _invalid})


def _text(result: ToolResult) -> str:
    return json.dumps(result, ensure_ascii=False)


def _invalid(error: ValidationError) -> str:
    return _text({"error": f"Invalid arguments: {describe_validation(error)}."})
