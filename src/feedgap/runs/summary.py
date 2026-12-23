"""The summary of a list of runs: how many, how they ended, what they used and cost, how slow.

A pure function over run records, so it is tested without a store; the report calls it once per
group of runs.
"""

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from feedgap.pricing.cost import total_cost
from feedgap.shop.agent import Outcome, RunRecord


@dataclass(frozen=True)
class Summary:
    """Totals over some runs.

    `cost` sums the runs whose cost is known; `runs_without_cost` counts the others, so a total
    is never mistaken for complete. `cached_calls` counts the model calls answered from the
    response cache, which cost nothing. Call durations are None when the runs made no model call.
    """

    runs: int
    outcomes: Mapping[Outcome, int]
    mean_steps: float
    input_tokens: int
    output_tokens: int
    reasoning_tokens: int
    cache_read_tokens: int
    cached_calls: int
    cost: Decimal
    runs_without_cost: int
    median_call_seconds: float | None
    p95_call_seconds: float | None
    slowest_call_seconds: float | None


def summarise(records: Sequence[RunRecord]) -> Summary | None:
    """The summary of `records`, or None when there are none."""
    if not records:
        return None
    steps = [step for record in records for step in record.steps]
    costs = [total_cost(step.cost for step in record.steps) for record in records]
    durations = [step.duration_seconds for step in steps]
    return Summary(
        runs=len(records),
        # Every outcome is listed, with 0 for those that didn't happen, so rows line up.
        outcomes={outcome: sum(r.outcome is outcome for r in records) for outcome in Outcome},
        mean_steps=len(steps) / len(records),
        input_tokens=_sum(step.input_tokens for step in steps),
        output_tokens=_sum(step.output_tokens for step in steps),
        reasoning_tokens=_sum(step.reasoning_tokens for step in steps),
        cache_read_tokens=_sum(step.cache_read_tokens for step in steps),
        cached_calls=sum(step.cached for step in steps),
        cost=sum((cost for cost in costs if cost is not None), Decimal(0)),
        runs_without_cost=sum(cost is None for cost in costs),
        median_call_seconds=nearest_rank(durations, 0.5) if durations else None,
        p95_call_seconds=nearest_rank(durations, 0.95) if durations else None,
        slowest_call_seconds=max(durations) if durations else None,
    )


def nearest_rank(values: Sequence[float], fraction: float) -> float:
    """The value at position ⌈fraction × n⌉ of the sorted values (counting from 1).

    The nearest-rank percentile: always one of the values, never a blend of two, so it can be
    checked by hand. `values` must not be empty.
    """
    ordered = sorted(values)
    # Decimal keeps the product exact: in float, 0.07 × 100 is 7.000000000000001, rounded up to 8.
    position = max(1, math.ceil(Decimal(str(fraction)) * len(ordered)))
    return ordered[position - 1]


def cache_share_text(input_tokens: int, cache_read_tokens: int) -> str:
    """How much of the input the provider read from its prompt cache: `25% of input tokens`.

    Cached input is billed at a lower rate, so this share shows how much the provider's prompt cache
    saved (design decision 15). One decimal place, dropped when it is 0, so a small share such as
    0.6% still shows. `none` when no input tokens are known: there is nothing to take a share of.
    """
    if input_tokens == 0:
        return "none"
    percent = f"{100 * cache_read_tokens / input_tokens:.1f}".removesuffix(".0")
    return f"{percent}% of input tokens"


def _sum(counts: Iterable[int | None]) -> int:
    """The sum of the reported counts; a count the provider didn't report adds nothing."""
    return sum(count for count in counts if count is not None)
