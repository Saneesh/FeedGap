"""Tests for `feedgap evals sweep`: the grid's setups on the clean feed, as one swarm batch."""

from pathlib import Path

import pytest
from test_shop_cli import refuse_model
from typer.testing import CliRunner

from feedgap import cli

runner = CliRunner()

pytestmark = pytest.mark.usefixtures("no_network", "isolated", "configured")

CLEAN = Path("data") / "generated" / "clean"


@pytest.fixture
def clean_feed(monkeypatch: pytest.MonkeyPatch, configured: None) -> Path:
    """The synthetic clean catalog, made as `feedgap data generate --clean` makes it, and a model
    that takes a reasoning effort; any model call fails the test. It asks for `configured` so that
    fixture sets its model first, and this one's replaces it."""
    result = runner.invoke(cli.app, ["data", "generate", "--clean"])
    assert result.exit_code == 0, result.output
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:openai/gpt-oss-20b")
    refuse_model(monkeypatch)
    return CLEAN / "feed.jsonl"


def dry_run(*options: str) -> str:
    result = runner.invoke(cli.app, ["evals", "sweep", "--dry-run", *options])
    assert result.exit_code == 0, result.output
    return result.stdout


@pytest.mark.usefixtures("clean_feed")
def test_the_default_sweep_is_9_setups_and_162_cells_within_the_batch_caps() -> None:
    out = dry_run()

    assert "Cells:       162 (3 personas × 6 missions × 1 repeat × 9 setups)" in out
    assert (
        "Setups:      9, cheapest first: workflow/low/3, workflow/medium/3, workflow/high/3, "
        "agent/low/4, agent/medium/4, agent/high/4, agent/low/8, agent/medium/8, agent/high/8"
    ) in out
    assert (
        "Bar:         bar/v1: pass rate at least 0.9, setups that can't clear it are eliminated"
    ) in out
    assert "Run cap:     $0.02" in out
    assert "Batch cap:   $0.50" in out
    assert "Nothing was run or saved." in out
    assert not Path("data/runs/runs.sqlite").exists()


@pytest.mark.usefixtures("clean_feed")
def test_one_runner_effort_and_step_limit_is_the_baseline_alone() -> None:
    out = dry_run("--runners", "agent", "--efforts", "default", "--max-steps", "8")

    assert "Cells:       18 (3 personas × 6 missions × 1 repeat × 1 setup)" in out
    assert "Setups:      1, cheapest first: agent/default/8" in out


@pytest.mark.usefixtures("clean_feed")
def test_an_unknown_effort_or_step_limit_is_refused() -> None:
    effort = runner.invoke(cli.app, ["evals", "sweep", "--dry-run", "--efforts", "extreme"])
    steps = runner.invoke(cli.app, ["evals", "sweep", "--dry-run", "--max-steps", "four"])

    assert effort.exit_code != 0
    assert "extreme" in effort.output
    assert steps.exit_code != 0
    assert "four" in steps.output


def test_with_no_clean_feed_it_says_how_to_make_one(monkeypatch: pytest.MonkeyPatch) -> None:
    refuse_model(monkeypatch)

    result = runner.invoke(cli.app, ["evals", "sweep", "--dry-run"])

    assert result.exit_code == 1
    assert f"There is no clean feed at {CLEAN / 'feed.jsonl'}" in result.output
    assert "feedgap data generate --clean" in result.output


def test_evals_help_lists_its_commands() -> None:
    result = runner.invoke(cli.app, ["evals", "--help"])

    assert result.exit_code == 0
    assert "sweep" in result.stdout
