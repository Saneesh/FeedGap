"""Tests for elimination in a sweep batch run through `feedgap swarm resume` (stage 6): a setup
whose failures put the quality bar out of reach has its other cells skipped, also on resume,
unless `--no-eliminate` is given; with no bar file nothing is skipped."""

import json
from decimal import Decimal
from pathlib import Path

import pytest
from test_shop_cli import MISSION, price_test_model
from test_swarm_cli import model_per_cell
from typer.testing import CliRunner

from feedgap import cli
from feedgap.feed.jsonl import import_feed
from feedgap.packs.pack import load_packs
from feedgap.runs.store import BatchRecord, BatchStatus, RunStore
from feedgap.shop.agent import utc_now
from feedgap.shop.view import FeedView
from feedgap.swarm import command as swarm_command
from feedgap.swarm.plan import Plan
from feedgap.synth.answer_key import FORMAT_VERSION

runner = CliRunner()

pytestmark = pytest.mark.usefixtures("no_network", "isolated", "configured")

STORE = Path("data") / "runs" / "runs.sqlite"
BATCH_ID = "sweep-1"
ELIMINATED = (
    "Eliminated: agent/default/8 after 2 of 18 runs, 2 failed (at most 1 may fail at bar 0.9)"
)


@pytest.fixture
def sweep(monkeypatch: pytest.MonkeyPatch, feed: Path, tmp_path: Path) -> list[str]:
    """A stored sweep batch of 18 cells with no runs, a 0.9 bar, an answer key and a judge that
    fails every run; returns the resume command's arguments."""
    price_test_model(monkeypatch)
    plan = Plan(
        personas=(None,),
        missions=(MISSION,),
        repeats=18,
        runners=("agent",),
        prompt_id="shopper/v2",
        model="groq:test-model",
        feed_fingerprint=FeedView.of(import_feed(feed), load_packs()).fingerprint,
        eliminates=True,
    )
    store = RunStore.open(STORE)
    store.save_batch(
        BatchRecord(
            batch_id=BATCH_ID,
            started_at=utc_now(),
            plan=plan.to_mapping(),
            run_budget=Decimal("0.02"),
            batch_budget=Decimal("0.50"),
            status=BatchStatus.STOPPED,
            cost=Decimal(0),
        )
    )
    bar = tmp_path / "quality_bar.json"
    bar.write_text(json.dumps({"id": "bar/v1", "min_pass_rate": 0.9, "reason": "a test bar"}))
    monkeypatch.setattr(swarm_command, "bar_path", lambda: bar)
    answer_key = tmp_path / "answer_key.json"
    answer_key.write_text(
        json.dumps(
            {"format_version": FORMAT_VERSION, "seed": 1, "product_count": 0, "problems": []}
        )
    )
    monkeypatch.setattr(swarm_command, "run_passes", lambda missions, truth: lambda record: False)
    return ["swarm", "resume", BATCH_ID, "--feed", str(feed), "--answer-key", str(answer_key)]


def saved_runs() -> int:
    return len(RunStore.open(STORE).batch_runs(BATCH_ID))


def test_the_second_failure_eliminates_the_setup_and_resume_keeps_it_eliminated(
    monkeypatch: pytest.MonkeyPatch, sweep: list[str]
) -> None:
    built = model_per_cell(monkeypatch)

    first = runner.invoke(cli.app, [*sweep, "--workers", "1"])

    assert first.exit_code == 0, first.output
    assert saved_runs() == 2
    assert ELIMINATED in first.stdout

    again = runner.invoke(cli.app, [*sweep, "--workers", "1"])

    assert again.exit_code == 0, again.output
    assert len(built) == 2
    assert saved_runs() == 2
    assert ELIMINATED in again.stdout


def test_no_eliminate_runs_the_skipped_cells(
    monkeypatch: pytest.MonkeyPatch, sweep: list[str]
) -> None:
    model_per_cell(monkeypatch)
    runner.invoke(cli.app, [*sweep, "--workers", "1"])

    result = runner.invoke(cli.app, [*sweep, "--workers", "1", "--no-eliminate"])

    assert result.exit_code == 0, result.output
    assert saved_runs() == 18
    assert "Eliminated" not in result.stdout


def test_with_no_bar_file_nothing_is_skipped(
    monkeypatch: pytest.MonkeyPatch, sweep: list[str], tmp_path: Path
) -> None:
    model_per_cell(monkeypatch)
    monkeypatch.setattr(swarm_command, "bar_path", lambda: tmp_path / "no_bar.json")

    result = runner.invoke(cli.app, [*sweep, "--workers", "1"])

    assert result.exit_code == 0, result.output
    assert saved_runs() == 18
