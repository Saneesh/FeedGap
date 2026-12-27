"""Tests for opening a stage 3 (format version 1) run store, which upgrades it to version 3."""

import sqlite3
from contextlib import closing
from pathlib import Path

from stored_runs import START, picked_run

from feedgap.runs.store import RunStore

# Stage 3's tables, frozen here so this test keeps describing a real version 1 file whatever the
# store's code becomes.
V1_SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE runs (
    run_id TEXT PRIMARY KEY, trace_id TEXT, mission_id TEXT NOT NULL, provider TEXT NOT NULL,
    model TEXT NOT NULL, prompt_id TEXT NOT NULL, prompt_fingerprint TEXT NOT NULL,
    tools_fingerprint TEXT NOT NULL, code_version TEXT NOT NULL, price_version TEXT,
    started_at TEXT NOT NULL, outcome TEXT NOT NULL, pick TEXT, error TEXT
);
CREATE TABLE steps (
    run_id TEXT NOT NULL REFERENCES runs (run_id), step_number INTEGER NOT NULL, reply_id TEXT,
    started_at TEXT NOT NULL, duration_seconds REAL NOT NULL, finish_reason TEXT,
    text TEXT NOT NULL, input_tokens INTEGER, output_tokens INTEGER, reasoning_tokens INTEGER,
    cache_read_tokens INTEGER, cost TEXT, PRIMARY KEY (run_id, step_number)
);
CREATE TABLE tool_calls (
    run_id TEXT NOT NULL, step_number INTEGER NOT NULL, call_number INTEGER NOT NULL,
    name TEXT NOT NULL, args TEXT NOT NULL, result TEXT NOT NULL,
    PRIMARY KEY (run_id, step_number, call_number),
    FOREIGN KEY (run_id, step_number) REFERENCES steps (run_id, step_number)
);
INSERT INTO meta VALUES ('format_version', '1');
"""

STARTED = START.isoformat(timespec="microseconds")


def _v1_store(path: Path) -> None:
    """A version 1 file with two runs, each with one step and one tool call."""
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.executescript(V1_SCHEMA)
        for run_id in ("old-1", "old-2"):
            connection.execute(
                "INSERT INTO runs VALUES (?, NULL, 'family-dishwasher', 'groq', 'm', 'shopper/v1',"
                " ?, ?, '0.1.0', NULL, ?, 'no_pick', NULL, NULL)",
                (run_id, "0" * 64, "1" * 64, STARTED),
            )
            connection.execute(
                "INSERT INTO steps VALUES (?, 1, 'r', ?, 1.5, 'stop', '', 100, 10, NULL, NULL,"
                " '0.0001')",
                (run_id, STARTED),
            )
            connection.execute(
                "INSERT INTO tool_calls VALUES (?, 1, 1, 'list_fields', '{}', '{\"ok\": true}')",
                (run_id,),
            )


def _version(path: Path) -> str:
    with closing(sqlite3.connect(path)) as connection:
        return connection.execute("SELECT value FROM meta WHERE key = 'format_version'").fetchone()[
            0
        ]


def test_a_version_1_store_opens_as_version_3_with_a_backup(tmp_path: Path) -> None:
    path = tmp_path / "runs.sqlite"
    _v1_store(path)
    before = path.read_bytes()

    RunStore.open(path)

    assert _version(path) == "3"
    backup = tmp_path / "runs.sqlite.v1.bak"
    assert backup.read_bytes() == before
    # Straight from version 1 to 3, in one step: no version 2 backup in between.
    assert not (tmp_path / "runs.sqlite.v2.bak").exists()


def test_upgraded_runs_load_as_agent_runs_with_no_persona_or_batch(tmp_path: Path) -> None:
    path = tmp_path / "runs.sqlite"
    _v1_store(path)

    store = RunStore.open(path)

    assert store.run_ids() == ("old-1", "old-2")
    for run_id in store.run_ids():
        record = store.load(run_id)
        assert record.runner == "agent"
        assert record.persona_id is None
        assert record.batch_id is None
        assert record.repeat is None
        assert record.merchant_id == "demo"
        assert record.feed_fingerprint is None
        assert record.reasoning_effort is None
        assert record.max_steps is None
        assert record.steps[0].attempts == 1
        assert record.steps[0].cached is False
        assert record.steps[0].tool_calls[0].name == "list_fields"


def test_new_runs_can_be_saved_after_the_upgrade(tmp_path: Path) -> None:
    path = tmp_path / "runs.sqlite"
    _v1_store(path)
    store = RunStore.open(path)
    record = picked_run("new-1")

    store.save(record)

    assert store.load("new-1") == record


def test_opening_an_upgraded_store_again_changes_nothing(tmp_path: Path) -> None:
    path = tmp_path / "runs.sqlite"
    _v1_store(path)
    RunStore.open(path)
    backup = (tmp_path / "runs.sqlite.v1.bak").read_bytes()

    RunStore.open(path)

    assert _version(path) == "3"
    assert (tmp_path / "runs.sqlite.v1.bak").read_bytes() == backup
