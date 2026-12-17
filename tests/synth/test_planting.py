import re
from collections import Counter
from decimal import Decimal

import pytest

from feedgap.catalog.product import Product
from feedgap.packs.pack import FieldSpec, load_packs
from feedgap.synth.generate import Catalog, generate_catalog
from feedgap.synth.plant import Problem, ProblemKind

PACKS = load_packs()
COMPACT_LETTERS = {"width": "W", "height": "H", "depth": "D"}


@pytest.fixture(scope="module")
def catalog() -> Catalog:
    return generate_catalog(seed=7, count=60)


def mentions(text: str, spec: FieldSpec) -> bool:
    """True when `text` states a value for the field, labelled or in compact form."""
    labelled = any(re.search(rf"\b{re.escape(label)}:? \d", text) for label in spec.labels)
    letter = COMPACT_LETTERS.get(spec.name)
    compact = bool(letter) and bool(re.search(rf"\b(?:[WHD]\d+(?:\.\d+)?×)*{letter}\d", text))
    return labelled or compact


def product_of(catalog: Catalog, problem: Problem) -> Product:
    return next(p for p in catalog.products if p.product_id == problem.product_id)


def problems_of(catalog: Catalog, kind: ProblemKind) -> list[Problem]:
    return [problem for problem in catalog.problems if problem.kind is kind]


def test_every_kind_planted_at_least_twice_and_a_quarter_clean(catalog: Catalog) -> None:
    kinds = Counter(problem.kind for problem in catalog.problems)
    assert set(kinds) == set(ProblemKind)
    assert min(kinds.values()) >= 2
    with_problems = {problem.product_id for problem in catalog.problems}
    assert len(catalog.products) - len(with_problems) >= len(catalog.products) / 4


def test_at_most_one_problem_per_product(catalog: Catalog) -> None:
    ids = [problem.product_id for problem in catalog.problems]
    assert len(ids) == len(set(ids))


def test_same_seed_plants_the_same_problems() -> None:
    assert generate_catalog(seed=7, count=60) == generate_catalog(seed=7, count=60)


def test_missing_text_empties_the_field_and_states_it_only_in_the_description(
    catalog: Catalog,
) -> None:
    for problem in problems_of(catalog, ProblemKind.MISSING_TEXT):
        product = product_of(catalog, problem)
        spec = PACKS[product.category].field(problem.field)
        assert product.attribute(problem.field).is_empty
        assert mentions(product.description, spec)
        assert not mentions(product.title, spec)
        assert not any(mentions(bullet, spec) for bullet in product.bullets)


def test_some_missing_text_uses_compact_dimensions(catalog: Catalog) -> None:
    compact = [
        problem
        for problem in problems_of(catalog, ProblemKind.MISSING_TEXT)
        if problem.field in ("width", "depth")
        and re.search(r"[WHD]\d+×.*mm", product_of(catalog, problem).description)
    ]
    assert compact


def test_missing_image_empties_the_field_and_no_text_states_it(catalog: Catalog) -> None:
    for problem in problems_of(catalog, ProblemKind.MISSING_IMAGE):
        product = product_of(catalog, problem)
        spec = PACKS[product.category].field(problem.field)
        assert product.attribute(problem.field).is_empty
        assert not mentions("\n".join((product.title, product.description, *product.bullets)), spec)
        assert problem.field in catalog.image_fields(problem.product_id)


def test_missing_nowhere_states_the_field_nowhere(catalog: Catalog) -> None:
    for problem in problems_of(catalog, ProblemKind.MISSING_NOWHERE):
        product = product_of(catalog, problem)
        spec = PACKS[product.category].field(problem.field)
        assert product.attribute(problem.field).is_empty
        assert not mentions("\n".join((product.title, product.description, *product.bullets)), spec)
        assert problem.field not in catalog.image_fields(problem.product_id)


def test_wrong_unit_holds_millimetres_labelled_as_centimetres(catalog: Catalog) -> None:
    for problem in problems_of(catalog, ProblemKind.WRONG_UNIT):
        product = product_of(catalog, problem)
        spec = PACKS[product.category].field(problem.field)
        attribute = product.attribute(problem.field)
        assert spec.kind == "length"
        assert attribute.unit == "cm"
        assert attribute.value == problem.true_value * 10
        assert attribute.value is not None
        assert attribute.value > spec.max
        assert not mentions("\n".join((product.title, product.description, *product.bullets)), spec)
        assert problem.field in catalog.image_fields(problem.product_id)


def test_conflict_title_and_bullets_disagree_and_attribute_holds_the_truth(
    catalog: Catalog,
) -> None:
    for problem in problems_of(catalog, ProblemKind.CONFLICT):
        product = product_of(catalog, problem)
        spec = PACKS[product.category].field(problem.field)
        title_value = _value(product.title, spec)
        bullet_value = _value("\n".join(product.bullets), spec)
        assert title_value != bullet_value
        assert problem.true_value in (title_value, bullet_value)
        assert product.attribute(problem.field).value == problem.true_value
        assert not mentions(product.description, spec)


def _value(text: str, spec: FieldSpec) -> Decimal:
    for label in spec.labels:
        match = re.search(rf"\b{re.escape(label)}:? (\d+(?:\.\d+)?)", text)
        if match:
            return Decimal(match.group(1))
    raise AssertionError(f"{spec.name} not stated in {text!r}")


def test_small_catalogs_still_generate() -> None:
    catalog = generate_catalog(seed=1, count=3)

    assert len(catalog.products) == 3
    assert len(catalog.problems) == 2


@pytest.mark.parametrize("seed", range(50))
def test_generation_works_for_many_seeds(seed: int) -> None:
    catalog = generate_catalog(seed=seed, count=60)

    assert len(catalog.problems) == 40
