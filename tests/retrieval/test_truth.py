"""Tests for true values and relevance, from the feed and its answer key."""

from decimal import Decimal

from feedgap.catalog.product import Attribute, Product
from feedgap.packs.pack import load_packs
from feedgap.retrieval.queries import RetrievalQuery
from feedgap.retrieval.truth import Truth
from feedgap.shop.filters import Filter
from feedgap.synth.answer_key import AnswerKey, KeyEntry
from feedgap.synth.plant import ProblemKind

PACKS = load_packs()


def _product(product_id: str, category: str = "dishwasher", **widths: Attribute) -> Product:
    return Product(
        product_id=product_id, category=category, title=f"Product {product_id}", attributes=widths
    )


def _cm(value: str, unit: str = "cm") -> Attribute:
    return Attribute(value=Decimal(value), unit=unit)


def _entry(product_id: str, kind: ProblemKind, true_value: str) -> KeyEntry:
    return KeyEntry(
        product_id=product_id,
        field="width",
        kind=kind,
        true_value=true_value,
        unit="cm",
        feed_value=None,
        sources=("description",),
        stated_values={},
    )


def _key(*entries: KeyEntry) -> AnswerKey:
    return AnswerKey(format_version=1, seed=7, product_count=3, problems=entries)


def _narrow(category: str = "dishwasher") -> RetrievalQuery:
    return RetrievalQuery(
        id="narrow",
        category=category,
        text="a narrow dishwasher",
        requirements=(Filter(field="width", operator="max", value=Decimal(45), unit="cm"),),
    )


def test_empty_feed_width_uses_the_true_width_from_the_key() -> None:
    products = [_product("D1")]
    truth = Truth.of(products, _key(_entry("D1", ProblemKind.MISSING_TEXT, "44")), PACKS)

    assert truth.value("D1", "width") == Decimal(44)
    assert truth.relevant_ids(_narrow()) == ("D1",)


def test_a_conflict_uses_the_true_value_not_either_stated_one() -> None:
    # The feed says 44 cm, which would pass; the key says the truth is 60 cm.
    conflict = _entry("D1", ProblemKind.CONFLICT, "60").model_copy(
        update={"stated_values": {"feed": "44", "description": "52"}}
    )
    truth = Truth.of([_product("D1", width=_cm("44"))], _key(conflict), PACKS)

    assert truth.value("D1", "width") == Decimal(60)
    assert truth.relevant_ids(_narrow()) == ()


def test_a_field_with_no_problem_uses_the_feed_value_in_the_pack_unit() -> None:
    truth = Truth.of([_product("D1", width=_cm("440", "mm"))], _key(), PACKS)

    assert truth.value("D1", "width") == Decimal(44)
    assert truth.relevant_ids(_narrow()) == ("D1",)


def test_an_empty_field_with_no_problem_has_no_true_value() -> None:
    truth = Truth.of([_product("D1")], _key(), PACKS)

    assert truth.value("D1", "width") is None
    assert truth.relevant_ids(_narrow()) == ()


def test_a_product_outside_the_query_category_is_never_relevant() -> None:
    products = [_product("D1", width=_cm("44")), _product("R1", "refrigerator", width=_cm("44"))]
    truth = Truth.of(products, _key(), PACKS)

    assert truth.relevant_ids(_narrow()) == ("D1",)
    assert truth.relevant_ids(_narrow("refrigerator")) == ("R1",)


def test_relevant_ids_are_sorted_by_id() -> None:
    products = [_product(product_id, width=_cm("44")) for product_id in ("D3", "D1", "D2")]

    assert Truth.of(products, _key(), PACKS).relevant_ids(_narrow()) == ("D1", "D2", "D3")


def test_hidden_kinds_name_the_problems_on_required_fields() -> None:
    products = [_product("D1"), _product("D2", width=_cm("44"))]
    truth = Truth.of(products, _key(_entry("D1", ProblemKind.MISSING_IMAGE, "44")), PACKS)

    assert truth.hidden_kinds("D1", _narrow()) == (ProblemKind.MISSING_IMAGE,)
    assert truth.hidden_kinds("D2", _narrow()) == ()


def test_a_conflict_whose_feed_value_is_true_is_not_a_hidden_fact() -> None:
    # The feed says 44 cm, which is the truth; only the listing text states another width.
    conflict = _entry("D1", ProblemKind.CONFLICT, "44")
    truth = Truth.of([_product("D1", width=_cm("44"))], _key(conflict), PACKS)

    assert truth.relevant_ids(_narrow()) == ("D1",)
    assert truth.hidden_kinds("D1", _narrow()) == ()


def test_a_conflict_whose_feed_value_is_wrong_is_a_hidden_fact() -> None:
    # The feed says 60 cm; the truth, stated in the text, is 44 cm.
    conflict = _entry("D1", ProblemKind.CONFLICT, "44")
    truth = Truth.of([_product("D1", width=_cm("60"))], _key(conflict), PACKS)

    assert truth.relevant_ids(_narrow()) == ("D1",)
    assert truth.hidden_kinds("D1", _narrow()) == (ProblemKind.CONFLICT,)
