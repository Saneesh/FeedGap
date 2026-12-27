"""The sweep's order and elimination: setups run cheapest-estimated first, so the setups most likely
to be chosen are measured first while the free tier's daily requests last, and a setup whose
failures already put the quality bar out of reach stops spending them.

A setup's estimate is the store's mean cost per run for its runner and step limit. A setup the store
has no runs for is estimated at its step limit times the price of a typical call. The effort is not
part of the key: it changes a run's tokens, not its runner or steps, and keying by it would leave
most setups unmeasured.
"""

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from feedgap.evals.scores import passes
from feedgap.evals.setups import Setup
from feedgap.losses.classify import judge
from feedgap.pricing.cost import call_cost
from feedgap.pricing.prices import ModelPrice
from feedgap.retrieval.truth import Truth
from feedgap.shop.agent import DEFAULT_MAX_STEPS, RunRecord
from feedgap.shop.missions import Mission
from feedgap.shop.workflow import WORKFLOW_MAX_CALLS
from feedgap.swarm.plan import CallsKey, Cell

# A typical call, for a setup the store has no runs for: about the mean of stage 5's agent calls
# (1462 input and 135 output tokens).
TYPICAL_INPUT_TOKENS = 1500
TYPICAL_OUTPUT_TOKENS = 150


def measured_costs(
    samples: Iterable[tuple[str, int | None, Decimal | None]],
) -> dict[CallsKey, Decimal]:
    """The mean cost per run for each runner and step limit, from `(runner, max steps, cost)` of
    stored runs. A run whose cost is unknown is left out; a run saved before stage 6 recorded no
    step limit, and ran with the default."""
    costs: dict[CallsKey, list[Decimal]] = {}
    for runner, max_steps, cost in samples:
        if cost is None:
            continue
        steps = WORKFLOW_MAX_CALLS if runner == "workflow" else (max_steps or DEFAULT_MAX_STEPS)
        costs.setdefault((runner, steps), []).append(cost)
    return {key: sum(values, Decimal(0)) / len(values) for key, values in costs.items()}


def estimated_cost(
    setup: Setup, measured: Mapping[CallsKey, Decimal], price: ModelPrice | None
) -> Decimal | None:
    """The setup's measured mean cost per run, or its step limit times a typical call's price.
    None when it has no stored runs and the model is unpriced."""
    key = (setup.runner, setup.max_steps)
    if key in measured:
        return measured[key]
    typical = call_cost(
        price,
        input_tokens=TYPICAL_INPUT_TOKENS,
        output_tokens=TYPICAL_OUTPUT_TOKENS,
        cache_read_tokens=None,
    )
    return None if typical is None else typical * setup.max_steps


def cheapest_first(
    setups: Sequence[Setup], measured: Mapping[CallsKey, Decimal], price: ModelPrice | None
) -> tuple[Setup, ...]:
    """The setups, cheapest-estimated first. A setup with no estimate comes last."""

    def key(setup: Setup) -> tuple[bool, Decimal]:
        cost = estimated_cost(setup, measured, price)
        # False sorts before True, so a known cost comes before an unknown one.
        return (cost is None, cost or Decimal(0))

    # `sorted` is stable: setups with equal keys keep the grid's order.
    return tuple(sorted(setups, key=key))


def order_cells(cells: Sequence[Cell], setups: Sequence[Setup]) -> tuple[Cell, ...]:
    """The cells, setup by setup in `setups`' order, each setup's cells in their own order."""
    rank = {(s.runner, s.effort, s.max_steps): number for number, s in enumerate(setups)}
    return tuple(sorted(cells, key=lambda cell: rank[(cell.runner, cell.effort, cell.max_steps)]))


# Judges one finished run: True when it passes (a right pick or a right no-pick).
RunPasses = Callable[[RunRecord], bool]


def run_passes(missions: Mapping[str, Mission], truth: Truth) -> RunPasses:
    """Stage 5's judge against `truth`, the clean answer key. A run of a mission it doesn't know
    can't be judged, and fails, as a `not_judged` run does in the scores."""

    def passed(record: RunRecord) -> bool:
        mission = missions.get(record.mission_id)
        return mission is not None and passes(judge(record, mission, truth).verdict)

    return passed


def allowed_failures(min_pass_rate: float, cells: int) -> int:
    """How many of a setup's `cells` may fail while it can still reach `min_pass_rate`."""
    # Through `Decimal`, so 1 - 0.9 is exactly 0.1: as floats, (1 - 0.9) × 10 is 0.9999999999999998,
    # which rounds down to 0 instead of 1.
    share = (1 - Decimal(str(min_pass_rate))) * cells
    return math.floor(share)


def setup_of(cell: Cell) -> Setup:
    return Setup.of(cell.runner, cell.effort, cell.max_steps)


@dataclass(frozen=True)
class Elimination:
    """The sweep's gate: which setups have failed more runs than the bar allows. Build it with
    `Elimination.of`; `after` returns a new one with a finished run counted.

    `cells` and `allowed` hold each setup's cells and the failures it may have; `runs` and
    `failures` what its finished runs came to.
    """

    min_pass_rate: float
    passed: RunPasses
    cells: Mapping[Setup, int]
    allowed: Mapping[Setup, int]
    runs: Mapping[Setup, int]
    failures: Mapping[Setup, int]

    @classmethod
    def of(
        cls,
        plan_cells: Sequence[Cell],
        min_pass_rate: float,
        passed: RunPasses,
        saved: Iterable[tuple[Cell, RunRecord]] = (),
    ) -> "Elimination":
        """The gate for `plan_cells` at the bar, with the `saved` runs already counted. A resumed
        sweep passes its saved runs, so a setup eliminated before stays eliminated."""
        cells: dict[Setup, int] = {}
        for cell in plan_cells:
            cells[setup_of(cell)] = cells.get(setup_of(cell), 0) + 1
        allowed = {setup: allowed_failures(min_pass_rate, count) for setup, count in cells.items()}
        gate = cls(min_pass_rate, passed, cells, allowed, runs={}, failures={})
        for cell, record in saved:
            gate = gate.after(cell, record)
        return gate

    def skips(self, cell: Cell) -> bool:
        """True when the cell's setup is eliminated."""
        return setup_of(cell) in self.eliminated()

    def after(self, cell: Cell, record: RunRecord) -> "Elimination":
        """The gate with `record`, the cell's finished run, judged and counted."""
        setup = setup_of(cell)
        failed = 0 if self.passed(record) else 1
        return Elimination(
            self.min_pass_rate,
            self.passed,
            self.cells,
            self.allowed,
            runs={**self.runs, setup: self.runs.get(setup, 0) + 1},
            failures={**self.failures, setup: self.failures.get(setup, 0) + failed},
        )

    def eliminated(self) -> tuple[Setup, ...]:
        """The setups whose failures passed what they may have, in the order they first ran."""
        return tuple(
            setup
            for setup, failures in self.failures.items()
            if failures > self.allowed.get(setup, 0)
        )


def elimination_lines(gate: Elimination) -> list[str]:
    """The summary's lines on eliminated setups, each with its runs so far."""
    eliminated = gate.eliminated()
    if not eliminated:
        return ["Eliminated: none"]
    return [
        f"Eliminated: {setup.id} after {gate.runs[setup]} of {gate.cells.get(setup, 0)} runs, "
        f"{gate.failures[setup]} failed (at most {gate.allowed.get(setup, 0)} may fail at bar "
        f"{gate.min_pass_rate:g})"
        for setup in eliminated
    ]
