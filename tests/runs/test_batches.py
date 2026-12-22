"""Tests for the swarm batches the run store keeps, and the round trip of a batch run."""

from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest
from stored_runs import START, a_step, picked_run

from feedgap.runs.store import BatchRecord, BatchStatus, RunStore, UnknownBatchError

PLAN = {
    "personas": ["careful/v1", "hurried/v1"],
    "missions": ["slim-quiet-dishwasher"],
    "repeats": 2,
    "runners": ["agent", "workflow"],
    "prompt": "shopper/v2",
    "model": "groq:openai/gpt-oss-20b",
    "feed_fingerprint": "f" * 64,
}


def _batch(**fields: object) -> BatchRecord:
    batch = BatchRecord(
        batch_id="B1",
        started_at=START,
        plan=PLAN,
        run_budget=Decimal("0.02"),
        batch_budget=Decimal("0.50"),
        status=BatchStatus.RUNNING,
        cost=Decimal(0),
    )
    return replace(batch, **fields)


def test_a_workflow_batch_run_with_a_persona_round_trips(tmp_path: Path) -> None:
    store = RunStore.open(tmp_path / "runs.sqlite")
    record = picked_run(
        "run-b1",
        runner="workflow",
        persona_id="careful/v1",
        persona_fingerprint="2" * 64,
        batch_id="B1",
        repeat=2,
        merchant_id="demo",
        feed_fingerprint="f" * 64,
    )

    store.save(record)

    assert store.load("run-b1") == record


def test_a_steps_attempts_wait_and_cached_flag_round_trip(tmp_path: Path) -> None:
    store = RunStore.open(tmp_path / "runs.sqlite")
    steps = (
        a_step(attempts=3, rate_limit_wait_seconds=12.5),
        a_step(attempts=0, cached=True, cost=Decimal(0)),
    )
    record = replace(picked_run("run-steps"), steps=steps)

    store.save(record)

    assert store.load("run-steps") == record


def test_a_batch_saved_running_and_marked_budget_keeps_its_plan(tmp_path: Path) -> None:
    store = RunStore.open(tmp_path / "runs.sqlite")
    store.save_batch(_batch())

    store.update_batch("B1", BatchStatus.BUDGET, Decimal("0.0475"))

    loaded = store.load_batch("B1")
    assert loaded == _batch(status=BatchStatus.BUDGET, cost=Decimal("0.0475"))
    assert loaded.plan == PLAN


def test_a_batch_without_caps_round_trips(tmp_path: Path) -> None:
    store = RunStore.open(tmp_path / "runs.sqlite")
    batch = _batch(run_budget=None, batch_budget=None)

    store.save_batch(batch)

    assert store.load_batch("B1") == batch


def test_an_unknown_batch_fails_naming_it(tmp_path: Path) -> None:
    store = RunStore.open(tmp_path / "runs.sqlite")

    with pytest.raises(UnknownBatchError, match="'B9'"):
        store.load_batch("B9")


def test_a_batchs_runs_are_listed_oldest_first(tmp_path: Path) -> None:
    store = RunStore.open(tmp_path / "runs.sqlite")
    store.save_batch(_batch())
    store.save(picked_run("in-1", batch_id="B1", repeat=1))
    store.save(picked_run("other", batch_id="B2", repeat=1))
    store.save(picked_run("in-2", batch_id="B1", repeat=2))

    assert [record.run_id for record in store.batch_runs("B1")] == ["in-1", "in-2"]
