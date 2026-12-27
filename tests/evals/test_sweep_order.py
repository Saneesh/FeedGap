"""Tests for the sweep's order: setups cheapest-estimated first, ties in the grid's order."""

from decimal import Decimal

from feedgap.evals.setups import DEFAULT_GRID, Setup
from feedgap.evals.sweep import cheapest_first, estimated_cost, measured_costs, order_cells
from feedgap.pricing.prices import ModelPrice
from feedgap.swarm.plan import Cell

PRICE = ModelPrice(input=Decimal("0.10"), output=Decimal("0.50"))
AGENT_4 = Setup.of("agent", None, 4)
WORKFLOW = Setup.of("workflow", None, 3)

EXPECTED = [
    "workflow/low/3",
    "workflow/medium/3",
    "workflow/high/3",
    "agent/low/4",
    "agent/medium/4",
    "agent/high/4",
    "agent/low/8",
    "agent/medium/8",
    "agent/high/8",
]


def test_measured_costs_are_the_mean_per_runner_and_steps_skipping_unknown_costs() -> None:
    samples = [
        ("agent", 8, Decimal("0.001")),
        ("agent", None, Decimal("0.003")),
        ("agent", 8, None),
        ("workflow", None, Decimal("0.0006")),
    ]

    assert measured_costs(samples) == {
        ("agent", 8): Decimal("0.002"),
        ("workflow", 3): Decimal("0.0006"),
    }


def test_a_measured_setup_costs_its_mean_and_an_unmeasured_one_its_steps_at_a_typical_call() -> (
    None
):
    measured = {("agent", 4): Decimal("0.0009")}

    assert estimated_cost(AGENT_4, measured, PRICE) == Decimal("0.0009")
    # 3 calls of 1500 input and 150 output tokens: 3 × (150 + 75) / 1,000,000 dollars.
    assert estimated_cost(WORKFLOW, measured, PRICE) == Decimal("0.000675")
    assert estimated_cost(WORKFLOW, measured, None) is None


def test_the_workflow_runs_first_when_the_store_shows_it_cheaper_per_run() -> None:
    measured = {
        ("agent", 4): Decimal("0.0009"),
        ("agent", 8): Decimal("0.0011"),
        ("workflow", 3): Decimal("0.0006"),
    }

    order = cheapest_first(DEFAULT_GRID.setups(), measured, PRICE)

    assert [setup.id for setup in order] == EXPECTED


def test_with_an_empty_store_setups_are_ordered_by_their_price_estimate() -> None:
    order = cheapest_first(DEFAULT_GRID.setups(), {}, PRICE)

    assert [setup.id for setup in order] == EXPECTED


def test_a_measured_agent_cheaper_than_the_workflows_estimate_runs_first() -> None:
    order = cheapest_first((WORKFLOW, AGENT_4), {("agent", 4): Decimal("0.0001")}, PRICE)

    assert order == (AGENT_4, WORKFLOW)


def test_with_no_price_and_no_runs_the_grid_order_stays() -> None:
    setups = DEFAULT_GRID.setups()

    assert cheapest_first(setups, {}, None) == setups


def test_cells_follow_their_setups_order_and_keep_their_own_order_within_one() -> None:
    cells = (
        Cell("careful/v1", "m1", 1, "agent", None, 4),
        Cell("careful/v1", "m1", 1, "workflow"),
        Cell("hurried/v1", "m1", 1, "agent", None, 4),
        Cell("hurried/v1", "m1", 1, "workflow"),
    )

    ordered = order_cells(cells, (WORKFLOW, AGENT_4))

    assert ordered == (cells[1], cells[3], cells[0], cells[2])
