"""Tests for choosing the workflow shopper: `feedgap shop --runner`, `feedgap swarm --runner both`,
and the reports that count or show the runner."""

from pathlib import Path
from typing import Any

import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from scripted_model import ScriptedChatModel, tool_reply
from test_shop_cli import MISSION, PICK, SLIM, refuse_model, use_model
from typer.testing import CliRunner

from feedgap import cli
from feedgap.config.roles import Role
from feedgap.config.settings import Settings
from feedgap.runs.store import RunFilter, RunStore
from feedgap.swarm import command as swarm_command

runner = CliRunner()

pytestmark = pytest.mark.usefixtures("no_network", "isolated", "configured")

STORE = Path("data") / "runs" / "runs.sqlite"
PLAN = ("make_plan", {"category": "dishwasher", "filters": [SLIM], "words": "slim quiet"})


def workflow_model() -> ScriptedChatModel:
    return ScriptedChatModel(replies=[tool_reply(PLAN), tool_reply(PICK)])


def test_shop_with_the_workflow_runner_prints_its_header_and_steps_and_saves_it(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    use_model(monkeypatch, workflow_model())

    result = runner.invoke(cli.app, ["shop", MISSION, "--feed", str(feed), "--runner", "workflow"])

    assert result.exit_code == 0, result.output
    out = result.stdout
    assert "Runner:   workflow" in out
    assert "Prompt:   workflow/v1" in out
    assert "at most 3" in out
    assert out.index("Step 1") < out.index("make_plan") < out.index("Step 2")
    assert out.index("Step 2") < out.index("submit_pick")
    [record] = RunStore.open(STORE).select(RunFilter())
    assert record.runner == "workflow"
    assert record.prompt_id == "workflow/v1"


def test_shop_runs_the_agent_by_default_and_says_so(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    use_model(monkeypatch, ScriptedChatModel(replies=[tool_reply(PICK)]))

    result = runner.invoke(cli.app, ["shop", MISSION, "--feed", str(feed)])

    assert result.exit_code == 0, result.output
    assert "Runner:   agent" in result.stdout
    assert "Prompt:   shopper/v2" in result.stdout


def test_an_unknown_runner_fails_naming_both_before_any_model(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    refuse_model(monkeypatch)

    result = runner.invoke(cli.app, ["shop", MISSION, "--feed", str(feed), "--runner", "robot"])

    assert result.exit_code != 0
    assert "agent" in result.output
    assert "workflow" in result.output


def test_runs_show_and_runs_by_runner_name_the_workflow(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    use_model(monkeypatch, workflow_model())
    runner.invoke(cli.app, ["shop", MISSION, "--feed", str(feed), "--runner", "workflow"])
    [record] = RunStore.open(STORE).select(RunFilter())

    shown = runner.invoke(cli.app, ["runs", "show", record.run_id])
    grouped = runner.invoke(cli.app, ["runs", "--by", "runner"])

    assert shown.exit_code == 0, shown.output
    assert "Runner:   workflow" in shown.stdout
    assert "Step 2" in shown.stdout
    assert grouped.exit_code == 0, grouped.output
    assert "runner=workflow: 1 run" in grouped.stdout


class RunnerAwareModel(BaseChatModel):
    """Plans when sent the workflow's plan step, and picks otherwise: one model fits both runners.

    The plan step's system message is the only one that names `make_plan`.
    """

    @property
    def _llm_type(self) -> str:
        return "runner-aware"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "RunnerAwareModel":
        return self

    def _generate(
        self, messages: list[BaseMessage], stop: Any = None, run_manager: Any = None, **kwargs: Any
    ) -> ChatResult:
        planning = "make_plan" in str(messages[0].content)
        reply: AIMessage = tool_reply(PLAN if planning else PICK)
        return ChatResult(generations=[ChatGeneration(message=reply)])


def test_swarm_with_both_runners_runs_each_cell_with_each_runner(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    def fake_chat_model_for(role: Role, settings: Settings) -> BaseChatModel:
        return RunnerAwareModel()

    monkeypatch.setattr(swarm_command, "chat_model_for", fake_chat_model_for)
    args = ["swarm", "--feed", str(feed), "--personas", "careful/v1", "--missions", MISSION]

    result = runner.invoke(cli.app, [*args, "--runner", "both", "--allow-unpriced"])

    assert result.exit_code == 0, result.output
    runs = RunStore.open(STORE).select(RunFilter())
    assert sorted((run.runner, run.prompt_id) for run in runs) == [
        ("agent", "shopper/v2"),
        ("workflow", "workflow/v1"),
    ]
    assert all(run.outcome == "picked" for run in runs)
