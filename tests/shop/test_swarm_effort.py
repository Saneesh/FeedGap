"""A swarm batch with a reasoning effort and a step limit (stage 6): each cell's run is built with
its own effort and steps, the plan keeps them, and resume matches runs to cells by them."""

from pathlib import Path

import pytest
from langchain_core.language_models import BaseChatModel
from scripted_model import ScriptedChatModel, tool_reply
from test_shop_cli import MISSION, PICK, refuse_model
from typer.testing import CliRunner

from feedgap import cli
from feedgap.config.roles import Role
from feedgap.config.settings import Settings
from feedgap.runs.store import RunFilter, RunStore
from feedgap.swarm import command as swarm_command

runner = CliRunner()

pytestmark = pytest.mark.usefixtures("no_network", "isolated", "configured")

STORE = Path("data") / "runs" / "runs.sqlite"
ONE_CELL = ["--personas", "careful/v1", "--missions", MISSION]


def efforts_built(monkeypatch: pytest.MonkeyPatch) -> list[str | None]:
    """Give each cell a scripted model that picks at once; return each client's effort."""
    efforts: list[str | None] = []

    def fake_chat_model_for(role: Role, settings: Settings) -> BaseChatModel:
        efforts.append(settings.reasoning_effort)
        return ScriptedChatModel(replies=[tool_reply(PICK, input_tokens=1000, output_tokens=100)])

    monkeypatch.setattr(swarm_command, "chat_model_for", fake_chat_model_for)
    return efforts


def test_a_swarm_runs_each_cell_with_the_plans_effort_and_steps(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    # A model the capabilities file lists as taking an effort, with a real price.
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:openai/gpt-oss-20b")
    monkeypatch.setenv("FEEDGAP_REASONING_EFFORT", "low")
    efforts = efforts_built(monkeypatch)

    result = runner.invoke(cli.app, ["swarm", "--feed", str(feed), *ONE_CELL, "--max-steps", "4"])

    assert result.exit_code == 0, result.output
    assert efforts == ["low"]
    assert f"careful/v1 {MISSION} #1 agent/low/4: picked" in result.stdout
    store = RunStore.open(STORE)
    [run] = store.select(RunFilter())
    assert (run.reasoning_effort, run.max_steps) == ("low", 4)
    batch = store.load_batch(run.batch_id or "")
    assert (batch.plan["efforts"], batch.plan["max_steps"]) == (["low"], [4])

    resumed = runner.invoke(cli.app, ["swarm", "resume", run.batch_id or "", "--feed", str(feed)])

    assert resumed.exit_code == 0, resumed.output
    assert "is complete" in resumed.stdout


def test_an_effort_on_a_model_that_takes_none_fails_before_any_client(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    monkeypatch.setenv("FEEDGAP_REASONING_EFFORT", "low")
    refuse_model(monkeypatch)

    result = runner.invoke(cli.app, ["swarm", "--feed", str(feed), *ONE_CELL])

    assert result.exit_code != 0
    assert "groq:test-model accepts no reasoning effort" in result.output
