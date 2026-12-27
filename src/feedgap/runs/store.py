"""The run store: every shopper run's record, kept in one SQLite file.

`sqlite3` is Python's built-in driver for SQLite, a database that lives in a single file and needs
no server. A run is saved as one row in `runs`, one row per step in `steps` and one row per tool
call in `tool_calls`; a swarm batch is one row in `batches`. Times are ISO-8601 UTC text and costs
decimal text, so loading gives back exactly what was saved.

Format version 2 (stage 5) added the run context, the gateway's step fields and the batches. A
version 1 file from stage 3 is upgraded in place when opened, after a backup copy.
"""

import json
import shutil
import sqlite3
from collections.abc import Generator, Mapping
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType
from typing import Any

from feedgap.shop.agent import Outcome, RunRecord, Step, ToolCallRecord
from feedgap.shop.pick import Pick

DEFAULT_STORE_PATH = Path("data/runs/runs.sqlite")

# The layout of the tables below. A later FeedGap that changes them writes a higher number, so an
# older FeedGap refuses that file instead of misreading it.
FORMAT_VERSION = 3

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
    error TEXT,
    persona_id TEXT,
    persona_fingerprint TEXT,
    runner TEXT NOT NULL DEFAULT 'agent',
    batch_id TEXT,
    repeat INTEGER,
    merchant_id TEXT NOT NULL DEFAULT 'demo',
    feed_fingerprint TEXT,
    reasoning_effort TEXT,
    max_steps INTEGER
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
    attempts INTEGER NOT NULL DEFAULT 1,
    rate_limit_wait_seconds REAL NOT NULL DEFAULT 0,
    cached INTEGER NOT NULL DEFAULT 0,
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
CREATE TABLE IF NOT EXISTS batches (
    batch_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    plan TEXT NOT NULL,
    run_budget TEXT,
    batch_budget TEXT,
    status TEXT NOT NULL,
    cost TEXT NOT NULL
);
"""

# What turns a version 1 file into version 2. The defaults are what every stage 3 run had: the
# agent, the demo merchant, and one uncached attempt per step with no wait. SQLite's ALTER TABLE
# can only add a column at the end, which is why the new columns come last in `_SCHEMA` too.
_UPGRADE_FROM_V1 = (
    "ALTER TABLE runs ADD COLUMN persona_id TEXT",
    "ALTER TABLE runs ADD COLUMN persona_fingerprint TEXT",
    "ALTER TABLE runs ADD COLUMN runner TEXT NOT NULL DEFAULT 'agent'",
    "ALTER TABLE runs ADD COLUMN batch_id TEXT",
    "ALTER TABLE runs ADD COLUMN repeat INTEGER",
    "ALTER TABLE runs ADD COLUMN merchant_id TEXT NOT NULL DEFAULT 'demo'",
    "ALTER TABLE runs ADD COLUMN feed_fingerprint TEXT",
    "ALTER TABLE steps ADD COLUMN attempts INTEGER NOT NULL DEFAULT 1",
    "ALTER TABLE steps ADD COLUMN rate_limit_wait_seconds REAL NOT NULL DEFAULT 0",
    "ALTER TABLE steps ADD COLUMN cached INTEGER NOT NULL DEFAULT 0",
    """CREATE TABLE batches (
        batch_id TEXT PRIMARY KEY,
        started_at TEXT NOT NULL,
        plan TEXT NOT NULL,
        run_budget TEXT,
        batch_budget TEXT,
        status TEXT NOT NULL,
        cost TEXT NOT NULL
    )""",
)

# What turns a version 2 file into version 3: each run's reasoning effort and max steps (stage 6).
# A stage 5 run recorded neither, so both stay empty (NULL).
_UPGRADE_FROM_V2 = (
    "ALTER TABLE runs ADD COLUMN reasoning_effort TEXT",
    "ALTER TABLE runs ADD COLUMN max_steps INTEGER",
)

# The statements that bring each older version up to this one. A version 1 file takes both steps
# in one transaction, so it is never left half way, at version 2.
_UPGRADES = {
    "1": _UPGRADE_FROM_V1 + _UPGRADE_FROM_V2,
    "2": _UPGRADE_FROM_V2,
}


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


class UnknownBatchError(RunStoreError):
    """Raised when no batch with the given ID is stored."""

    def __init__(self, batch_id: str) -> None:
        super().__init__(f"No stored batch has the ID {batch_id!r}.")


class UnknownRunError(RunStoreError):
    """Raised when no run with the given ID is stored."""

    def __init__(self, run_id: str) -> None:
        super().__init__(f"No stored run has the ID {run_id!r}.")


class DuplicateRunError(RunStoreError):
    """Raised when a run with the same ID is already stored. The stored run is kept."""

    def __init__(self, run_id: str) -> None:
        super().__init__(f"A run with the ID {run_id!r} is already stored; it was not replaced.")


class BatchStatus(StrEnum):
    """Where a swarm batch stands."""

    RUNNING = "running"  # cells are still being run
    DONE = "done"  # every cell has a saved run
    BUDGET = "budget"  # the batch cap stopped it
    RATE_LIMITED = "rate_limited"  # the provider's daily limit stopped it; resume later
    STOPPED = "stopped"  # someone pressed Ctrl-C


@dataclass(frozen=True)
class BatchRecord:
    """One swarm batch: its plan, its caps, where it stands and what it has cost so far.

    `plan` is kept as JSON: the store doesn't need to know its shape, only the swarm does. A cap of
    None means none was set (an unpriced model run with `--allow-unpriced`).
    """

    batch_id: str
    started_at: datetime
    plan: Mapping[str, Any]
    run_budget: Decimal | None
    batch_budget: Decimal | None
    status: BatchStatus
    cost: Decimal


@dataclass(frozen=True)
class RunFilter:
    """Which runs to select. Each field left as None selects every run; set fields combine with
    "and".

    `min_reasoning_tokens` keeps runs whose steps used at least that many reasoning tokens in
    total; `min_call_seconds` keeps runs with at least one model call that long. `effort` is a
    reasoning effort, or `default` for runs that sent none.
    """

    since: datetime | None = None
    outcome: Outcome | None = None
    provider: str | None = None
    model: str | None = None
    prompt: str | None = None
    mission: str | None = None
    persona: str | None = None
    runner: str | None = None
    batch: str | None = None
    merchant: str | None = None
    min_reasoning_tokens: int | None = None
    min_call_seconds: float | None = None
    effort: str | None = None
    max_steps: int | None = None


# How `RunFilter.effort` names the runs that sent no reasoning effort (stored as NULL).
DEFAULT_EFFORT = "default"


@dataclass(frozen=True)
class RunStore:
    """One SQLite file of runs. Each method opens its own connection and closes it again."""

    path: Path

    @classmethod
    def open(cls, path: Path = DEFAULT_STORE_PATH) -> "RunStore":
        """The store at `path`, creating its folder, file and tables when missing.

        A version 1 or 2 file is copied to `<name>.v1.bak` or `<name>.v2.bak` and upgraded to this
        version. Any other version fails without changing the file.
        """
        path.parent.mkdir(parents=True, exist_ok=True)
        store = cls(path)
        with store.connect() as connection:
            found = _stored_version(connection)
            if found in _UPGRADES:
                _upgrade(connection, path, found)
            elif found is not None and found != str(FORMAT_VERSION):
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

    def batch_runs(self, batch_id: str) -> tuple[RunRecord, ...]:
        """The saved runs of batch `batch_id`, oldest first."""
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT run_id FROM runs WHERE batch_id = ? ORDER BY started_at, run_id",
                (batch_id,),
            ).fetchall()
        return tuple(self.load(row["run_id"]) for row in rows)

    def save_batch(self, batch: BatchRecord) -> None:
        """Save a new batch. Fails, changing nothing, when its ID is stored."""
        with self.connect() as connection, connection:
            connection.execute(
                "INSERT INTO batches VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    batch.batch_id,
                    _utc_text(batch.started_at),
                    json.dumps(dict(batch.plan), sort_keys=True),
                    _decimal_text(batch.run_budget),
                    _decimal_text(batch.batch_budget),
                    batch.status.value,
                    str(batch.cost),
                ),
            )

    def update_batch(self, batch_id: str, status: BatchStatus, cost: Decimal) -> None:
        """Set a stored batch's status and cost."""
        with self.connect() as connection, connection:
            updated = connection.execute(
                "UPDATE batches SET status = ?, cost = ? WHERE batch_id = ?",
                (status.value, str(cost), batch_id),
            )
            if updated.rowcount == 0:
                raise UnknownBatchError(batch_id)

    def load_batch(self, batch_id: str) -> BatchRecord:
        """The stored batch with ID `batch_id`."""
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM batches WHERE batch_id = ?", (batch_id,)
            ).fetchone()
        if row is None:
            raise UnknownBatchError(batch_id)
        return BatchRecord(
            batch_id=row["batch_id"],
            started_at=datetime.fromisoformat(row["started_at"]),
            plan=MappingProxyType(json.loads(row["plan"])),
            run_budget=_decimal_or_none(row["run_budget"]),
            batch_budget=_decimal_or_none(row["batch_budget"]),
            status=BatchStatus(row["status"]),
            cost=Decimal(row["cost"]),
        )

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
        "persona_id": run_filter.persona,
        "runner": run_filter.runner,
        "batch_id": run_filter.batch,
        "merchant_id": run_filter.merchant,
        "max_steps": run_filter.max_steps,
    }
    for column, value in columns.items():
        if value is not None:
            conditions.append(f"{column} = ?")
            values.append(value)
    if run_filter.effort == DEFAULT_EFFORT:
        # SQL's `= NULL` is never true, so a missing value needs `IS NULL`.
        conditions.append("reasoning_effort IS NULL")
    elif run_filter.effort is not None:
        conditions.append("reasoning_effort = ?")
        values.append(run_filter.effort)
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


def _upgrade(connection: sqlite3.Connection, path: Path, found: str) -> None:
    """Back the file up, named for its version, then upgrade it to this version in one
    transaction."""
    backup = path.with_name(f"{path.name}.v{found}.bak")
    # `copy2` keeps the file's dates too. An existing backup is the original file from an earlier
    # attempt, so it is kept rather than overwritten.
    if not backup.exists():
        shutil.copy2(path, backup)
    # Python's sqlite3 doesn't start a transaction before ALTER TABLE on its own, so it is
    # started by hand: either every statement takes effect or none does.
    connection.execute("BEGIN")
    try:
        for statement in _UPGRADES[found]:
            connection.execute(statement)
        connection.execute(
            "UPDATE meta SET value = ? WHERE key = 'format_version'", (str(FORMAT_VERSION),)
        )
    except sqlite3.Error:
        connection.rollback()
        raise
    connection.commit()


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
        "INSERT INTO runs VALUES "
        "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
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
            record.persona_id,
            record.persona_fingerprint,
            record.runner,
            record.batch_id,
            record.repeat,
            record.merchant_id,
            record.feed_fingerprint,
            record.reasoning_effort,
            record.max_steps,
        ),
    )
    # `enumerate(..., start=1)` numbers the steps 1, 2, 3, as the trace and the report do.
    for step_number, step in enumerate(record.steps, start=1):
        connection.execute(
            "INSERT INTO steps VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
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
                step.attempts,
                step.rate_limit_wait_seconds,
                int(step.cached),  # SQLite has no boolean type: 1 or 0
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
        runner=run["runner"],
        persona_id=run["persona_id"],
        persona_fingerprint=run["persona_fingerprint"],
        batch_id=run["batch_id"],
        repeat=run["repeat"],
        merchant_id=run["merchant_id"],
        feed_fingerprint=run["feed_fingerprint"],
        reasoning_effort=run["reasoning_effort"],
        max_steps=run["max_steps"],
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
        attempts=row["attempts"],
        rate_limit_wait_seconds=row["rate_limit_wait_seconds"],
        cached=bool(row["cached"]),
    )


def _decimal_text(value: Decimal | None) -> str | None:
    return str(value) if value is not None else None


def _decimal_or_none(text: str | None) -> Decimal | None:
    return Decimal(text) if text is not None else None


def _utc_text(moment: datetime) -> str:
    """`moment` as ISO-8601 text in UTC, such as `2026-12-21T09:00:00.000000+00:00`.

    Always with microseconds, so every stored time has the same length and text order is time order.
    """
    return moment.astimezone(UTC).isoformat(timespec="microseconds")
