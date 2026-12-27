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
    assert "2 picked, 0 no_pick, 0 step_limit, 0 budget, 1 error" in result.output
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


@pytest.fixture
def swarm_store(tmp_path: Path) -> Path:
    """Runs of two personas on both runners in batch B1, one run outside any batch, and one
    budget run with two cached calls."""
    path = tmp_path / "runs.sqlite"
    store = RunStore.open(path)
    for persona in ("careful/v1", "hurried/v1"):
        for runner_name in ("agent", "workflow"):
            store.save(
                picked_run(
                    f"{persona}-{runner_name}",
                    persona_id=persona,
                    runner=runner_name,
                    batch_id="B1",
                    repeat=1,
                )
            )
    store.save(picked_run("solo", merchant_id="acme"))
    cached = (a_step(attempts=0, cached=True), a_step(attempts=0, cached=True), a_step())
    store.save(a_run(*cached, run_id="capped", outcome=Outcome.BUDGET, batch_id="B2", repeat=1))
    return path


def _runs(path: Path, *args: str) -> str:
    result = runner.invoke(cli.app, ["runs", "--store", str(path), *args])
    assert result.exit_code == 0, result.output
    return result.output


def test_a_budget_run_and_cached_calls_are_counted(swarm_store: Path) -> None:
    output = _runs(swarm_store, "--outcome", "budget")

    assert "All runs: 1 run" in output
    assert "0 picked, 0 no_pick, 0 step_limit, 1 budget, 0 error" in output
    assert "cached:   2 calls" in output


def test_by_persona_and_runner_gives_one_block_per_pair_with_none_for_no_persona(
    swarm_store: Path,
) -> None:
    output = _runs(swarm_store, "--by", "persona", "--by", "runner")

    assert "persona=careful/v1, runner=agent: 1 run" in output
    assert "persona=careful/v1, runner=workflow: 1 run" in output
    assert "persona=hurried/v1, runner=agent: 1 run" in output
    assert "persona=hurried/v1, runner=workflow: 1 run" in output
    assert "persona=none, runner=agent: 2 runs" in output


def test_by_batch_and_by_merchant(swarm_store: Path) -> None:
    by_batch = _runs(swarm_store, "--by", "batch")
    by_merchant = _runs(swarm_store, "--by", "merchant")

    assert "batch=B1: 4 runs" in by_batch
    assert "batch=B2: 1 run" in by_batch
    assert "batch=none: 1 run" in by_batch
    assert "merchant=acme: 1 run" in by_merchant
    assert "merchant=demo: 5 runs" in by_merchant


def test_batch_and_persona_filters_combine(swarm_store: Path) -> None:
    output = _runs(swarm_store, "--batch", "B1", "--persona", "hurried/v1")

    assert "All runs: 2 runs" in output


def test_runner_and_merchant_filters(swarm_store: Path) -> None:
    assert "All runs: 2 runs" in _runs(swarm_store, "--runner", "workflow")
    assert "All runs: 1 run" in _runs(swarm_store, "--merchant", "acme")


def test_runs_prints_the_provider_cache_share(tmp_path: Path) -> None:
    path = tmp_path / "runs.sqlite"
    store = RunStore.open(path)
    store.save(a_run(a_step(input_tokens=4000, cache_read_tokens=1000), run_id="run-a"))

    result = runner.invoke(cli.app, ["runs", "--store", str(path)])

    assert result.exit_code == 0, result.output
    assert "  prompt cache: 25% of input tokens" in result.output


# Stage 6: the reasoning effort and step limit each run was made with.


@pytest.fixture
def setup_store(tmp_path: Path) -> Path:
    path = tmp_path / "runs.sqlite"
    store = RunStore.open(path)
    store.save(picked_run("low-4", reasoning_effort="low", max_steps=4))
    store.save(picked_run("low-8", reasoning_effort="low", max_steps=8))
    store.save(picked_run("high-4", reasoning_effort="high", max_steps=4))
    # A run from before stage 6: no effort and no step limit on record.
    store.save(picked_run("older"))
    return path


def test_by_effort_groups_runs_with_default_for_no_effort(setup_store: Path) -> None:
    output = _runs(setup_store, "--by", "effort")

    assert "effort=low: 2 runs" in output
    assert "effort=high: 1 run" in output
    assert "effort=default: 1 run" in output


def test_by_max_steps_shows_unknown_for_older_runs(setup_store: Path) -> None:
    output = _runs(setup_store, "--by", "max_steps")

    assert "max_steps=4: 2 runs" in output
    assert "max_steps=8: 1 run" in output
    assert "max_steps=unknown: 1 run" in output


def test_effort_and_max_steps_filters_combine(setup_store: Path) -> None:
    assert "All runs: 1 run" in _runs(setup_store, "--effort", "low", "--max-steps", "4")
    assert "All runs: 2 runs" in _runs(setup_store, "--effort", "low")
    assert "All runs: 1 run" in _runs(setup_store, "--effort", "default")


def test_an_unknown_effort_filter_fails_naming_the_choices(setup_store: Path) -> None:
    result = runner.invoke(cli.app, ["runs", "--store", str(setup_store), "--effort", "max"])

    assert result.exit_code != 0
    for choice in ("low", "medium", "high", "default"):
        assert choice in result.output
