"""Tests that the shopper's calls keep a beginning the provider's prompt cache can reuse.

A provider such as Groq reuses its work on a request's first tokens when a recent request started
with exactly the same tokens (design decision 15). That only works if nothing near the start of the
messages changes between calls: no run ID, time or batch in the system message, and history only
ever added at the end.
"""

from itertools import pairwise
from typing import Any

from langchain_core.messages import BaseMessage, SystemMessage

# The function langchain-groq uses to turn each message into the JSON of the request body. It is
# private (the leading underscore), but it is exactly what the provider receives, which is what the
# prompt cache matches on. LangChain's own message IDs, for example, are never sent.
from langchain_groq.chat_models import _convert_message_to_dict  # pyright: ignore[reportPrivateUsage]
from scripted_model import ScriptedChatModel, tool_reply
from test_agent_run import MISSION, MODEL, PICK, PROMPT, READ, SEARCH, fake_clock, fake_timer

from feedgap.prompts.loader import Prompt
from feedgap.shop.agent import RunRecord, run_shopper
from feedgap.shop.missions import Mission
from feedgap.shop.view import FeedView

CAREFUL = Prompt(id="careful/v1", text="Read every candidate before you pick.")

# The same category and requirements as MISSION, asked in other words: another mission.
OTHER_MISSION = MISSION.model_copy(
    update={"id": "other-dishwasher", "request": "Find me a dishwasher that fits a narrow gap."}
)


def _sent(messages: list[BaseMessage]) -> list[dict[str, Any]]:
    """The messages as the request body carries them to Groq."""
    return [_convert_message_to_dict(message) for message in messages]


def _run(
    view: FeedView, mission: Mission, batch_id: str, repeat: int
) -> tuple[RunRecord, list[list[BaseMessage]]]:
    """The record and the messages of every model call, in order."""
    model = ScriptedChatModel(replies=[tool_reply(SEARCH), tool_reply(READ), tool_reply(PICK)])
    record = run_shopper(
        model,
        MODEL,
        PROMPT,
        mission,
        view,
        clock=fake_clock(),
        timer=fake_timer(),
        persona=CAREFUL,
        batch_id=batch_id,
        repeat=repeat,
    )
    return record, model.received


def test_each_call_begins_with_all_of_the_previous_calls_messages(view: FeedView) -> None:
    _, calls = _run(view, MISSION, "B1", 1)

    assert len(calls) == 3
    # `pairwise` gives each call with the one after it: (1, 2), then (2, 3).
    for before, after in pairwise(calls):
        assert _sent(after[: len(before)]) == _sent(before)
        assert len(after) > len(before)


def test_two_runs_with_the_same_persona_share_their_system_message_and_tools(
    view: FeedView,
) -> None:
    first, first_calls = _run(view, MISSION, "B1", 1)
    second, second_calls = _run(view, OTHER_MISSION, "B2", 3)

    first_system, second_system = first_calls[0][0], second_calls[0][0]
    assert isinstance(first_system, SystemMessage)
    assert _sent([first_system]) == _sent([second_system])
    # The fingerprint is of the tool schemas exactly as the model receives them.
    assert first.tools_fingerprint == second.tools_fingerprint
    # Nothing that identifies the run is in the shared beginning.
    for value in (first.run_id, "B1", first.started_at.isoformat()):
        assert value not in str(first_system.content)
