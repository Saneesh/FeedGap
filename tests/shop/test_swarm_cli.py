"""Tests for `feedgap swarm` running a batch, with a new scripted model for each cell."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from scripted_model import ScriptedChatModel, tool_reply
from test_shop_cli import MISSION, PICK, price_test_model
from typer.testing import CliRunner

from feedgap import cli
from feedgap.config.roles import Role
from feedgap.config.settings import Settings
from feedgap.runs.store import BatchStatus, RunStore
from feedgap.shop.view import FeedView
from feedgap.swarm import command as swarm_command

runner = CliRunner()

pytestmark = pytest.mark.usefixtures("no_network", "isolated", "configured")

FOUR_CELLS = ["--personas", "careful/v1,hurried/v1", "--missions", MISSION, "--repeats", "2"]
STORE = Path("data") / "runs" / "runs.sqlite"


def model_per_cell(
    monkeypatch: pytest.MonkeyPatch,
    replies: Callable[[], list[AIMessage | Exception]] | None = None,
) -> list[ScriptedChatModel]:
    """Give each cell its own scripted model, which picks at once; return the models built."""
    built: list[ScriptedChatModel] = []

    def fake_chat_model_for(role: Role, settings: Settings) -> BaseChatModel:
        assert role is Role.PERSONA
        script: list[AIMessage | Exception] = (
            replies() if replies else [tool_reply(PICK, input_tokens=1000, output_tokens=100)]
        )
        model = ScriptedChatModel(replies=script)
        built.append(model)
        return model

    monkeypatch.setattr(swarm_command, "chat_model_for", fake_chat_model_for)
    return built


def test_a_batch_of_four_cells_on_two_workers_saves_four_runs(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    price_test_model(monkeypatch)
    built = model_per_cell(monkeypatch)

    result = runner.invoke(cli.app, ["swarm", "--feed", str(feed), *FOUR_CELLS, "--workers", "2"])

    assert result.exit_code == 0, result.output
    assert len(built) == 4
    store = RunStore.open(STORE)
    [batch_id] = {
        line.split()[1].rstrip(":")
        for line in result.stdout.splitlines()
        if line.startswith("Batch ")
    }
    runs = store.batch_runs(batch_id)
    assert sorted((run.persona_id, run.repeat) for run in runs) == [
        ("careful/v1", 1),
        ("careful/v1", 2),
        ("hurried/v1", 1),
        ("hurried/v1", 2),
    ]
    assert {run.mission_id for run in runs} == {MISSION}
    progress = [line for line in result.stdout.splitlines() if line.startswith("[")]
    assert len(progress) == 4
    batch = store.load_batch(batch_id)
    assert batch.status is BatchStatus.DONE
    assert batch.plan["missions"] == [MISSION]


def test_each_run_has_its_own_feed_view(monkeypatch: pytest.MonkeyPatch, feed: Path) -> None:
    model_per_cell(monkeypatch)
    views: list[FeedView] = []
    real_run_shopper = swarm_command.run_shopper

    def recording_run_shopper(*args: Any, **kwargs: Any) -> Any:
        views.append(args[4])
        return real_run_shopper(*args, **kwargs)

    monkeypatch.setattr(swarm_command, "run_shopper", recording_run_shopper)

    result = runner.invoke(cli.app, ["swarm", "--feed", str(feed), *FOUR_CELLS, "--allow-unpriced"])

    assert result.exit_code == 0, result.output
    assert len({id(view) for view in views}) == 4


def test_a_batch_on_an_unpriced_model_is_refused(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    built = model_per_cell(monkeypatch)

    result = runner.invoke(cli.app, ["swarm", "--feed", str(feed), *FOUR_CELLS])

    assert result.exit_code != 0
    assert "--allow-unpriced" in result.output
    assert "groq:test-model" in result.output
    assert built == []
    assert not STORE.exists()


def test_allow_unpriced_runs_the_batch_uncapped(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    model_per_cell(monkeypatch)

    result = runner.invoke(cli.app, ["swarm", "--feed", str(feed), *FOUR_CELLS, "--allow-unpriced"])

    assert result.exit_code == 0, result.output
    assert "cost unknown, uncapped" in result.stdout
    [batch] = _batches()
    assert batch.run_budget is None
    assert batch.batch_budget is None


def _batches() -> list[Any]:
    store = RunStore.open(STORE)
    with store.connect() as connection:
        ids = [row[0] for row in connection.execute("SELECT batch_id FROM batches")]
    return [store.load_batch(batch_id) for batch_id in ids]
