"""Tests for `feedgap runs` and `feedgap runs show`, over a store in a temporary folder."""

import socket
from pathlib import Path
from typing import Any

import pytest
from stored_runs import a_run, a_step, picked_run
from typer.testing import CliRunner

from feedgap import cli
from feedgap.runs.store import RunStore
from feedgap.shop.agent import Outcome

runner = CliRunner()


@pytest.fixture(autouse=True)
def no_model_and_no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail any test that builds a model client or opens a network connection."""

    def refuse(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("feedgap runs must not call a model or open a connection")

    monkeypatch.setattr(cli, "chat_model_for", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)


@pytest.fixture
def store_path(tmp_path: Path) -> Path:
    path = tmp_path / "runs.sqlite"
    store = RunStore.open(path)
    store.save(picked_run("run-a"))
    store.save(picked_run("run-b", prompt_id="shopper/v2"))
    store.save(a_run(a_step(), run_id="run-c", outcome=Outcome.ERROR, error="APIError"))
    return path


def test_runs_prints_the_totals(store_path: Path) -> None:
    result = runner.invoke(cli.app, ["runs", "--store", str(store_path)])

    assert result.exit_code == 0, result.output
    assert "All runs: 3 runs" in result.output
    assert "2 picked, 0 no_pick, 0 step_limit, 1 error" in result.output
    # Two picked runs at 0.00119 each; the error run has no cost.
    assert "$0.00238 (1 run without cost)" in result.output


def test_runs_by_prompt_prints_a_block_per_prompt(store_path: Path) -> None:
    result = runner.invoke(cli.app, ["runs", "--store", str(store_path), "--by", "prompt"])

    assert result.exit_code == 0, result.output
    assert "prompt=shopper/v1: 2 runs" in result.output
    assert "prompt=shopper/v2: 1 run" in result.output


def test_filters_and_two_by_fields(store_path: Path) -> None:
    args = ["runs", "--store", str(store_path), "--outcome", "picked"]
    result = runner.invoke(cli.app, [*args, "--by", "prompt", "--by", "outcome"])

    assert result.exit_code == 0, result.output
    assert "All runs: 2 runs" in result.output
    assert "prompt=shopper/v1, outcome=picked: 1 run" in result.output


def test_an_empty_store_says_no_runs_match(tmp_path: Path) -> None:
    path = tmp_path / "runs.sqlite"
    RunStore.open(path)

    result = runner.invoke(cli.app, ["runs", "--store", str(path)])

    assert result.exit_code == 0, result.output
    assert "No runs match." in result.output


def test_a_missing_store_says_no_runs_and_creates_nothing(tmp_path: Path) -> None:
    path = tmp_path / "runs.sqlite"

    result = runner.invoke(cli.app, ["runs", "--store", str(path)])

    assert result.exit_code == 0, result.output
    assert "No runs match." in result.output
    assert not path.exists()


def test_a_bad_since_exits_naming_the_forms(store_path: Path) -> None:
    result = runner.invoke(cli.app, ["runs", "--store", str(store_path), "--since", "soon"])

    assert result.exit_code == 1
    assert "28d" in result.output


def test_show_prints_the_steps_pick_cost_and_ids(store_path: Path) -> None:
    result = runner.invoke(cli.app, ["runs", "show", "run-a", "--store", str(store_path)])

    assert result.exit_code == 0, result.output
    assert "Step 3" in result.output
    assert "Pick:     DW-008" in result.output
    assert "Cost:     $0.00119" in result.output
    assert f"Trace ID: {'ab' * 16}" in result.output
    assert f"Prompt:   shopper/v1, fingerprint {'0' * 64}" in result.output
    assert f"Tools:    fingerprint {'1' * 64}" in result.output
    assert "Code:     0.1.0" in result.output
    assert "Prices:   2026-12-22" in result.output


def test_show_says_when_a_run_has_no_cost_or_trace(store_path: Path) -> None:
    result = runner.invoke(cli.app, ["runs", "show", "run-c", "--store", str(store_path)])

    assert result.exit_code == 0, result.output
    assert "Cost:     none (unpriced model or tokens not reported)" in result.output
    assert "Trace ID: none (not traced)" in result.output
    assert "Prices:   none" in result.output


def test_show_an_unknown_id_exits_naming_it(store_path: Path) -> None:
    result = runner.invoke(cli.app, ["runs", "show", "run-404", "--store", str(store_path)])

    assert result.exit_code == 1
    assert "run-404" in result.output
