"""The run report: group selected runs by fields and summarise each group.

The store selects runs with SQL; this module groups them in Python and summarises each group with
`summarise`, so grouping by a new field is one more entry in `GroupField`.
"""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum

from feedgap.pricing.cost import decimal_text
from feedgap.runs.store import DEFAULT_EFFORT
from feedgap.runs.summary import Summary, cache_share_text, summarise
from feedgap.shop.agent import RunRecord


class GroupField(StrEnum):
    """A field the report can group runs by (`--by`)."""

    PROMPT = "prompt"
    PROVIDER = "provider"
    MODEL = "model"
    MISSION = "mission"
    OUTCOME = "outcome"
    DAY = "day"  # the UTC date the run started
    PERSONA = "persona"
    RUNNER = "runner"
    BATCH = "batch"
    MERCHANT = "merchant"
    EFFORT = "effort"
    MAX_STEPS = "max_steps"


# The group name for runs without a persona or a batch.
NONE = "none"
# The group name for runs stored before stage 6, which didn't record their step limit. Runs that
# sent no reasoning effort group as `DEFAULT_EFFORT`, the name the `--effort` filter uses for them.
UNKNOWN = "unknown"


_GROUP_KEYS: dict[GroupField, Callable[[RunRecord], str]] = {
    GroupField.PROMPT: lambda record: record.prompt_id,
    GroupField.PROVIDER: lambda record: record.provider,
    GroupField.MODEL: lambda record: record.model,
    GroupField.MISSION: lambda record: record.mission_id,
    GroupField.OUTCOME: lambda record: record.outcome.value,
    GroupField.DAY: lambda record: record.started_at.astimezone(UTC).date().isoformat(),
    GroupField.PERSONA: lambda record: record.persona_id or NONE,
    GroupField.RUNNER: lambda record: record.runner,
    GroupField.BATCH: lambda record: record.batch_id or NONE,
    GroupField.MERCHANT: lambda record: record.merchant_id,
    GroupField.EFFORT: lambda record: record.reasoning_effort or DEFAULT_EFFORT,
    GroupField.MAX_STEPS: lambda record: (
        str(record.max_steps) if record.max_steps is not None else UNKNOWN
    ),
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


def runs_report(records: Sequence[RunRecord], by: Sequence[GroupField]) -> list[str]:
    """The text `feedgap runs` prints: warnings, the totals, then one block per group."""
    total = summarise(records)
    if total is None:
        return ["No runs match."]
    lines = [f"Warning: {warning}" for warning in fingerprint_warnings(records)]
    lines += summary_lines("All runs", total)
    if by:
        for row in group_runs(records, by):
            label = ", ".join(f"{field}={value}" for field, value in zip(by, row.key, strict=True))
            lines += summary_lines(label, row.summary)
    return lines


def summary_lines(label: str, summary: Summary) -> list[str]:
    """One block of the report: a group's runs, outcomes, steps, tokens, cost and call times."""
    outcomes = ", ".join(f"{count} {outcome}" for outcome, count in summary.outcomes.items())
    without = summary.runs_without_cost
    cost = f"${decimal_text(summary.cost)}"
    if without:
        cost += f" ({_count(without, 'run')} without cost)"
    lines = [
        f"{label}: {_count(summary.runs, 'run')}",
        f"  outcomes: {outcomes}",
        f"  steps:    {summary.mean_steps:.1f} per run",
        f"  tokens:   {summary.input_tokens} in, {summary.output_tokens} out, "
        f"{summary.reasoning_tokens} reasoning, {summary.cache_read_tokens} cache read",
        f"  prompt cache: {cache_share_text(summary.input_tokens, summary.cache_read_tokens)}",
        f"  cached:   {_count(summary.cached_calls, 'call')}",
        f"  cost:     {cost}",
    ]
    if summary.median_call_seconds is not None:
        lines.append(
            f"  calls:    median {summary.median_call_seconds:.2f} s, "
            f"p95 {summary.p95_call_seconds:.2f} s, slowest {summary.slowest_call_seconds:.2f} s"
        )
    lines.append("")
    return lines


def _count(number: int, noun: str) -> str:
    """`1 run`, `2 runs`."""
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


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
