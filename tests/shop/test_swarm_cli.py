"""Tests for `feedgap swarm` running a batch, with a new scripted model for each cell."""

import json
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
from groq import RateLimitError
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from scripted_model import ScriptedChatModel, tool_reply
from test_shop_cli import MISSION, PICK, price_test_model, refuse_model
from typer.testing import CliRunner

from feedgap import cli
from feedgap.catalog.product import Product
from feedgap.config.roles import Role
from feedgap.config.settings import Settings
from feedgap.feed.jsonl import export_feed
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


def daily_limit() -> RateLimitError:
    """A 429 whose `retry-after` asks for an hour: longer than the gateway waits."""
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    response = httpx.Response(429, request=request, headers={"retry-after": "3600"})
    return RateLimitError("Rate limit reached for tokens per day", response=response, body=None)


def test_a_daily_limit_on_the_fifth_call_ends_the_batch_and_says_how_to_resume(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    price_test_model(monkeypatch)
    calls = iter(range(1, 100))

    def replies() -> list[AIMessage | Exception]:
        # One call per cell: the fifth cell's call hits the daily limit.
        if next(calls) == 5:
            return [daily_limit()]
        return [tool_reply(PICK, input_tokens=1000, output_tokens=100)]

    model_per_cell(monkeypatch, replies)
    six_cells = ["--missions", MISSION, "--repeats", "2", "--workers", "1"]

    result = runner.invoke(cli.app, ["swarm", "--feed", str(feed), *six_cells])

    assert result.exit_code == 0, result.output
    [batch] = _batches()
    assert batch.status is BatchStatus.RATE_LIMITED
    assert len(RunStore.open(STORE).batch_runs(batch.batch_id)) == 4
    assert "3600 seconds" in result.stdout
    assert f"feedgap swarm resume {batch.batch_id}" in result.stdout


def stop_after_four(monkeypatch: pytest.MonkeyPatch, feed: Path) -> str:
    """Run a batch of 6 cells whose fifth call hits the daily limit; return its batch ID."""
    calls = iter(range(1, 100))

    def replies() -> list[AIMessage | Exception]:
        if next(calls) == 5:
            return [daily_limit()]
        return [tool_reply(PICK, input_tokens=1000, output_tokens=100)]

    model_per_cell(monkeypatch, replies)
    six_cells = ["--missions", MISSION, "--repeats", "2", "--workers", "1"]
    result = runner.invoke(cli.app, ["swarm", "--feed", str(feed), *six_cells])
    assert result.exit_code == 0, result.output
    [batch] = _batches()
    return batch.batch_id


def test_resume_runs_only_the_missing_cells(monkeypatch: pytest.MonkeyPatch, feed: Path) -> None:
    price_test_model(monkeypatch)
    batch_id = stop_after_four(monkeypatch, feed)
    built = model_per_cell(monkeypatch)

    result = runner.invoke(cli.app, ["swarm", "resume", batch_id, "--feed", str(feed)])

    assert result.exit_code == 0, result.output
    assert len(built) == 2
    store = RunStore.open(STORE)
    runs = store.batch_runs(batch_id)
    assert len(runs) == 6
    # Each cell has exactly one run.
    assert len({(run.persona_id, run.repeat) for run in runs}) == 6
    batch = store.load_batch(batch_id)
    assert batch.status is BatchStatus.DONE
    assert batch.cost == Decimal("0.0042")


def test_resuming_a_complete_batch_says_so_and_builds_no_model(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    price_test_model(monkeypatch)
    model_per_cell(monkeypatch)
    result = runner.invoke(cli.app, ["swarm", "--feed", str(feed), *FOUR_CELLS])
    assert result.exit_code == 0, result.output
    [batch] = _batches()
    refuse_model(monkeypatch)

    resumed = runner.invoke(cli.app, ["swarm", "resume", batch.batch_id, "--feed", str(feed)])

    assert resumed.exit_code == 0, resumed.output
    assert "complete" in resumed.stdout


def test_resume_refuses_another_model_naming_both(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    price_test_model(monkeypatch)
    batch_id = stop_after_four(monkeypatch, feed)
    refuse_model(monkeypatch)
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:other-model")

    result = runner.invoke(cli.app, ["swarm", "resume", batch_id, "--feed", str(feed)])

    assert result.exit_code != 0
    assert "groq:test-model" in result.output
    assert "groq:other-model" in result.output


def test_resume_refuses_another_feed_naming_both(
    monkeypatch: pytest.MonkeyPatch, feed: Path, tmp_path: Path
) -> None:
    price_test_model(monkeypatch)
    batch_id = stop_after_four(monkeypatch, feed)
    refuse_model(monkeypatch)
    other = tmp_path / "other.jsonl"
    export_feed((Product(product_id="DW-009", category="dishwasher", title="Other"),), other)

    result = runner.invoke(cli.app, ["swarm", "resume", batch_id, "--feed", str(other)])

    assert result.exit_code != 0
    batch = RunStore.open(STORE).load_batch(batch_id)
    assert str(batch.plan["feed_fingerprint"])[:12] in result.output
    assert str(other) in result.output


def test_resuming_an_unknown_batch_names_it(monkeypatch: pytest.MonkeyPatch, feed: Path) -> None:
    refuse_model(monkeypatch)

    result = runner.invoke(cli.app, ["swarm", "resume", "no-such-batch", "--feed", str(feed)])

    assert result.exit_code != 0
    assert "no-such-batch" in result.output


NO_PICK = ("submit_pick", {"unconfirmed": ["noise"], "reasons": "None lists its noise."})


def test_the_summary_shows_status_cells_runs_outcomes_and_cost(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    price_test_model(monkeypatch)
    calls = iter(range(1, 100))

    def replies() -> list[AIMessage | Exception]:
        # Three cells pick; the fourth finds nothing it can confirm.
        call = PICK if next(calls) < 4 else NO_PICK
        return [tool_reply(call, input_tokens=1000, output_tokens=100, cache_read_tokens=250)]

    model_per_cell(monkeypatch, replies)

    result = runner.invoke(cli.app, ["swarm", "--feed", str(feed), *FOUR_CELLS, "--workers", "1"])

    assert result.exit_code == 0, result.output
    out = result.stdout
    assert "Cache:    25% of input tokens" in out
    assert "Status:   done" in out
    assert "Cells:    4" in out
    assert "Runs:     4 saved" in out
    assert "Outcomes: picked 3, no_pick 1" in out
    assert "Cost:     $0.0028" in out


@pytest.mark.parametrize(
    ("script", "code"),
    [
        (lambda: [tool_reply(PICK, input_tokens=1000, output_tokens=100)], 0),
        (lambda: [RuntimeError("the model broke")], 1),
    ],
)
def test_the_exit_code_is_1_only_when_a_run_ended_error(
    monkeypatch: pytest.MonkeyPatch,
    feed: Path,
    script: Callable[[], list[AIMessage | Exception]],
    code: int,
) -> None:
    price_test_model(monkeypatch)
    model_per_cell(monkeypatch, script)

    result = runner.invoke(cli.app, ["swarm", "--feed", str(feed), *FOUR_CELLS])

    assert result.exit_code == code, result.output


def test_a_batch_stopped_at_its_cap_or_a_daily_limit_exits_0(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    price_test_model(monkeypatch)
    # Each run costs $0.0007 and reserves the $0.02 run cap while it runs. Under a $0.021 cap two
    # cells run one after the other; the third would need $0.0014 + $0.02 = $0.0214.
    monkeypatch.setenv("FEEDGAP_BATCH_BUDGET", "0.021")
    model_per_cell(monkeypatch)

    result = runner.invoke(cli.app, ["swarm", "--feed", str(feed), *FOUR_CELLS, "--workers", "1"])

    assert result.exit_code == 0, result.output
    assert "Status:   budget" in result.stdout
    assert "Runs:     2 saved" in result.stdout


def test_the_log_has_the_batch_events(monkeypatch: pytest.MonkeyPatch, feed: Path) -> None:
    price_test_model(monkeypatch)
    model_per_cell(monkeypatch)
    two_cells = ["--personas", "careful/v1", "--missions", MISSION, "--repeats", "2"]

    result = runner.invoke(cli.app, ["swarm", "--feed", str(feed), *two_cells])

    assert result.exit_code == 0, result.output
    log = STORE.parent / "feedgap.log.jsonl"
    lines = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    batch_lines = [line for line in lines if line["event"].startswith(("batch_", "cell_"))]
    assert [line["event"] for line in batch_lines] == [
        "batch_started",
        "cell_finished",
        "cell_finished",
        "batch_finished",
    ]
    [batch] = _batches()
    started, finished = batch_lines[0], batch_lines[-1]
    assert {line["batch_id"] for line in batch_lines} == {batch.batch_id}
    assert started["cells"] == 2
    assert started["run_cap"] == "0.02"
    assert started["batch_cap"] == "0.5"
    # The two cells may finish in either order.
    assert {line["cell"] for line in batch_lines[1:3]} == {
        f"careful/v1 {MISSION} #1 agent",
        f"careful/v1 {MISSION} #2 agent",
    }
    cell = batch_lines[1]
    assert cell["outcome"] == "picked"
    assert cell["cost"] == "0.0007"
    assert cell["run_id"] in {run.run_id for run in RunStore.open(STORE).batch_runs(batch.batch_id)}
    assert finished["status"] == "done"
    assert finished["runs_saved"] == 2
    assert finished["cost"] == "0.0014"


def _write_empty_answer_key(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    key = {"format_version": 1, "seed": 7, "product_count": 2, "problems": []}
    path.write_text(json.dumps(key), encoding="utf-8")


def test_the_summary_shows_the_verdicts_and_loss_classes(
    monkeypatch: pytest.MonkeyPatch, feed: Path, tmp_path: Path
) -> None:
    calls = iter(range(1, 100))
    # Three cells pick DW-001, which fits; the fourth picks nothing.
    model_per_cell(monkeypatch, lambda: [tool_reply(PICK if next(calls) < 4 else NO_PICK)])
    key = tmp_path / "key" / "answer_key.json"
    _write_empty_answer_key(key)

    args = ["swarm", "--feed", str(feed), "--answer-key", str(key), *FOUR_CELLS, "--workers", "1"]
    result = runner.invoke(cli.app, [*args, "--allow-unpriced"])

    assert result.exit_code == 0, result.output
    assert "Verdicts: right_pick 3, missed 1" in result.stdout
    # DW-001 fits and is fully described; DW-002 is 60 cm wide.
    assert "Losses:   won 3, shopper_miss 1, genuine_misfit 4" in result.stdout


def test_without_an_answer_key_the_summary_says_the_runs_are_not_judged(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    model_per_cell(monkeypatch)

    args = ["swarm", "--feed", str(feed), *FOUR_CELLS, "--workers", "1", "--allow-unpriced"]
    result = runner.invoke(cli.app, args)

    assert result.exit_code == 0, result.output
    missing = Path("data") / "generated" / "answer_key.json"
    assert f"Losses:   not judged: There is no answer key at {missing}." in result.stdout
