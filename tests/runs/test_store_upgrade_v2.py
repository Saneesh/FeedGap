"""Tests for opening a stage 5 (format version 2) run store, which upgrades it to version 3.

Version 3 adds each run's reasoning effort and max steps (stage 6). Stage 5's runs had neither on
record, so both load as None.
"""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from stored_runs import START, a_run, picked_run

from feedgap.runs.store import RunStore
from feedgap.swarm.plan import Plan

# Stage 5's tables, frozen here so this test keeps describing a real version 2 file whatever the
# store's code becomes.
V2_SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE runs (
    run_id TEXT PRIMARY KEY, trace_id TEXT, mission_id TEXT NOT NULL, provider TEXT NOT NULL,
    model TEXT NOT NULL, prompt_id TEXT NOT NULL, prompt_fingerprint TEXT NOT NULL,
    tools_fingerprint TEXT NOT NULL, code_version TEXT NOT NULL, price_version TEXT,
    started_at TEXT NOT NULL, outcome TEXT NOT NULL, pick TEXT, error TEXT,
    persona_id TEXT, persona_fingerprint TEXT, runner TEXT NOT NULL DEFAULT 'agent',
    batch_id TEXT, repeat INTEGER, merchant_id TEXT NOT NULL DEFAULT 'demo', feed_fingerprint TEXT
);
CREATE TABLE steps (
    run_id TEXT NOT NULL REFERENCES runs (run_id), step_number INTEGER NOT NULL, reply_id TEXT,
    started_at TEXT NOT NULL, duration_seconds REAL NOT NULL, finish_reason TEXT,
    text TEXT NOT NULL, input_tokens INTEGER, output_tokens INTEGER, reasoning_tokens INTEGER,
    cache_read_tokens INTEGER, cost TEXT, attempts INTEGER NOT NULL DEFAULT 1,
    rate_limit_wait_seconds REAL NOT NULL DEFAULT 0, cached INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (run_id, step_number)
);
CREATE TABLE tool_calls (
    run_id TEXT NOT NULL, step_number INTEGER NOT NULL, call_number INTEGER NOT NULL,
    name TEXT NOT NULL, args TEXT NOT NULL, result TEXT NOT NULL,
    PRIMARY KEY (run_id, step_number, call_number),
    FOREIGN KEY (run_id, step_number) REFERENCES steps (run_id, step_number)
);
CREATE TABLE batches (
    batch_id TEXT PRIMARY KEY, started_at TEXT NOT NULL, plan TEXT NOT NULL, run_budget TEXT,
    batch_budget TEXT, status TEXT NOT NULL, cost TEXT NOT NULL
);
INSERT INTO meta VALUES ('format_version', '2');
"""

STARTED = START.isoformat(timespec="microseconds")
BATCH = "batch-5"
# A stage 5 plan: no efforts or max steps in it.
PLAN = {
    "personas": ["careful/v1"],
    "missions": ["family-dishwasher"],
    "repeats": 1,
    "runners": ["agent", "workflow"],
    "prompt_id": "shopper/v2",
    "model": "groq:openai/gpt-oss-20b",
    "feed_fingerprint": "f" * 64,
}


def _v2_store(path: Path) -> None:
    """A version 2 file with one running batch and two of its runs, each with one step."""
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.executescript(V2_SCHEMA)
        connection.execute(
            "INSERT INTO batches VALUES (?, ?, ?, '0.02', '0.50', 'rate_limited', '0.001')",
            (BATCH, STARTED, json.dumps(PLAN)),
        )
        for run_id, runner in (("old-1", "agent"), ("old-2", "workflow")):
            connection.execute(
                "INSERT INTO runs VALUES (?, NULL, 'family-dishwasher', 'groq', 'gpt-oss',"
                " 'shopper/v2', ?, ?, '0.1.0', NULL, ?, 'no_pick', NULL, NULL, 'careful/v1',"
                " ?, ?, ?, 1, 'demo', ?)",
                (run_id, "0" * 64, "1" * 64, STARTED, "2" * 64, runner, BATCH, "f" * 64),
            )
            connection.execute(
                "INSERT INTO steps VALUES (?, 1, 'r', ?, 1.5, 'stop', '', 100, 10, NULL, NULL,"
                " '0.0001', 1, 0, 0)",
                (run_id, STARTED),
            )


def _version(path: Path) -> str:
    with closing(sqlite3.connect(path)) as connection:
        row = connection.execute("SELECT value FROM meta WHERE key = 'format_version'").fetchone()
        return row[0]


def test_a_version_2_store_opens_as_version_3_with_a_backup(tmp_path: Path) -> None:
    path = tmp_path / "runs.sqlite"
    _v2_store(path)
    before = path.read_bytes()

    RunStore.open(path)

    assert _version(path) == "3"
    assert (tmp_path / "runs.sqlite.v2.bak").read_bytes() == before


def test_upgraded_runs_and_batch_load_unchanged_with_no_effort_or_max_steps(
    tmp_path: Path,
) -> None:
    path = tmp_path / "runs.sqlite"
    _v2_store(path)

    store = RunStore.open(path)

    runs = store.batch_runs(BATCH)
    assert [(run.run_id, run.runner) for run in runs] == [("old-1", "agent"), ("old-2", "workflow")]
    for run in runs:
        assert run.persona_id == "careful/v1"
        assert run.repeat == 1
        assert run.feed_fingerprint == "f" * 64
        assert run.reasoning_effort is None
        assert run.max_steps is None
    batch = store.load_batch(BATCH)
    assert batch.plan == PLAN


def test_the_upgraded_batch_can_still_be_resumed(tmp_path: Path) -> None:
    # Resume reads the batch's plan and its saved runs, and runs the cells without a run.
    path = tmp_path / "runs.sqlite"
    _v2_store(path)

    store = RunStore.open(path)

    plan = Plan.from_mapping(store.load_batch(BATCH).plan)
    done = {
        (run.persona_id, run.mission_id, run.repeat, run.runner) for run in store.batch_runs(BATCH)
    }
    missing = [
        cell
        for cell in plan.cells()
        if (cell.persona_id, cell.mission_id, cell.repeat, cell.runner) not in done
    ]
    assert missing == []
    store.save(picked_run("new-1"))
    assert store.load("new-1") == picked_run("new-1")


def test_a_run_with_effort_and_max_steps_round_trips(tmp_path: Path) -> None:
    store = RunStore.open(tmp_path / "runs.sqlite")
    record = a_run(run_id="set-1", reasoning_effort="high", max_steps=4)

    store.save(record)

    loaded = store.load("set-1")
    assert (loaded.reasoning_effort, loaded.max_steps) == ("high", 4)
    assert loaded == record
