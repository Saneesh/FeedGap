"""The run report: group selected runs by fields and summarise each group.

The store selects runs with SQL; this module groups them in Python and summarises each group with
`summarise`, so grouping by a new field is one more entry in `GroupField`.
"""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum

from feedgap.runs.summary import Summary, summarise
from feedgap.shop.agent import RunRecord


class GroupField(StrEnum):
    """A field the report can group runs by (`--by`)."""

    PROMPT = "prompt"
    PROVIDER = "provider"
    MODEL = "model"
    MISSION = "mission"
    OUTCOME = "outcome"
    DAY = "day"  # the UTC date the run started


_GROUP_KEYS: dict[GroupField, Callable[[RunRecord], str]] = {
    GroupField.PROMPT: lambda record: record.prompt_id,
    GroupField.PROVIDER: lambda record: record.provider,
    GroupField.MODEL: lambda record: record.model,
    GroupField.MISSION: lambda record: record.mission_id,
    GroupField.OUTCOME: lambda record: record.outcome.value,
    GroupField.DAY: lambda record: record.started_at.astimezone(UTC).date().isoformat(),
}


@dataclass(frozen=True)
class GroupRow:
    """One group's summary. `key` holds one value per `--by` field, in the order given."""

    key: tuple[str, ...]
    summary: Summary


def group_runs(records: Sequence[RunRecord], by: Sequence[GroupField]) -> tuple[GroupRow, ...]:
    """One row per distinct combination of the `by` fields' values, sorted by those values."""
    groups: dict[tuple[str, ...], list[RunRecord]] = {}
    for record in records:
        key = tuple(_GROUP_KEYS[field](record) for field in by)
        groups.setdefault(key, []).append(record)
    rows: list[GroupRow] = []
    for key in sorted(groups):
        summary = summarise(groups[key])
        # A group always has at least one run, so its summary is never empty.
        assert summary is not None
        rows.append(GroupRow(key, summary))
    return tuple(rows)


def fingerprint_warnings(records: Sequence[RunRecord]) -> tuple[str, ...]:
    """A warning for each prompt ID recorded with more than one prompt text.

    A prompt edited without a new version ID makes runs look comparable when they aren't.
    """
    texts: dict[str, set[str]] = {}
    for record in records:
        texts.setdefault(record.prompt_id, set()).add(record.prompt_fingerprint)
    return tuple(
        f"Prompt {prompt_id} has {len(fingerprints)} different texts in these runs: it was "
        "edited without a new version ID, so its runs may not be comparable."
        for prompt_id, fingerprints in sorted(texts.items())
        if len(fingerprints) > 1
    )


def parse_since(text: str, *, now: datetime) -> datetime:
    """The start time `--since` names: a number of days before `now` (`28d`) or a UTC date."""
    days = re.fullmatch(r"(\d+)d", text)
    if days is not None:
        return now - timedelta(days=int(days.group(1)))
    try:
        day = date.fromisoformat(text)
    except ValueError:
        raise ValueError(
            f"--since {text!r} is not understood: give a number of days, such as 28d, or a UTC "
            "date, such as 2026-12-01."
        ) from None
    return datetime(day.year, day.month, day.day, tzinfo=UTC)
