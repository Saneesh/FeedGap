"""Tests for the workflow shopper's run: plan, search, read and decide, with a scripted model."""

import json
from decimal import Decimal
from typing import Any

import pytest
from langchain_core.messages import HumanMessage, SystemMessage
from scripted_model import ScriptedChatModel, tool_reply
from test_agent_run import MISSION, MODEL, fake_clock, fake_timer
from test_run_cost import PRICES

from feedgap.gateway.budget import RunBudget
from feedgap.gateway.gateway import Gateway
from feedgap.pricing.prices import ModelPrice
from feedgap.prompts.loader import Prompt, load_prompt
from feedgap.shop.agent import Outcome, RunRecord
from feedgap.shop.view import FeedView
from feedgap.shop.workflow import WORKFLOW_PROMPT_ID, run_workflow

PROMPT = load_prompt(WORKFLOW_PROMPT_ID)
HURRIED = Prompt(id="hurried/v1", text="Pick the first product that seems to fit.")


def width_at_most(value: float) -> dict[str, Any]:
    return {"field": "width", "operator": "max", "value": value, "unit": "cm"}


def plan(*filters: dict[str, Any], words: str = "slim quiet", category: str = "dishwasher") -> Any:
    return tool_reply(
        ("make_plan", {"category": category, "filters": list(filters), "words": words})
    )


def pick(product_id: str | None) -> Any:
    args: dict[str, Any] = {"reasons": "It fits the gap."}
    if product_id:
        args |= {"product_id": product_id, "confirmed": ["width"]}
    return tool_reply(("submit_pick", args))


def run(model: ScriptedChatModel, view: FeedView, persona: Prompt | None = None) -> RunRecord:
    return run_workflow(
        model, MODEL, PROMPT, MISSION, view, clock=fake_clock(), timer=fake_timer(), persona=persona
    )


def tool_names(record: RunRecord, step: int) -> list[str]:
    return [call.name for call in record.steps[step].tool_calls]


def read_ids(record: RunRecord) -> list[str]:
    """The products whose listings the workflow read, in order."""
    return [
        str(call.args["product_id"])
        for call in record.steps[0].tool_calls
        if call.name == "get_product"
    ]


def test_a_plan_then_a_pick_is_two_model_calls_with_the_code_calls_under_the_plan_step(
    view: FeedView,
) -> None:
    model = ScriptedChatModel(replies=[plan(width_at_most(45)), pick("DW-001")])

    record = run(model, view)

    assert len(model.received) == 2
    assert len(record.steps) == 2
    # Width at most 45 cm matches 3 products, enough that no text search is needed.
    assert tool_names(record, 0) == ["make_plan", "search_products"] + ["get_product"] * 3
    assert tool_names(record, 1) == ["submit_pick"]
    assert record.outcome is Outcome.PICKED
    assert record.pick is not None
    assert record.pick.product_id == "DW-001"


def test_the_record_names_the_workflow_runner_and_prompt(view: FeedView) -> None:
    model = ScriptedChatModel(replies=[plan(width_at_most(45)), pick("DW-001")])

    record = run(model, view)

    assert record.runner == "workflow"
    assert record.prompt_id == "workflow/v1"


def test_filters_matching_nothing_take_the_candidates_from_text_search(view: FeedView) -> None:
    model = ScriptedChatModel(replies=[plan(width_at_most(41)), pick(None)])

    record = run(model, view)

    assert tool_names(record, 0)[:3] == ["make_plan", "search_products", "search_text"]
    searched = json.loads(record.steps[0].tool_calls[2].result)
    texts = [product["product_id"] for product in searched["products"]]
    assert read_ids(record) == texts[:5]
    # DW-008's listing says "slimline" and "Quiet": the text search finds it.
    assert "DW-008" in read_ids(record)


def test_at_most_five_candidates_are_read_filter_matches_first(view: FeedView) -> None:
    # Width at most 44.6 cm matches only DW-001 and DW-008, so the text search adds the rest.
    model = ScriptedChatModel(replies=[plan(width_at_most(44.6), words="dishwasher"), pick(None)])

    record = run(model, view)

    reads = read_ids(record)
    assert len(reads) == 5
    assert reads[:2] == ["DW-001", "DW-008"]
    assert len(set(reads)) == 5


def test_a_rejected_plan_is_searched_by_its_words_alone(view: FeedView) -> None:
    depth = {"field": "depth_inches", "operator": "max", "value": 24, "unit": "in"}
    model = ScriptedChatModel(replies=[plan(depth, words="slim quiet"), pick(None)])

    record = run(model, view)

    names = tool_names(record, 0)
    assert "error" in json.loads(record.steps[0].tool_calls[0].result)
    assert "search_products" not in names
    assert names[1] == "search_text"


def test_the_plan_message_gives_the_fields_and_the_decide_message_the_listings(
    view: FeedView,
) -> None:
    model = ScriptedChatModel(replies=[plan(width_at_most(45)), pick("DW-001")])

    run(model, view)

    plan_request, decide_request = model.received[0][1], model.received[1][1]
    assert isinstance(plan_request, HumanMessage)
    assert isinstance(decide_request, HumanMessage)
    assert MISSION.request in str(plan_request.content)
    assert '"width"' in str(plan_request.content)
    assert MISSION.request in str(decide_request.content)
    assert "Dishwasher DW-001" in str(decide_request.content)


def test_a_personas_text_is_appended_to_both_system_messages(view: FeedView) -> None:
    model = ScriptedChatModel(replies=[plan(width_at_most(45)), pick("DW-001")])

    record = run(model, view, persona=HURRIED)

    for call in model.received:
        system = call[0]
        assert isinstance(system, SystemMessage)
        assert str(system.content).endswith(f"## Your shopping style\n\n{HURRIED.text}")
    assert record.persona_id == "hurried/v1"


def test_a_pick_of_an_unknown_product_gets_one_more_decide_with_the_reason(
    view: FeedView,
) -> None:
    model = ScriptedChatModel(replies=[plan(width_at_most(45)), pick("DW-999"), pick("DW-001")])

    record = run(model, view)

    assert len(model.received) == 3
    assert record.outcome is Outcome.PICKED
    assert record.pick is not None
    assert record.pick.product_id == "DW-001"
    assert "'DW-999'" in json.loads(record.steps[1].tool_calls[0].result)["error"]
    # The retry is sent the first pick and why it was rejected, after the original messages.
    retry = model.received[2]
    assert [message.type for message in retry] == ["system", "human", "ai", "tool"]
    assert "'DW-999'" in str(retry[3].content)


def test_a_pick_that_is_not_a_candidate_is_rejected_naming_the_candidates(
    view: FeedView,
) -> None:
    # DW-005 is a dishwasher in the feed, but 60 cm wide: the search didn't keep it.
    model = ScriptedChatModel(replies=[plan(width_at_most(45)), pick("DW-005"), pick("DW-001")])

    record = run(model, view)

    error = json.loads(record.steps[1].tool_calls[0].result)["error"]
    assert "DW-005" in error
    assert all(candidate in error for candidate in ("DW-001", "DW-003", "DW-008"))
    assert record.outcome is Outcome.PICKED


def test_two_rejected_picks_end_the_run_at_its_step_limit(view: FeedView) -> None:
    model = ScriptedChatModel(replies=[plan(width_at_most(45)), pick("DW-999"), pick("DW-999")])

    record = run(model, view)

    assert len(model.received) == 3
    assert record.outcome is Outcome.STEP_LIMIT
    assert record.pick is None


def test_a_budget_stop_before_the_decide_call_ends_the_run_budget(view: FeedView) -> None:
    price = ModelPrice(input=Decimal("0.50"), output=Decimal("2.00"))
    prices = PRICES.model_copy(update={"models": {"groq:test-model": price}})
    gateway = Gateway(budget=RunBudget(Decimal("0.001")), max_output_tokens=100)
    # The plan call costs 1000 × $0.50 + 150 × $2.00 per million tokens: $0.0008. The decide
    # call's estimate is then more than the $0.0002 left under the cap.
    first = plan(width_at_most(45))
    first.usage_metadata = {"input_tokens": 1000, "output_tokens": 150, "total_tokens": 1150}
    model = ScriptedChatModel(replies=[first, pick("DW-001")])

    record = run_workflow(
        model,
        MODEL,
        PROMPT,
        MISSION,
        view,
        prices=prices,
        clock=fake_clock(),
        timer=fake_timer(),
        gateway=gateway,
    )

    assert len(model.received) == 1
    assert record.outcome is Outcome.BUDGET
    assert len(record.steps) == 1
    assert record.error is not None
    assert "budget" in record.error


def test_an_error_of_a_raise_on_type_leaves_the_graph_unwrapped(view: FeedView) -> None:
    # The swarm passes its daily rate limit here, to stop the batch rather than end the run.
    model = ScriptedChatModel(replies=[ValueError("daily limit")])

    with pytest.raises(ValueError, match="daily limit"):
        run_workflow(
            model,
            MODEL,
            PROMPT,
            MISSION,
            view,
            clock=fake_clock(),
            timer=fake_timer(),
            raise_on=(ValueError,),
        )


def test_a_failed_plan_call_ends_the_run_error_with_no_step(view: FeedView) -> None:
    model = ScriptedChatModel(replies=[ValueError("server down")])

    record = run(model, view)

    assert record.outcome is Outcome.ERROR
    assert record.steps == ()
    assert record.error is not None
    assert "server down" in record.error
