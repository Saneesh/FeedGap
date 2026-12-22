"""Tests for the SQLite run store: save, load, and never replace."""

from datetime import timedelta, timezone
from pathlib import Path

import pytest
from stored_runs import START, a_run, a_step, picked_run

from feedgap.runs.store import DuplicateRunError, RunStore, UnknownRunError
from feedgap.shop.agent import Outcome


def test_a_picked_run_saves_and_loads_equal(tmp_path: Path) -> None:
    store = RunStore.open(tmp_path / "runs.sqlite")
    record = picked_run()

    store.save(record)

    assert store.load("run-1") == record


def test_empty_values_and_an_error_run_load_equal(tmp_path: Path) -> None:
    store = RunStore.open(tmp_path / "runs.sqlite")
    empty_step = a_step(
        reply_id=None,
        finish_reason=None,
        input_tokens=None,
        output_tokens=None,
        reasoning_tokens=None,
        cache_read_tokens=None,
        cost=None,
    )
    record = a_run(empty_step, outcome=Outcome.ERROR, error="APIError: rate limited")

    store.save(record)

    assert store.load("run-1") == record


def test_times_are_stored_in_utc(tmp_path: Path) -> None:
    store = RunStore.open(tmp_path / "runs.sqlite")
    india = timezone(timedelta(hours=5, minutes=30))
    record = picked_run(started_at=START.astimezone(india))

    store.save(record)
    loaded = store.load("run-1")

    assert loaded.started_at == START
    assert loaded.started_at.utcoffset() == timedelta(0)


def test_the_folder_is_created_when_missing(tmp_path: Path) -> None:
    path = tmp_path / "data" / "runs" / "runs.sqlite"

    RunStore.open(path).save(picked_run())

    assert path.is_file()


def test_an_unknown_run_id_fails_naming_it(tmp_path: Path) -> None:
    store = RunStore.open(tmp_path / "runs.sqlite")

    with pytest.raises(UnknownRunError, match="run-404"):
        store.load("run-404")


def test_saving_the_same_run_twice_fails_and_keeps_one_copy(tmp_path: Path) -> None:
    store = RunStore.open(tmp_path / "runs.sqlite")
    record = picked_run()
    store.save(record)

    with pytest.raises(DuplicateRunError, match="run-1"):
        store.save(picked_run(outcome=Outcome.ERROR, error="changed"))

    assert store.load("run-1") == record
    assert store.run_ids() == ("run-1",)
