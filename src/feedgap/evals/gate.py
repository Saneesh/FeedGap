"""CI's quality gate: the chosen setup, replayed from its recordings, must still clear the bar at
no more than its chosen cost.

What it catches: a change to FeedGap's own code that turns the same model replies into a different
result (the pick rule, the judge, the truth), and a change to the price file. A change to anything
the model reads (a prompt, a tool's schema or output, the feed) makes a recorded call's key miss,
and the gate says the recordings are out of date: the point where a new eval run is needed. What it
can't catch: the model itself answering differently today, which only a live eval can see.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from feedgap.catalog.product import Product
from feedgap.evals.bar import QualityBar
from feedgap.evals.chosen import ChosenSetup
from feedgap.evals.replay import cell_label
from feedgap.evals.scores import RunScore, passes, run_score, score
from feedgap.gateway.gateway import Unrecorded
from feedgap.losses.classify import Judgement, Verdict
from feedgap.losses.report import JudgedRun
from feedgap.packs.pack import CategoryPack
from feedgap.pricing.cost import decimal_text
from feedgap.pricing.prices import ModelPrice
from feedgap.shop.agent import RunRecord
from feedgap.swarm.plan import Cell
from feedgap.synth.generate import generate_clean_catalog
from feedgap.synth.write import DEFAULT_COUNT, DEFAULT_SEED

# What re-recording takes, said wherever the recordings no longer fit.
RECORD_AGAIN = (
    "Measure the change with an eval run, which needs approval, then run `feedgap evals record`."
)


def clean_products(packs: Mapping[str, CategoryPack]) -> tuple[Product, ...]:
    """The clean catalog, made in memory as `feedgap data generate --clean` writes it by default:
    the same seed gives the same products, so CI needs no feed file."""
    return generate_clean_catalog(DEFAULT_SEED, DEFAULT_COUNT, packs).products


@dataclass(frozen=True)
class GateRun:
    """One replayed run: its cell, its record and its verdict against the clean answer key."""

    cell: Cell
    record: RunRecord
    verdict: Verdict


@dataclass(frozen=True)
class GateOutcome:
    """What the gate prints, and each failure it found: none means it passes."""

    lines: tuple[str, ...]
    failures: tuple[str, ...]


def check(
    chosen: ChosenSetup, bar: QualityBar, runs: Sequence[GateRun], price: ModelPrice | None
) -> GateOutcome:
    """The replayed runs' scores against the bar and the chosen cost. Out-of-date recordings
    fail the gate on their own: the scores of a conversation that no longer happens mean
    nothing."""
    stale = [run for run in runs if _unrecorded(run.record)]
    if stale:
        calls = "; ".join(
            f"{cell_label(run.cell)}: call {len(run.record.steps) + 1} has no recording"
            for run in stale
        )
        return GateOutcome(
            lines=(),
            failures=(
                "The recordings are out of date: what the model reads has changed (a prompt, a "
                f"tool or the shopper's code). {calls}. {RECORD_AGAIN}",
            ),
        )
    scored = [_score(run, price) for run in runs]
    scores = score(scored)
    chosen_scores = chosen.scores
    limit = chosen_scores.cost_per_completed * (1 + Decimal(str(chosen.cost_tolerance)))
    lines = (
        f"Gate: {chosen.setup.id} on {chosen.setup.model}, {scores.runs} replayed runs",
        f"Pass rate:   {scores.pass_rate:.2f} (chosen {chosen_scores.pass_rate:.2f}; {bar.id} "
        f"needs at least {bar.min_pass_rate:g})",
        f"Cost per completed mission: {_dollars(scores.cost_per_completed)} (chosen "
        f"{_dollars(chosen_scores.cost_per_completed)}, at most {_dollars(limit)})",
    )
    failures: list[str] = []
    if scores.pass_rate < bar.min_pass_rate:
        failing = ", ".join(
            f"{cell_label(run.cell)}: {run.verdict}" for run in runs if not passes(run.verdict)
        )
        failures.append(
            f"Pass rate {scores.pass_rate:.2f} is below {bar.id}'s minimum of "
            f"{bar.min_pass_rate:g}. Failing runs: {failing}."
        )
    cost = scores.cost_per_completed
    if cost is None and scores.passed:
        failures.append(
            f"Cost per completed mission can't be known: {chosen.setup.model} has no price."
        )
    elif cost is not None and cost > limit:
        failures.append(
            f"Cost per completed mission {_dollars(cost)} is above the chosen "
            f"{_dollars(chosen_scores.cost_per_completed)} plus its "
            f"{chosen.cost_tolerance:.0%} tolerance ({_dollars(limit)})."
        )
    return GateOutcome(lines=lines, failures=tuple(failures))


def _unrecorded(record: RunRecord) -> bool:
    return bool(record.error and record.error.startswith(Unrecorded.__name__))


def _score(run: GateRun, price: ModelPrice | None) -> RunScore:
    return run_score(JudgedRun(run.record, Judgement(verdict=run.verdict)), price)


def _dollars(value: Decimal | None) -> str:
    """A cost to a thousandth of a cent at most, with no trailing zeros: $0.0014, $0.00154."""
    if value is None:
        return "none"
    text = decimal_text(value.quantize(Decimal("0.00001")))
    whole, _, cents = text.partition(".")
    return f"${whole}.{cents.ljust(2, '0')}"


def annotations(failures: Sequence[str], *, in_actions: bool) -> list[str]:
    """Each failure as a GitHub Actions `::error::` line, which shows on the pull request; none
    outside Actions."""
    if not in_actions:
        return []
    return [f"::error title=FeedGap evals gate::{failure}" for failure in failures]
