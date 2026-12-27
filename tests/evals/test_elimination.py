"""Tests for eliminating a setup whose failed runs put the quality bar out of its reach."""

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

from feedgap.catalog.product import Attribute, Product
from feedgap.evals.setups import Setup
from feedgap.evals.sweep import Elimination, allowed_failures, elimination_lines, run_passes
from feedgap.packs.pack import load_packs
from feedgap.retrieval.truth import Truth
from feedgap.shop.agent import Outcome, RunRecord
from feedgap.shop.filters import Filter
from feedgap.shop.missions import Mission
from feedgap.shop.pick import Pick
from feedgap.swarm.plan import Cell
from feedgap.synth.answer_key import AnswerKey

AGENT_4 = Setup.of("agent", "low", 4)
WORKFLOW = Setup.of("workflow", "low", 3)
RECORD = RunRecord(
    run_id="run-1",
    trace_id=None,
    mission_id="narrow",
    provider="groq",
    model="test-model",
    prompt_id="shopper/v2",
    prompt_fingerprint="0" * 64,
    tools_fingerprint="1" * 64,
    code_version="0.1.0",
    price_version=None,
    started_at=datetime(2026, 12, 27, 9, 0, tzinfo=UTC),
    outcome=Outcome.NO_PICK,
    pick=None,
    error=None,
    steps=(),
    runner="agent",
    persona_id=None,
    persona_fingerprint=None,
    batch_id=None,
    repeat=None,
    merchant_id="demo",
    feed_fingerprint=None,
)
PASSED = replace(RECORD, run_id="passed")
FAILED = replace(RECORD, run_id="failed")


def cells(setup: Setup, count: int) -> tuple[Cell, ...]:
    return tuple(
        Cell(None, f"m{n}", 1, setup.runner, setup.effort, setup.max_steps) for n in range(count)
    )


def passed_if_named(record: RunRecord) -> bool:
    """A fake judge: a run passes when its ID says so."""
    return record.run_id == "passed"


def test_a_setup_may_fail_at_most_the_bars_share_of_its_cells_rounded_down() -> None:
    assert allowed_failures(0.9, 18) == 1
    assert allowed_failures(0.9, 10) == 1
    assert allowed_failures(0.9, 9) == 0
    assert allowed_failures(1.0, 18) == 0
    assert allowed_failures(0.0, 18) == 18


def test_the_second_failure_at_a_0_9_bar_with_18_cells_skips_the_rest() -> None:
    plan_cells = cells(AGENT_4, 18)
    gate = Elimination.of(plan_cells, 0.9, passed_if_named)

    gate = gate.after(plan_cells[0], FAILED)
    assert not gate.skips(plan_cells[2])
    gate = gate.after(plan_cells[1], FAILED)

    assert gate.skips(plan_cells[2])
    assert gate.eliminated() == (AGENT_4,)


def test_passes_never_eliminate_and_one_setup_failing_leaves_the_others() -> None:
    agent, workflow = cells(AGENT_4, 18), cells(WORKFLOW, 18)
    gate = Elimination.of(agent + workflow, 0.9, passed_if_named)

    for cell in agent[:2]:
        gate = gate.after(cell, FAILED)
    for cell in workflow[:5]:
        gate = gate.after(cell, PASSED)

    assert gate.skips(agent[5])
    assert not gate.skips(workflow[5])


def test_elimination_is_recomputed_from_saved_runs_on_resume() -> None:
    plan_cells = cells(AGENT_4, 18)

    gate = Elimination.of(
        plan_cells, 0.9, passed_if_named, saved=[(plan_cells[0], FAILED), (plan_cells[1], FAILED)]
    )

    assert gate.skips(plan_cells[2])


def test_the_summary_names_an_eliminated_setup_with_its_runs_so_far() -> None:
    plan_cells = cells(AGENT_4, 18)
    gate = Elimination.of(plan_cells, 0.9, passed_if_named)
    for cell, record in zip(plan_cells, (PASSED, FAILED, FAILED), strict=False):
        gate = gate.after(cell, record)

    assert elimination_lines(gate) == [
        "Eliminated: agent/low/4 after 3 of 18 runs, 2 failed (at most 1 may fail at bar 0.9)"
    ]


def test_with_nothing_eliminated_the_summary_says_so() -> None:
    gate = Elimination.of(cells(AGENT_4, 18), 0.9, passed_if_named)

    assert elimination_lines(gate) == ["Eliminated: none"]


def test_runs_are_judged_with_stage_5s_judge_against_the_answer_key() -> None:
    narrow = Mission(
        id="narrow",
        category="dishwasher",
        request="a dishwasher at most 45 cm wide",
        requirements=(Filter(field="width", operator="max", value=Decimal(45), unit="cm"),),
    )

    def dishwasher(product_id: str, width_cm: str) -> Product:
        return Product(
            product_id=product_id,
            category="dishwasher",
            title=f"Dishwasher {product_id}",
            attributes={"width": Attribute(value=Decimal(width_cm), unit="cm")},
        )

    products = (dishwasher("DW-001", "44"), dishwasher("DW-002", "60"))
    key = AnswerKey(format_version=1, seed=7, product_count=2, problems=())
    passes = run_passes({"narrow": narrow}, Truth.of(products, key, load_packs()))

    def picked(product_id: str) -> RunRecord:
        return replace(
            RECORD, outcome=Outcome.PICKED, pick=Pick(product_id=product_id, reasons="fits")
        )

    assert passes(picked("DW-001"))
    assert not passes(picked("DW-002"))
    # A run of a mission the eval set doesn't know can't be judged, and fails.
    assert not passes(replace(picked("DW-001"), mission_id="other"))
