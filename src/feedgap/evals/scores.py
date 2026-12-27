"""How well, and how cheaply, a setup's runs served the customer.

A run passes when the customer got the right outcome: the right product, or nothing when nothing
fits. A run that ended in an error fails too: the customer wasn't helped, and leaving errors out
would reward a setup that fails loudly.

The cost that matters is the cost per completed mission: everything the setup spent, divided by
the runs that passed. A setup that is cheap per run but fails often isn't cheap for the merchant.
"""

import math
import statistics
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal

from feedgap.losses.classify import Verdict
from feedgap.losses.report import JudgedRun
from feedgap.pricing.cost import call_cost, total_cost
from feedgap.pricing.prices import ModelPrice
from feedgap.runs.summary import nearest_rank
from feedgap.shop.agent import RunRecord, Step

# The verdicts in which the customer got the right outcome.
_PASSING = frozenset({Verdict.RIGHT_PICK, Verdict.RIGHT_NO_PICK})

# 1.96 standard deviations either side of the mean hold 95% of a normal distribution.
_Z_95 = 1.96

# The group name for runs with no persona, as the run report names them.
NO_PERSONA = "none"


def passes(verdict: Verdict) -> bool:
    """True when the run's verdict means the customer got the right outcome."""
    return verdict in _PASSING


@dataclass(frozen=True)
class Interval:
    """A range of pass rates, from `low` to `high`, both between 0 and 1."""

    low: float
    high: float


def wilson(passed: int, runs: int, z: float = _Z_95) -> Interval:
    """The 95% Wilson score interval for `passed` of `runs`.

    With few runs, the measured pass rate is a rough guess at the true one. The interval is the
    range the true rate likely lies in. Wilson's version suits small counts and rates near 0 or 1,
    where the simpler "rate ± 1.96 standard errors" can run past 0 or 1.
    """
    if runs == 0:
        return Interval(0.0, 1.0)
    rate = passed / runs
    shrink = 1 + z**2 / runs
    centre = (rate + z**2 / (2 * runs)) / shrink
    half = z * math.sqrt(rate * (1 - rate) / runs + z**2 / (4 * runs**2)) / shrink
    return Interval(max(0.0, centre - half), min(1.0, centre + half))


@dataclass(frozen=True)
class RunScore:
    """What one run adds to its setup's scores. `cost` is None when it can't be known."""

    verdict: Verdict
    cost: Decimal | None
    calls: int
    latency_seconds: float
    persona_id: str | None


def run_score(judged: JudgedRun, price: ModelPrice | None) -> RunScore:
    """One judged run's score, with its cached calls priced at what they cost when first made.

    A cached call cost nothing this time, but the setup paid for it once: counting it as free would
    make a resumed or rerun setup look cheaper than it is. `price` is the run's model's price, or
    None when it is unpriced. The latency is the sum of the run's call durations, waits included.
    """
    record = judged.record
    return RunScore(
        verdict=judged.judgement.verdict,
        cost=run_cost(record, price),
        calls=len(record.steps),
        latency_seconds=sum(step.duration_seconds for step in record.steps),
        persona_id=record.persona_id,
    )


def run_cost(record: RunRecord, price: ModelPrice | None) -> Decimal | None:
    """What the run cost, its cached calls priced at what they cost when first made; None when
    any call's cost is unknown."""
    return total_cost(_original_cost(step, price) for step in record.steps)


def _original_cost(step: Step, price: ModelPrice | None) -> Decimal | None:
    if not step.cached:
        return step.cost
    # A cached step keeps the tokens of the call that first made the reply.
    return call_cost(
        price,
        input_tokens=step.input_tokens,
        output_tokens=step.output_tokens,
        cache_read_tokens=step.cache_read_tokens,
    )


@dataclass(frozen=True)
class Scores:
    """A group of runs' scores.

    `cost` is the total, and `cost_per_completed` that total divided by the passing runs: None when
    no run passed or a cost is unknown. Latencies are in seconds.
    """

    runs: int
    passed: int
    not_judged: int
    pass_rate: float
    interval: Interval
    cost: Decimal | None
    cost_per_completed: Decimal | None
    median_calls: float
    median_latency_seconds: float
    p95_latency_seconds: float


def score(runs: Sequence[RunScore]) -> Scores:
    """The scores of `runs`, which must not be empty."""
    if not runs:
        raise ValueError("A score needs at least one run.")
    passed = sum(1 for run in runs if passes(run.verdict))
    cost = total_cost(run.cost for run in runs)
    latencies = [run.latency_seconds for run in runs]
    return Scores(
        runs=len(runs),
        passed=passed,
        not_judged=sum(1 for run in runs if run.verdict is Verdict.NOT_JUDGED),
        pass_rate=passed / len(runs),
        interval=wilson(passed, len(runs)),
        cost=cost,
        cost_per_completed=cost / passed if cost is not None and passed else None,
        median_calls=statistics.median(run.calls for run in runs),
        median_latency_seconds=statistics.median(latencies),
        p95_latency_seconds=nearest_rank(latencies, 0.95),
    )


def score_by_persona(runs: Iterable[RunScore]) -> dict[str, Scores]:
    """The scores of each persona's runs, by persona ID (`none` for no persona), sorted by ID."""
    groups: dict[str, list[RunScore]] = {}
    for run in runs:
        groups.setdefault(run.persona_id or NO_PERSONA, []).append(run)
    return {persona: score(groups[persona]) for persona in sorted(groups)}
