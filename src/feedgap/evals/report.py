"""The evals report: each setup's scores against the quality bar, and the setup to choose.

The report recommends the cheapest setup, by cost per completed mission, that clears the bar. That
is the project's goal in one rule: the right level of quality, at the lowest cost, and no more. It
only recommends: `feedgap evals choose` is the step that records a choice, so the choice is a
reviewed commit.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from feedgap.evals.bar import QualityBar, bar_text, clears
from feedgap.evals.scores import RunScore, Scores, score, score_by_persona
from feedgap.evals.setups import Setup
from feedgap.evals.sweep import allowed_failures
from feedgap.pricing.cost import decimal_text


class SetupStatus(StrEnum):
    """Where a setup stands against the bar. Only a `cleared` setup can be recommended or chosen."""

    CLEARED = "cleared"
    BELOW = "below the bar"
    # More of its runs failed than the bar allows, so its other cells were skipped.
    ELIMINATED = "eliminated"
    # The batch stopped before all its cells ran: a pass rate over part of the eval set can't be
    # compared with the others'.
    UNFINISHED = "unfinished"
    NO_RUNS = "no runs"
    # There is no bar to check it against.
    NOT_CHECKED = "not checked"


@dataclass(frozen=True)
class SetupResult:
    """One setup's results in a batch: its planned cells, scores (None with no runs yet), scores
    per persona and its status against the bar."""

    setup: Setup
    cells: int
    scores: Scores | None
    by_persona: Mapping[str, Scores]
    status: SetupStatus

    @property
    def runs(self) -> int:
        return self.scores.runs if self.scores else 0


def setup_results(
    planned: Mapping[Setup, int],
    runs: Iterable[tuple[Setup, RunScore]],
    bar: QualityBar | None,
    *,
    eliminates: bool,
) -> tuple[SetupResult, ...]:
    """Each planned setup's results, in `planned`'s order. `planned` maps each setup to its cells,
    and `runs` pairs each judged run's score with its setup; a run of an unplanned setup is left
    out. `eliminates` is True for a sweep, whose setups are stopped once they can't clear the bar.
    """
    grouped: dict[Setup, list[RunScore]] = {setup: [] for setup in planned}
    for setup, run in runs:
        if setup in grouped:
            grouped[setup].append(run)
    return tuple(
        _result(setup, cells, grouped[setup], bar, eliminates=eliminates)
        for setup, cells in planned.items()
    )


def _result(
    setup: Setup, cells: int, runs: Sequence[RunScore], bar: QualityBar | None, *, eliminates: bool
) -> SetupResult:
    scores = score(runs) if runs else None
    by_persona = score_by_persona(runs) if runs else {}
    return SetupResult(setup, cells, scores, by_persona, _status(cells, scores, bar, eliminates))


def _status(
    cells: int, scores: Scores | None, bar: QualityBar | None, eliminates: bool
) -> SetupStatus:
    if scores is None:
        return SetupStatus.NO_RUNS
    failed = scores.runs - scores.passed
    if eliminates and bar is not None and failed > allowed_failures(bar.min_pass_rate, cells):
        return SetupStatus.ELIMINATED
    if scores.runs < cells:
        return SetupStatus.UNFINISHED
    if bar is None:
        return SetupStatus.NOT_CHECKED
    return SetupStatus.CLEARED if clears(bar, scores.pass_rate) else SetupStatus.BELOW


def recommend(results: Sequence[SetupResult]) -> SetupResult | None:
    """The cleared setup with the lowest cost per completed mission, or None when no setup
    cleared the bar (or none has a known cost). A tie keeps the first in `results`."""
    priced = [
        (result.scores.cost_per_completed, result)
        for result in results
        if result.status is SetupStatus.CLEARED
        and result.scores is not None
        and result.scores.cost_per_completed is not None
    ]
    # `min` returns the first of equal values, which keeps the grid's order on a tie.
    cheapest = min(priced, key=lambda pair: pair[0], default=None)
    return cheapest[1] if cheapest else None


def baseline_of(results: Sequence[SetupResult]) -> SetupResult | None:
    """The baseline setup's results (today's defaults), or None when the batch doesn't hold it."""
    return next((result for result in results if result.setup.is_baseline), None)


# Column widths of the setup table.
_COLUMNS = "{:<17} {:>6}  {:<22} {:>13}  {:>5}  {:>15}  {}"


def report_lines(
    batch_id: str, model: str, results: Sequence[SetupResult], bar: QualityBar | None
) -> list[str]:
    """The report: the setup table, the others against the baseline, each persona's scores and
    the recommendation."""
    lines = [
        f"Batch {batch_id}: {_count(len(results), 'setup')} on {model}",
        f"Bar: {bar_text(bar)}",
        "",
        _COLUMNS.format(
            "Setup",
            "Runs",
            "Pass rate (95% range)",
            "Per completed",
            "Calls",
            "Latency p50/p95",
            "Status",
        ),
        *(_setup_line(result) for result in results),
    ]
    lines += _baseline_lines(results)
    lines += ["", "Per persona:"]
    lines += [_persona_line(result) for result in results if result.by_persona]
    lines += ["", _recommendation(results, bar)]
    return lines


def _setup_line(result: SetupResult) -> str:
    scores = result.scores
    status = str(result.status)
    if result.setup.is_baseline:
        status += ", baseline"
    if scores is not None and scores.not_judged:
        status += f"; {scores.not_judged} not judged"
    if scores is None:
        rate = cost = calls = latency = "-"
    else:
        rate = f"{scores.pass_rate:.2f} ({scores.interval.low:.2f} to {scores.interval.high:.2f})"
        cost = _per_completed(scores.cost_per_completed)
        calls = f"{scores.median_calls:g}"
        latency = f"{scores.median_latency_seconds:.1f}s/{scores.p95_latency_seconds:.1f}s"
    runs = f"{result.runs}/{result.cells}"
    return _COLUMNS.format(result.setup.id, runs, rate, cost, calls, latency, status).rstrip()


def _per_completed(cost: Decimal | None) -> str:
    """A cost per completed mission to a thousandth of a cent, such as $0.00133; `none` when no
    run passed or a cost is unknown."""
    if cost is None:
        return "none"
    rounded = cost.quantize(Decimal("0.00001"), rounding=ROUND_HALF_UP)
    whole, _, cents = decimal_text(rounded).partition(".")
    return f"${whole}.{cents.ljust(2, '0')}"


def _baseline_lines(results: Sequence[SetupResult]) -> list[str]:
    """Each other setup's pass rate and cost per completed mission against the baseline's."""
    baseline = baseline_of(results)
    if baseline is None or baseline.scores is None:
        return []
    lines = ["", f"Against the baseline ({baseline.setup.id}):"]
    for result in results:
        if result is baseline or result.scores is None:
            continue
        rate = result.scores.pass_rate - baseline.scores.pass_rate
        cost = _change(result.scores.cost_per_completed, baseline.scores.cost_per_completed)
        lines.append(
            f"  {result.setup.id}: pass rate {rate:+.2f}, cost per completed mission {cost}"
        )
    return lines


def _change(cost: Decimal | None, baseline: Decimal | None) -> str:
    """The change from `baseline` in whole percent, such as -74%; `none` when the setup has no cost
    per completed mission, and `unknown` when the baseline has none."""
    if cost is None:
        return "none"
    if baseline is None or baseline == 0:
        return "unknown"
    percent = ((cost - baseline) / baseline * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return f"{percent:+}%"


def _persona_line(result: SetupResult) -> str:
    groups = ", ".join(
        f"{persona} {scores.pass_rate:.2f} ({scores.passed}/{scores.runs})"
        for persona, scores in result.by_persona.items()
    )
    return f"  {result.setup.id}: {groups}"


def _recommendation(results: Sequence[SetupResult], bar: QualityBar | None) -> str:
    if bar is None:
        return "No bar is set, so nothing is recommended."
    chosen = recommend(results)
    if chosen is not None and chosen.scores is not None:
        return (
            f"Recommended: {chosen.setup.id}, the cheapest setup that clears {bar.id}, "
            f"at {_per_completed(chosen.scores.cost_per_completed)} per completed mission."
        )
    best = _best_pass_rate(results)
    if best is None or best.scores is None:
        return f"No setup has runs yet, so none clears {bar.id}. Nothing is recommended."
    return (
        f"No setup clears {bar.id}. The best pass rate is {best.scores.pass_rate:.2f}, "
        f"by {best.setup.id}. Nothing is recommended."
    )


def _best_pass_rate(results: Sequence[SetupResult]) -> SetupResult | None:
    with_runs = [result for result in results if result.scores is not None]
    return max(with_runs, key=lambda result: _pass_rate(result), default=None)


def _pass_rate(result: SetupResult) -> float:
    return result.scores.pass_rate if result.scores else 0.0


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"
