"""The run store: every shopper run's record, kept in one SQLite file.

`sqlite3` is Python's built-in driver for SQLite, a database that lives in a single file and needs
no server. A run is saved as one row in `runs`, one row per step in `steps` and one row per tool
call in `tool_calls`. Times are ISO-8601 UTC text and costs decimal text, so loading gives back
exactly what was saved.
"""

import json
import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType
from typing import Any

from feedgap.shop.agent import Outcome, RunRecord, Step, ToolCallRecord
from feedgap.shop.pick import Pick

DEFAULT_STORE_PATH = Path("data/runs/runs.sqlite")

# The layout of the tables below. A later FeedGap that changes them writes a higher number, so an
# older FeedGap refuses that file instead of misreading it.
FORMAT_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    trace_id TEXT,
    mission_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    prompt_id TEXT NOT NULL,
    prompt_fingerprint TEXT NOT NULL,
    tools_fingerprint TEXT NOT NULL,
    code_version TEXT NOT NULL,
    price_version TEXT,
    started_at TEXT NOT NULL,
    outcome TEXT NOT NULL,
    pick TEXT,
    error TEXT
);
CREATE TABLE IF NOT EXISTS steps (
    run_id TEXT NOT NULL REFERENCES runs (run_id),
    step_number INTEGER NOT NULL,
    reply_id TEXT,
    started_at TEXT NOT NULL,
    duration_seconds REAL NOT NULL,
    finish_reason TEXT,
    text TEXT NOT NULL,
    input_tokens INTEGER,
    output_tokens INTEGER,
    reasoning_tokens INTEGER,
    cache_read_tokens INTEGER,
    cost TEXT,
    PRIMARY KEY (run_id, step_number)
);
CREATE TABLE IF NOT EXISTS tool_calls (
    run_id TEXT NOT NULL,
    step_number INTEGER NOT NULL,
    call_number INTEGER NOT NULL,
    name TEXT NOT NULL,
    args TEXT NOT NULL,
    result TEXT NOT NULL,
    PRIMARY KEY (run_id, step_number, call_number),
    FOREIGN KEY (run_id, step_number) REFERENCES steps (run_id, step_number)
);
"""


class RunStoreError(Exception):
    """Raised when the run store can't do what was asked."""


class StoreVersionError(RunStoreError):
    """Raised when the store was written in a format this FeedGap doesn't know."""

    def __init__(self, path: Path, found: str) -> None:
        super().__init__(
            f"Run store {path} has format version {found}; this FeedGap reads and writes "
            f"version {FORMAT_VERSION}. Use a FeedGap that knows version {found}, or another "
            "store file."
        )


class UnknownRunError(RunStoreError):
    """Raised when no run with the given ID is stored."""

    def __init__(self, run_id: str) -> None:
        super().__init__(f"No stored run has the ID {run_id!r}.")


class DuplicateRunError(RunStoreError):
    """Raised when a run with the same ID is already stored. The stored run is kept."""

    def __init__(self, run_id: str) -> None:
        super().__init__(f"A run with the ID {run_id!r} is already stored; it was not replaced.")


@dataclass(frozen=True)
class RunFilter:
    """Which runs to select. Each field left as None selects every run; set fields combine with
    "and".

    `min_reasoning_tokens` keeps runs whose steps used at least that many reasoning tokens in
    total; `min_call_seconds` keeps runs with at least one model call that long.
    """

    since: datetime | None = None
    outcome: Outcome | None = None
    provider: str | None = None
    model: str | None = None
    prompt: str | None = None
    mission: str | None = None
    min_reasoning_tokens: int | None = None
    min_call_seconds: float | None = None


@dataclass(frozen=True)
class RunStore:
    """One SQLite file of runs. Each method opens its own connection and closes it again."""

    path: Path

    @classmethod
    def open(cls, path: Path = DEFAULT_STORE_PATH) -> "RunStore":
        """The store at `path`, creating its folder, file and tables when missing.

        Fails without changing the file when it was written in another format version.
        """
        path.parent.mkdir(parents=True, exist_ok=True)
        store = cls(path)
        with store.connect() as connection:
            found = _stored_version(connection)
            if found is not None and found != str(FORMAT_VERSION):
                raise StoreVersionError(path, found)
            connection.executescript(_SCHEMA)
            with connection:
                connection.execute(
                    "INSERT OR IGNORE INTO meta VALUES ('format_version', ?)",
                    (str(FORMAT_VERSION),),
                )
        return store

    @contextmanager
    def connect(self) -> Generator[sqlite3.Connection]:
        """A connection whose rows can be read by column name, closed when the block ends."""
        # `closing` closes the connection at the end; on its own, `with connection:` only commits.
        with closing(sqlite3.connect(self.path)) as connection:
            connection.row_factory = sqlite3.Row
            yield connection

    def save(self, record: RunRecord) -> None:
        """Save `record` in one transaction. Fails, changing nothing, when its ID is stored."""
        with self.connect() as connection:
            try:
                # `with connection:` is one transaction: it commits at the end, or undoes every
                # insert when one fails, so a run is never stored half.
                with connection:
                    _insert(connection, record)
            except sqlite3.IntegrityError as error:
                raise DuplicateRunError(record.run_id) from error

    def load(self, run_id: str) -> RunRecord:
        """The stored run with ID `run_id`."""
        with self.connect() as connection:
            # `?` placeholders let sqlite3 insert values safely, never as part of the SQL text.
            run = connection.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
            if run is None:
                raise UnknownRunError(run_id)
            steps = connection.execute(
                "SELECT * FROM steps WHERE run_id = ? ORDER BY step_number", (run_id,)
            ).fetchall()
            calls = connection.execute(
                "SELECT * FROM tool_calls WHERE run_id = ? ORDER BY step_number, call_number",
                (run_id,),
            ).fetchall()
        return _record(run, steps, calls)

    def select(self, run_filter: RunFilter) -> tuple[RunRecord, ...]:
        """The stored runs that `run_filter` selects, oldest first."""
        where, values = _where(run_filter)
        with self.connect() as connection:
            rows = connection.execute(
                f"SELECT run_id FROM runs WHERE {where} ORDER BY started_at, run_id", values
            ).fetchall()
        return tuple(self.load(row["run_id"]) for row in rows)

    def run_ids(self) -> tuple[str, ...]:
        """Every stored run's ID, oldest first."""
        with self.connect() as connection:
            rows = connection.execute("SELECT run_id FROM runs ORDER BY started_at, run_id")
            return tuple(row["run_id"] for row in rows)


def _where(run_filter: RunFilter) -> tuple[str, tuple[object, ...]]:
    """The SQL condition for `run_filter`, with `?` for each value, and the values in order."""
    conditions = ["1 = 1"]  # always true, so the joined text is valid with no filter set
    values: list[object] = []
    columns = {
        "outcome": run_filter.outcome.value if run_filter.outcome is not None else None,
        "provider": run_filter.provider,
        "model": run_filter.model,
        "prompt_id": run_filter.prompt,
        "mission_id": run_filter.mission,
    }
    for column, value in columns.items():
        if value is not None:
            conditions.append(f"{column} = ?")
            values.append(value)
    if run_filter.since is not None:
        # Every time is stored in the same UTC text format, so comparing text compares times.
        conditions.append("started_at >= ?")
        values.append(_utc_text(run_filter.since))
    if run_filter.min_reasoning_tokens is not None:
        conditions.append(
            "run_id IN (SELECT run_id FROM steps GROUP BY run_id"
            " HAVING COALESCE(SUM(reasoning_tokens), 0) >= ?)"
        )
        values.append(run_filter.min_reasoning_tokens)
    if run_filter.min_call_seconds is not None:
        conditions.append("run_id IN (SELECT run_id FROM steps WHERE duration_seconds >= ?)")
        values.append(run_filter.min_call_seconds)
    return " AND ".join(conditions), tuple(values)


def _stored_version(connection: sqlite3.Connection) -> str | None:
    """The file's format version, or None for a new file with no `meta` table yet."""
    has_meta = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'meta'"
    ).fetchone()
    if has_meta is None:
        return None
    row = connection.execute("SELECT value FROM meta WHERE key = 'format_version'").fetchone()
    return None if row is None else row["value"]


def _insert(connection: sqlite3.Connection, record: RunRecord) -> None:
    pick = record.pick.model_dump_json() if record.pick is not None else None
    connection.execute(
        "INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            record.run_id,
            record.trace_id,
            record.mission_id,
            record.provider,
            record.model,
            record.prompt_id,
            record.prompt_fingerprint,
            record.tools_fingerprint,
            record.code_version,
            record.price_version,
            _utc_text(record.started_at),
            record.outcome.value,
            pick,
            record.error,
        ),
    )
    # `enumerate(..., start=1)` numbers the steps 1, 2, 3, as the trace and the report do.
    for step_number, step in enumerate(record.steps, start=1):
        connection.execute(
            "INSERT INTO steps VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                record.run_id,
                step_number,
                step.reply_id,
                _utc_text(step.started_at),
                step.duration_seconds,
                step.finish_reason,
                step.text,
                step.input_tokens,
                step.output_tokens,
                step.reasoning_tokens,
                step.cache_read_tokens,
                str(step.cost) if step.cost is not None else None,
            ),
        )
        for call_number, call in enumerate(step.tool_calls, start=1):
            connection.execute(
                "INSERT INTO tool_calls VALUES (?, ?, ?, ?, ?, ?)",
                (
                    record.run_id,
                    step_number,
                    call_number,
                    call.name,
                    json.dumps(dict(call.args)),
                    call.result,
                ),
            )


def _record(run: sqlite3.Row, steps: list[Any], calls: list[Any]) -> RunRecord:
    calls_by_step: dict[int, list[ToolCallRecord]] = {}
    for call in calls:
        calls_by_step.setdefault(call["step_number"], []).append(
            ToolCallRecord(
                name=call["name"],
                args=MappingProxyType(json.loads(call["args"])),
                result=call["result"],
            )
        )
    return RunRecord(
        run_id=run["run_id"],
        trace_id=run["trace_id"],
        mission_id=run["mission_id"],
        provider=run["provider"],
        model=run["model"],
        prompt_id=run["prompt_id"],
        prompt_fingerprint=run["prompt_fingerprint"],
        tools_fingerprint=run["tools_fingerprint"],
        code_version=run["code_version"],
        price_version=run["price_version"],
        started_at=datetime.fromisoformat(run["started_at"]),
        outcome=Outcome(run["outcome"]),
        pick=Pick.model_validate_json(run["pick"]) if run["pick"] is not None else None,
        error=run["error"],
        steps=tuple(
            _step(step, tuple(calls_by_step.get(step["step_number"], []))) for step in steps
        ),
        # What every run stored before stage 5 had: the agent, the demo merchant, no persona or
        # batch, and no feed fingerprint (it wasn't recorded).
        runner="agent",
        persona_id=None,
        persona_fingerprint=None,
        batch_id=None,
        repeat=None,
        merchant_id="demo",
        feed_fingerprint=None,
    )


def _step(row: sqlite3.Row, calls: tuple[ToolCallRecord, ...]) -> Step:
    return Step(
        reply_id=row["reply_id"],
        started_at=datetime.fromisoformat(row["started_at"]),
        duration_seconds=row["duration_seconds"],
        finish_reason=row["finish_reason"],
        text=row["text"],
        tool_calls=calls,
        input_tokens=row["input_tokens"],
        output_tokens=row["output_tokens"],
        reasoning_tokens=row["reasoning_tokens"],
        cache_read_tokens=row["cache_read_tokens"],
        cost=Decimal(row["cost"]) if row["cost"] is not None else None,
        attempts=1,
        rate_limit_wait_seconds=0.0,
        cached=False,
    )


def _utc_text(moment: datetime) -> str:
    """`moment` as ISO-8601 text in UTC, such as `2026-12-21T09:00:00.000000+00:00`.

    Always with microseconds, so every stored time has the same length and text order is time order.
    """
    return moment.astimezone(UTC).isoformat(timespec="microseconds")
