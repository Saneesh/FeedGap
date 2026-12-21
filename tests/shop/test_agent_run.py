"""Tests for the agent loop and its run record."""

import json
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from scripted_model import ScriptedChatModel, tool_reply

from feedgap.config.model_ref import ModelRef
from feedgap.prompts.loader import Prompt
from feedgap.shop.agent import Outcome, RunRecord, run_shopper
from feedgap.shop.filters import Filter
from feedgap.shop.missions import Mission
from feedgap.shop.view import FeedView

MODEL = ModelRef(provider="groq", model_id="test-model")
PROMPT = Prompt(id="shopper/v1", text="You are an AI shopping assistant.")
MISSION = Mission(
    id="narrow-dishwasher",
    category="dishwasher",
    request="I need a dishwasher no wider than 45 cm.",
    requirements=(Filter(field="width", operator="max", value=Decimal(45), unit="cm"),),
)
START = datetime(2026, 12, 21, 9, 0, tzinfo=UTC)
NARROW = {"field": "width", "operator": "max", "value": 45, "unit": "cm"}
SEARCH = ("search_products", {"category": "dishwasher", "filters": [NARROW]})
READ = ("get_product", {"product_id": "DW-001"})
PICK = (
    "submit_pick",
    {"product_id": "DW-001", "confirmed": ["width 44.5 cm"], "reasons": "It fits the gap."},
)


def fake_clock() -> Callable[[], datetime]:
    """A wall clock that moves on 10 seconds each time it's read."""
    ticks: Iterator[datetime] = (START + timedelta(seconds=10 * n) for n in range(1000))
    return lambda: next(ticks)


def fake_timer() -> Callable[[], float]:
    """A monotonic timer that moves on 2 seconds each time it's read, so each call lasts 2 s."""
    ticks: Iterator[float] = (2.0 * n for n in range(1000))
    return lambda: next(ticks)


def run(model: ScriptedChatModel, view: FeedView, max_steps: int = 8) -> RunRecord:
    return run_shopper(
        model,
        MODEL,
        PROMPT,
        MISSION,
        view,
        max_steps=max_steps,
        clock=fake_clock(),
        timer=fake_timer(),
    )


def picked_run(view: FeedView) -> RunRecord:
    model = ScriptedChatModel(
        replies=[
            tool_reply(SEARCH, input_tokens=300, output_tokens=40, reasoning_tokens=25),
            tool_reply(READ, input_tokens=500, output_tokens=20),
            tool_reply(PICK, input_tokens=700, output_tokens=60, reasoning_tokens=0),
        ]
    )
    return run(model, view)


def test_search_read_pick_ends_picked_with_three_steps(view: FeedView) -> None:
    record = picked_run(view)

    assert record.outcome is Outcome.PICKED
    assert record.pick is not None
    assert record.pick.product_id == "DW-001"
    assert record.error is None
    assert len(record.steps) == 3


def test_record_names_mission_provider_model_prompt_and_start(view: FeedView) -> None:
    record = picked_run(view)

    assert record.mission_id == "narrow-dishwasher"
    assert record.provider == "groq"
    assert record.model == "test-model"
    assert record.prompt_id == "shopper/v1"
    assert record.started_at == START


def test_each_step_has_its_tool_calls_and_results(view: FeedView) -> None:
    steps = picked_run(view).steps

    assert [[call.name for call in step.tool_calls] for step in steps] == [
        ["search_products"],
        ["get_product"],
        ["submit_pick"],
    ]
    assert steps[1].tool_calls[0].args == {"product_id": "DW-001"}
    assert json.loads(steps[0].tool_calls[0].result)["matched"] == 3
    assert json.loads(steps[2].tool_calls[0].result) == {"accepted": True}


def test_each_step_has_start_time_and_duration(view: FeedView) -> None:
    steps = picked_run(view).steps

    assert [step.duration_seconds for step in steps] == [2.0, 2.0, 2.0]
    starts = [step.started_at for step in steps]
    assert starts == sorted(starts)
    assert starts[0] > START
    assert len(set(starts)) == 3


def test_each_step_has_token_counts(view: FeedView) -> None:
    steps = picked_run(view).steps

    assert [(s.input_tokens, s.output_tokens) for s in steps] == [(300, 40), (500, 20), (700, 60)]


def test_reasoning_tokens_are_empty_when_not_reported(view: FeedView) -> None:
    steps = picked_run(view).steps

    # 25 reported, none reported, and 0 reported: "not reported" is not the same as "none used".
    assert [step.reasoning_tokens for step in steps] == [25, None, 0]


def test_missing_usage_gives_empty_counts(view: FeedView) -> None:
    record = run(ScriptedChatModel(replies=[tool_reply(PICK)]), view)

    step = record.steps[0]
    assert (step.input_tokens, step.output_tokens, step.reasoning_tokens) == (None, None, None)


def test_first_call_gets_prompt_and_request_but_not_requirements(view: FeedView) -> None:
    model = ScriptedChatModel(replies=[tool_reply(PICK)])

    run(model, view)

    first = model.received[0]
    assert isinstance(first[0], SystemMessage)
    assert first[0].content == PROMPT.text
    assert isinstance(first[1], HumanMessage)
    assert first[1].content == MISSION.request
    assert len(first) == 2
    assert "operator" not in str([message.content for message in first])


def test_later_calls_get_every_earlier_step(view: FeedView) -> None:
    model = ScriptedChatModel(replies=[tool_reply(SEARCH), tool_reply(READ), tool_reply(PICK)])

    run(model, view)

    # Prompt and request, then a reply and its tool result for each earlier step.
    assert [len(messages) for messages in model.received] == [2, 4, 6]
    assert model.received[1][3].type == "tool"


def test_model_that_only_searches_stops_at_the_step_limit(view: FeedView) -> None:
    model = ScriptedChatModel(replies=[tool_reply(SEARCH) for _ in range(10)])

    record = run(model, view, max_steps=4)

    assert record.outcome is Outcome.STEP_LIMIT
    assert record.pick is None
    assert len(model.received) == 4
    assert len(record.steps) == 4


def test_two_tool_calls_in_one_reply_both_run_before_the_next_call(view: FeedView) -> None:
    model = ScriptedChatModel(replies=[tool_reply(SEARCH, READ), tool_reply(PICK)])

    record = run(model, view)

    assert [call.name for call in record.steps[0].tool_calls] == ["search_products", "get_product"]
    second_call = model.received[1]
    assert [message.type for message in second_call[2:]] == ["ai", "tool", "tool"]


def test_text_reply_gets_a_reminder_and_counts_as_a_step(view: FeedView) -> None:
    model = ScriptedChatModel(replies=[AIMessage(content="Let me think."), tool_reply(PICK)])

    record = run(model, view)

    assert record.outcome is Outcome.PICKED
    assert len(record.steps) == 2
    assert record.steps[0].text == "Let me think."
    assert record.steps[0].tool_calls == ()
    reminder = model.received[1][-1]
    assert isinstance(reminder, HumanMessage)
    assert "submit_pick" in str(reminder.content)


def test_pick_with_no_product_ends_no_pick(view: FeedView) -> None:
    nothing = {"unconfirmed": ["width at most 45 cm"], "reasons": "No listing states a width."}
    model = ScriptedChatModel(replies=[tool_reply(("submit_pick", nothing))])

    record = run(model, view)

    assert record.outcome is Outcome.NO_PICK
    assert record.pick is not None
    assert record.pick.product_id is None
    assert record.pick.unconfirmed == ("width at most 45 cm",)


def test_pick_of_unknown_product_is_returned_to_the_model_and_the_run_continues(
    view: FeedView,
) -> None:
    unknown = ("submit_pick", {"product_id": "DW-999", "reasons": "It fits."})
    model = ScriptedChatModel(replies=[tool_reply(unknown), tool_reply(PICK)])

    record = run(model, view)

    assert "'DW-999'" in json.loads(record.steps[0].tool_calls[0].result)["error"]
    assert "DW-999" in str(model.received[1][-1].content)
    assert record.outcome is Outcome.PICKED
    assert len(record.steps) == 2


def test_invalid_pick_arguments_return_a_validation_error(view: FeedView) -> None:
    no_reasons = ("submit_pick", {"product_id": "DW-001"})
    model = ScriptedChatModel(replies=[tool_reply(no_reasons), tool_reply(PICK)])

    record = run(model, view)

    assert "reasons" in json.loads(record.steps[0].tool_calls[0].result)["error"]
    assert record.outcome is Outcome.PICKED
    assert len(record.steps) == 2
    assert record.pick is not None
    assert record.pick.reasons == "It fits the gap."


def test_call_to_an_unknown_tool_is_an_error_result(view: FeedView) -> None:
    model = ScriptedChatModel(replies=[tool_reply(("buy_now", {"id": "DW-001"})), tool_reply(PICK)])

    record = run(model, view)

    error = json.loads(record.steps[0].tool_calls[0].result)["error"]
    assert "'buy_now'" in error
    assert "submit_pick" in error
    assert record.outcome is Outcome.PICKED


def test_model_error_ends_the_run_with_the_steps_so_far(view: FeedView) -> None:
    model = ScriptedChatModel(replies=[tool_reply(SEARCH), RuntimeError("429 rate limit reached")])

    record = run(model, view)

    assert record.outcome is Outcome.ERROR
    assert record.error is not None
    assert "429 rate limit reached" in record.error
    assert len(record.steps) == 1
    assert record.pick is None


def test_every_run_has_its_own_run_id(view: FeedView) -> None:
    first = run(ScriptedChatModel(replies=[tool_reply(PICK)]), view)
    second = run(ScriptedChatModel(replies=[tool_reply(PICK)]), view)

    assert first.run_id
    assert first.run_id != second.run_id


def test_step_records_reply_id_finish_reason_and_cache_reads(view: FeedView) -> None:
    reply = tool_reply(
        PICK,
        input_tokens=900,
        output_tokens=50,
        cache_read_tokens=120,
        reply_id="reply-1",
        finish_reason="tool_calls",
    )

    step = run(ScriptedChatModel(replies=[reply]), view).steps[0]

    assert step.reply_id == "reply-1"
    assert step.finish_reason == "tool_calls"
    assert step.cache_read_tokens == 120


def test_unreported_finish_reason_and_cache_reads_are_empty(view: FeedView) -> None:
    step = run(ScriptedChatModel(replies=[tool_reply(PICK, input_tokens=9, output_tokens=5)]), view)

    assert step.steps[0].finish_reason is None
    assert step.steps[0].cache_read_tokens is None
    # LangChain gives every reply an ID when the provider doesn't.
    assert step.steps[0].reply_id


def test_reply_cut_off_at_the_token_cap_records_length(view: FeedView) -> None:
    cut_off = AIMessage(
        content="The best dishwasher for you is", response_metadata={"finish_reason": "length"}
    )
    model = ScriptedChatModel(replies=[cut_off, tool_reply(PICK)])

    record = run(model, view)

    assert record.steps[0].finish_reason == "length"
    assert record.outcome is Outcome.PICKED
