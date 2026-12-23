"""Tests for each product's loss class in a run: why a product that fits wasn't the pick."""

from dataclasses import replace
from decimal import Decimal

from test_verdict import NARROW, RECORD, _picked  # pyright: ignore[reportPrivateUsage]

from feedgap.catalog.product import Attribute, Product
from feedgap.losses.classify import LossClass, judge
from feedgap.packs.pack import load_packs
from feedgap.retrieval.truth import Truth
from feedgap.shop.agent import Outcome
from feedgap.shop.filters import Filter
from feedgap.synth.answer_key import AnswerKey, KeyEntry
from feedgap.synth.plant import ProblemKind

PACKS = load_packs()
# `model_copy(update=...)` returns a new pydantic object with those fields changed.
QUIET_NARROW = NARROW.model_copy(
    update={
        "requirements": (
            *NARROW.requirements,
            Filter(field="noise", operator="max", value=Decimal(44), unit="dB"),
        )
    }
)


def _dishwasher(product_id: str, width_cm: str | None, noise_db: str = "42") -> Product:
    width = Attribute(value=Decimal(width_cm), unit="cm") if width_cm else Attribute()
    return Product(
        product_id=product_id,
        category="dishwasher",
        title=f"Dishwasher {product_id}",
        attributes={"width": width, "noise": Attribute(value=Decimal(noise_db), unit="dB")},
    )


def _entry(product_id: str, kind: ProblemKind, true_value: str, field: str = "width") -> KeyEntry:
    return KeyEntry(
        product_id=product_id,
        field=field,
        kind=kind,
        true_value=true_value,
        unit="dB" if field == "noise" else "cm",
        feed_value=None,
        sources=("description",),
        stated_values={},
    )


def _truth(products: list[Product], *entries: KeyEntry) -> Truth:
    key = AnswerKey(format_version=1, seed=7, product_count=len(products), problems=entries)
    return Truth.of(products, key, PACKS)


def test_a_width_only_in_the_description_is_a_data_loss_and_the_pick_is_won() -> None:
    products = [_dishwasher("DW-002", "44"), _dishwasher("DW-004", None)]
    truth = _truth(products, _entry("DW-004", ProblemKind.MISSING_TEXT, "44"))

    judgement = judge(_picked("DW-002"), NARROW, truth)

    assert judgement.loss_of("DW-002") is LossClass.WON
    assert judgement.loss_of("DW-004") is LossClass.DATA_LOSS


def test_a_wrong_feed_width_that_the_text_contradicts_is_a_conflict() -> None:
    products = [_dishwasher("DW-002", "44"), _dishwasher("DW-005", "60")]
    truth = _truth(products, _entry("DW-005", ProblemKind.CONFLICT, "44"))

    judgement = judge(_picked("DW-002"), NARROW, truth)

    assert judgement.loss_of("DW-005") is LossClass.CONFLICT


def test_a_conflict_wins_over_a_data_loss_on_the_same_product() -> None:
    products = [_dishwasher("DW-002", "44"), _dishwasher("DW-006", "60", noise_db="50")]
    truth = _truth(
        products,
        _entry("DW-006", ProblemKind.MISSING_TEXT, "44"),
        _entry("DW-006", ProblemKind.CONFLICT, "42", field="noise"),
    )

    judgement = judge(_picked("DW-002"), QUIET_NARROW, truth)

    assert judgement.loss_of("DW-006") is LossClass.CONFLICT


def test_a_fully_described_product_passed_over_for_another_fit_is_a_fair_loss() -> None:
    truth = _truth([_dishwasher("DW-001", "44"), _dishwasher("DW-003", "45")])

    judgement = judge(_picked("DW-001"), NARROW, truth)

    assert judgement.loss_of("DW-003") is LossClass.FAIR_LOSS


def test_a_fully_described_product_is_a_shopper_miss_when_no_fit_was_picked() -> None:
    truth = _truth([_dishwasher("DW-003", "45"), _dishwasher("DW-009", "60")])

    assert judge(RECORD, NARROW, truth).loss_of("DW-003") is LossClass.SHOPPER_MISS
    assert judge(_picked("DW-009"), NARROW, truth).loss_of("DW-003") is LossClass.SHOPPER_MISS


def test_a_product_that_does_not_fit_is_a_genuine_misfit_picked_or_not() -> None:
    truth = _truth([_dishwasher("DW-003", "45"), _dishwasher("DW-009", "60")])

    assert judge(RECORD, NARROW, truth).loss_of("DW-009") is LossClass.GENUINE_MISFIT
    assert judge(_picked("DW-009"), NARROW, truth).loss_of("DW-009") is LossClass.GENUINE_MISFIT


def test_each_loss_names_its_hidden_fields_and_kinds() -> None:
    products = [_dishwasher("DW-002", "44"), _dishwasher("DW-004", None)]
    truth = _truth(products, _entry("DW-004", ProblemKind.MISSING_TEXT, "44"))

    losses = {loss.product_id: loss for loss in judge(_picked("DW-002"), NARROW, truth).losses}

    assert losses["DW-004"].hidden == (("width", ProblemKind.MISSING_TEXT),)
    assert losses["DW-002"].hidden == ()


def test_only_products_in_the_mission_category_get_a_class() -> None:
    fridge = Product(product_id="RF-001", category="refrigerator", title="Fridge", attributes={})
    truth = _truth([_dishwasher("DW-001", "44"), fridge])

    judgement = judge(_picked("DW-001"), NARROW, truth)

    assert [loss.product_id for loss in judgement.losses] == ["DW-001"]


def test_an_error_run_classes_no_product() -> None:
    truth = _truth([_dishwasher("DW-001", "44")])

    assert judge(replace(RECORD, outcome=Outcome.ERROR), NARROW, truth).losses == ()
