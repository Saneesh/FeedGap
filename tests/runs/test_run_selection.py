"""Tests for selecting stored runs by filters and grouping them by fields."""

from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from stored_runs import START, a_run, a_step

from feedgap.runs.report import GroupField, fingerprint_warnings, group_runs, parse_since
from feedgap.runs.store import RunFilter, RunStore
from feedgap.shop.agent import Outcome, RunRecord

NOW = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)


def run(
    run_id: str, day: str, *, reasoning: int = 0, slowest: float = 1.0, **fields: object
) -> RunRecord:
    started = datetime.fromisoformat(day).replace(hour=9, tzinfo=UTC)
    steps = (
        a_step(reasoning_tokens=reasoning, duration_seconds=slowest, started_at=started),
        a_step(reasoning_tokens=0, duration_seconds=0.5, started_at=started),
    )
    return a_run(*steps, run_id=run_id, started_at=started, **fields)


RUNS = (
    run("r1", "2026-12-20", prompt_id="shopper/v1", outcome=Outcome.PICKED),
    run("r2", "2026-12-21", prompt_id="shopper/v1", outcome=Outcome.ERROR),
    run("r3", "2026-12-21", prompt_id="shopper/v2", outcome=Outcome.ERROR),
    run("r4", "2026-12-21", prompt_id="shopper/v2", outcome=Outcome.ERROR, provider="openai"),
    # Long reasoning and a slow call, but more than 28 days ago.
    run("r5", "2026-11-01", prompt_id="shopper/v2", reasoning=12000, slowest=130.0),
    # The only run that matches all three: recent, 11,000 reasoning tokens, a 125-second call.
    run("r6", "2026-12-15", prompt_id="shopper/v2", reasoning=11000, slowest=125.0),
    # Long reasoning, but no call reaches 120 seconds.
    run("r7", "2026-12-16", prompt_id="shopper/v2", reasoning=11000, slowest=60.0),
    # A slow call, but too few reasoning tokens.
    run("r8", "2026-12-17", prompt_id="shopper/v2", reasoning=5000, slowest=200.0),
)


@pytest.fixture
def store(tmp_path: Path) -> RunStore:
    store = RunStore.open(tmp_path / "runs.sqlite")
    for record in RUNS:
        store.save(record)
    return store


def ids(records: tuple[RunRecord, ...]) -> list[str]:
    return [record.run_id for record in records]


def grouped(records: tuple[RunRecord, ...], *by: GroupField) -> dict[tuple[str, ...], int]:
    return {row.key: row.summary.runs for row in group_runs(records, by)}


def test_no_filter_selects_every_run_oldest_first(store: RunStore) -> None:
    assert ids(store.select(RunFilter())) == ["r5", "r6", "r7", "r8", "r1", "r2", "r3", "r4"]


def test_by_prompt_gives_one_row_per_prompt_id(store: RunStore) -> None:
    rows = grouped(store.select(RunFilter()), GroupField.PROMPT)

    assert rows == {("shopper/v1",): 2, ("shopper/v2",): 6}


def test_two_by_fields_give_two_level_rows(store: RunStore) -> None:
    rows = grouped(store.select(RunFilter()), GroupField.PROMPT, GroupField.OUTCOME)

    assert rows == {
        ("shopper/v1", "error"): 1,
        ("shopper/v1", "picked"): 1,
        ("shopper/v2", "error"): 2,
        ("shopper/v2", "no_pick"): 4,
    }


def test_by_day_groups_by_utc_date() -> None:
    late_in_new_york = START.replace(hour=23, minute=30).astimezone(timezone(timedelta(hours=-5)))
    records = (
        a_run(run_id="a", started_at=START),
        a_run(run_id="b", started_at=START.replace(hour=23, minute=30)),
        # 18:30 in New York on 21 December is 23:30 UTC, still 21 December.
        a_run(run_id="c", started_at=late_in_new_york),
        # 23:30 in New York on 21 December is 04:30 UTC on 22 December.
        a_run(run_id="d", started_at=late_in_new_york + timedelta(hours=5)),
    )

    assert grouped(records, GroupField.DAY) == {("2026-12-21",): 3, ("2026-12-22",): 1}


def test_error_runs_for_one_provider_by_prompt(store: RunStore) -> None:
    selected = store.select(RunFilter(outcome=Outcome.ERROR, provider="groq"))

    assert ids(selected) == ["r2", "r3"]
    assert grouped(selected, GroupField.PROMPT) == {("shopper/v1",): 1, ("shopper/v2",): 1}


def test_long_reasoning_and_a_slow_call_in_the_last_28_days(store: RunStore) -> None:
    selected = store.select(
        RunFilter(
            since=parse_since("28d", now=NOW),
            min_reasoning_tokens=10000,
            min_call_seconds=120.0,
        )
    )

    assert ids(selected) == ["r6"]


def test_model_mission_and_prompt_filters(store: RunStore) -> None:
    assert ids(store.select(RunFilter(prompt="shopper/v1"))) == ["r1", "r2"]
    assert ids(store.select(RunFilter(model="openai/gpt-oss-20b", mission="nope"))) == []


def test_since_takes_days_or_a_utc_date() -> None:
    assert parse_since("28d", now=NOW) == NOW - timedelta(days=28)
    assert parse_since("2026-12-01", now=NOW) == datetime(2026, 12, 1, tzinfo=UTC)


def test_since_rejects_other_text() -> None:
    with pytest.raises(ValueError, match=r"28d.*2026-12-01"):
        parse_since("last week", now=NOW)


def test_a_prompt_id_with_two_fingerprints_is_warned_about() -> None:
    records = (
        a_run(run_id="a", prompt_fingerprint="a" * 64),
        a_run(run_id="b", prompt_fingerprint="b" * 64),
        a_run(run_id="c", prompt_id="shopper/v2"),
    )

    warnings = fingerprint_warnings(records)

    assert len(warnings) == 1
    assert "shopper/v1" in warnings[0]
    assert "2 different texts" in warnings[0]


def test_one_fingerprint_per_prompt_gives_no_warning(store: RunStore) -> None:
    assert fingerprint_warnings(store.select(RunFilter())) == ()
