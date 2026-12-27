"""The sweep's order: setups cheapest-estimated first, so the setups most likely to be chosen are
measured first while the free tier's daily requests last.

A setup's estimate is the store's mean cost per run for its runner and step limit. A setup the store
has no runs for is estimated at its step limit times the price of a typical call. The effort is not
part of the key: it changes a run's tokens, not its runner or steps, and keying by it would leave
most setups unmeasured.
"""

from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal

from feedgap.evals.setups import Setup
from feedgap.pricing.cost import call_cost
from feedgap.pricing.prices import ModelPrice
from feedgap.shop.agent import DEFAULT_MAX_STEPS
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
