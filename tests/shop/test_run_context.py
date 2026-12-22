"""Tests for the run context in a run's record: runner, persona, batch, merchant and feed."""

from scripted_model import ScriptedChatModel, tool_reply
from test_agent_run import PICK, READ, SEARCH, run

from feedgap.feed.identity import feed_fingerprint
from feedgap.shop.view import FeedView


def _picked(view: FeedView):
    return run(
        ScriptedChatModel(replies=[tool_reply(SEARCH), tool_reply(READ), tool_reply(PICK)]), view
    )


def test_a_run_outside_a_batch_records_the_agent_runner_and_no_persona(view: FeedView) -> None:
    record = _picked(view)

    assert record.runner == "agent"
    assert record.persona_id is None
    assert record.persona_fingerprint is None
    assert record.batch_id is None
    assert record.repeat is None


def test_a_run_records_the_feeds_merchant_and_fingerprint(view: FeedView) -> None:
    record = _picked(view)

    assert record.merchant_id == "demo"
    assert record.feed_fingerprint == feed_fingerprint(tuple(view.products.values()))


def test_each_step_records_one_attempt_no_wait_and_not_cached(view: FeedView) -> None:
    record = _picked(view)

    assert len(record.steps) == 3
    for step in record.steps:
        assert step.attempts == 1
        assert step.rate_limit_wait_seconds == 0
        assert step.cached is False
