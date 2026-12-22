"""Tests for running the shopper with a persona: only the system message changes."""

from langchain_core.messages import SystemMessage
from scripted_model import ScriptedChatModel, tool_reply
from test_agent_run import MISSION, MODEL, PICK, PROMPT, READ, SEARCH, fake_clock, fake_timer

from feedgap.prompts.loader import Prompt
from feedgap.shop.agent import Outcome, RunRecord, run_shopper
from feedgap.shop.view import FeedView
from feedgap.telemetry.fingerprints import prompt_fingerprint

HURRIED = Prompt(id="hurried/v1", text="Pick the first product that seems to fit.")


def _run(view: FeedView, persona: Prompt | None, max_steps: int = 8) -> tuple[RunRecord, str]:
    """The record and the system message the model was sent."""
    model = ScriptedChatModel(replies=[tool_reply(SEARCH), tool_reply(READ), tool_reply(PICK)])
    record = run_shopper(
        model,
        MODEL,
        PROMPT,
        MISSION,
        view,
        max_steps=max_steps,
        clock=fake_clock(),
        timer=fake_timer(),
        persona=persona,
    )
    system = model.received[0][0]
    assert isinstance(system, SystemMessage)
    return record, str(system.content)


def test_a_persona_follows_the_prompt_under_its_heading(view: FeedView) -> None:
    _, system = _run(view, HURRIED)

    assert system == f"{PROMPT.text}\n\n## Your shopping style\n\n{HURRIED.text}"


def test_without_a_persona_the_prompt_is_sent_alone(view: FeedView) -> None:
    _, system = _run(view, None)

    assert system == PROMPT.text


def test_a_persona_run_records_its_id_and_fingerprint(view: FeedView) -> None:
    record, _ = _run(view, HURRIED)

    assert record.persona_id == "hurried/v1"
    assert record.persona_fingerprint == prompt_fingerprint(HURRIED.text)
    # The prompt's own fingerprint is still of the prompt alone, so runs compare by prompt.
    assert record.prompt_fingerprint == prompt_fingerprint(PROMPT.text)


def test_the_same_tools_and_step_limit_with_and_without_a_persona(view: FeedView) -> None:
    with_persona, _ = _run(view, HURRIED, max_steps=2)
    without, _ = _run(view, None, max_steps=2)

    assert with_persona.tools_fingerprint == without.tools_fingerprint
    assert with_persona.outcome is without.outcome is Outcome.STEP_LIMIT
    assert len(with_persona.steps) == len(without.steps) == 2


def test_persona_texts_differing_by_one_word_have_different_fingerprints(view: FeedView) -> None:
    other = Prompt(id="hurried/v1", text="Pick the first product that appears to fit.")

    first, _ = _run(view, HURRIED)
    second, _ = _run(view, other)

    assert first.persona_fingerprint != second.persona_fingerprint
