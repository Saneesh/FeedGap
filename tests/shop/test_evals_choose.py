"""Tests for `feedgap evals choose` (task 6.2), on the prepared sweep batch of the report's tests:
a cleared setup is written to the chosen setup file; an eliminated one, or one not in the batch,
is refused and nothing is written. Any model call fails the test."""

import json
from pathlib import Path

import pytest
from test_evals_report import BATCH_ID, prepared_batch
from typer.testing import CliRunner

from feedgap import cli
from feedgap.evals import command as evals_command

runner = CliRunner()

pytestmark = pytest.mark.usefixtures("no_network", "isolated", "configured")


@pytest.fixture
def chosen_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    path = tmp_path / "evals_data" / "chosen_setup.json"
    monkeypatch.setattr(evals_command, "chosen_path", lambda: path)
    return path


@pytest.fixture
def batch(monkeypatch: pytest.MonkeyPatch, feed: Path, tmp_path: Path) -> list[str]:
    return prepared_batch(monkeypatch, feed, tmp_path)


def choose(batch: list[str], setup_id: str, *options: str) -> tuple[int, str]:
    result = runner.invoke(cli.app, ["evals", "choose", *batch, "--setup", setup_id, *options])
    return result.exit_code, result.output


def test_a_cleared_setup_is_written_with_its_scores_bar_batch_and_tolerance(
    batch: list[str], chosen_file: Path
) -> None:
    code, output = choose(batch, "workflow/low/3")

    assert code == 0, output
    assert f"Chose workflow/low/3 from batch {BATCH_ID}" in output
    assert str(chosen_file) in output
    written = json.loads(chosen_file.read_text(encoding="utf-8"))
    assert written["setup"] == {
        "runner": "workflow",
        "effort": "low",
        "max_steps": 3,
        "prompt_id": "workflow/v1",
        "model": "groq:openai/gpt-oss-20b",
    }
    assert written["bar_id"] == "bar/v1"
    assert written["batch_id"] == BATCH_ID
    assert written["cost_tolerance"] == 0.1
    assert written["eval_set"] == {
        "personas": ["careful/v1", "hurried/v1"],
        "missions": ["slim-quiet-dishwasher"],
        "repeats": 1,
    }
    assert written["feed_fingerprint"] == "f" * 64
    assert written["scores"]["runs"] == 2
    assert written["scores"]["pass_rate"] == 1.0
    assert written["scores"]["cost_per_completed"] == "0.001"


def test_the_tolerance_can_be_set(batch: list[str], chosen_file: Path) -> None:
    code, output = choose(batch, "agent/low/8", "--tolerance", "0.25")

    assert code == 0, output
    assert json.loads(chosen_file.read_text(encoding="utf-8"))["cost_tolerance"] == 0.25


def test_an_eliminated_setup_is_refused_and_nothing_is_written(
    batch: list[str], chosen_file: Path
) -> None:
    code, output = choose(batch, "workflow/default/3")

    assert code == 1
    assert "workflow/default/3 didn't clear the bar: eliminated after 1 of 2 runs" in output
    assert not chosen_file.exists()


def test_a_setup_not_in_the_batch_is_refused_and_nothing_is_written(
    batch: list[str], chosen_file: Path
) -> None:
    code, output = choose(batch, "agent/high/4")

    assert code == 1
    assert f"agent/high/4 is not in batch {BATCH_ID}" in output
    assert not chosen_file.exists()
