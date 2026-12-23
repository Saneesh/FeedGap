"""Tests for a run's verdict: did it pick a product that truly fits, using the answer key."""

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from feedgap.catalog.product import Attribute, Product
from feedgap.losses.classify import Verdict, judge
from feedgap.packs.pack import load_packs
from feedgap.retrieval.truth import Truth
from feedgap.shop.agent import Outcome, RunRecord
from feedgap.shop.filters import Filter
from feedgap.shop.missions import Mission
from feedgap.shop.pick import Pick
from feedgap.synth.answer_key import AnswerKey

PACKS = load_packs()
NARROW = Mission(
    id="narrow",
    category="dishwasher",
    request="a dishwasher at most 45 cm wide",
    requirements=(Filter(field="width", operator="max", value=Decimal(45), unit="cm"),),
)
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
    started_at=datetime(2026, 12, 23, 9, 0, tzinfo=UTC),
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


def _dishwasher(product_id: str, width_cm: str) -> Product:
    return Product(
        product_id=product_id,
        category="dishwasher",
        title=f"Dishwasher {product_id}",
        attributes={"width": Attribute(value=Decimal(width_cm), unit="cm")},
    )


def _truth(*products: Product) -> Truth:
    key = AnswerKey(format_version=1, seed=7, product_count=len(products), problems=())
    return Truth.of(products, key, PACKS)


def _picked(product_id: str) -> RunRecord:
    return replace(RECORD, outcome=Outcome.PICKED, pick=Pick(product_id=product_id, reasons="fits"))


TRUTH = _truth(_dishwasher("DW-001", "44"), _dishwasher("DW-002", "60"))


def test_a_pick_that_truly_fits_is_a_right_pick() -> None:
    assert judge(_picked("DW-001"), NARROW, TRUTH).verdict is Verdict.RIGHT_PICK


def test_a_pick_that_is_too_wide_is_a_wrong_pick() -> None:
    assert judge(_picked("DW-002"), NARROW, TRUTH).verdict is Verdict.WRONG_PICK


def test_a_pick_of_an_unknown_product_is_a_wrong_pick() -> None:
    assert judge(_picked("DW-999"), NARROW, TRUTH).verdict is Verdict.WRONG_PICK


def test_no_pick_while_a_product_fits_is_missed() -> None:
    assert judge(RECORD, NARROW, TRUTH).verdict is Verdict.MISSED


def test_no_pick_when_nothing_fits_is_a_right_no_pick() -> None:
    truth = _truth(_dishwasher("DW-002", "60"))

    assert judge(RECORD, NARROW, truth).verdict is Verdict.RIGHT_NO_PICK


@pytest.mark.parametrize("outcome", [Outcome.STEP_LIMIT, Outcome.BUDGET])
def test_a_run_that_stopped_before_picking_is_judged_as_picking_nothing(outcome: Outcome) -> None:
    assert judge(replace(RECORD, outcome=outcome), NARROW, TRUTH).verdict is Verdict.MISSED


def test_an_error_run_is_not_judged() -> None:
    record = replace(RECORD, outcome=Outcome.ERROR, error="boom")

    assert judge(record, NARROW, TRUTH).verdict is Verdict.NOT_JUDGED
