import pytest

from feedgap.packs.pack import load_packs
from feedgap.scan.conflicts import check_feed_conflicts
from feedgap.synth.generate import generate_catalog
from feedgap.synth.plant import ProblemKind

PACKS = load_packs()


@pytest.mark.parametrize("seed", [7, 8, 42])
def test_conflicts_on_a_generated_catalog_equal_the_planted_ones(seed: int) -> None:
    catalog = generate_catalog(seed=seed, count=60)
    expected = {
        (problem.product_id, problem.field)
        for problem in catalog.problems
        if problem.kind is ProblemKind.CONFLICT
    }

    found = {(c.product_id, c.field) for c in check_feed_conflicts(catalog.products, PACKS)}

    assert expected
    assert found - expected == set(), "found in addition"
    assert expected - found == set(), "missed"


def test_planted_conflict_lists_both_stated_values() -> None:
    catalog = generate_catalog(seed=7, count=60)
    conflicts = {(c.product_id, c.field): c for c in check_feed_conflicts(catalog.products, PACKS)}

    for problem in catalog.problems:
        if problem.kind is ProblemKind.CONFLICT:
            values = {value for _, value in conflicts[(problem.product_id, problem.field)].values}
            assert values == {value for _, value in problem.stated_values}


def test_clean_products_have_no_conflicts() -> None:
    catalog = generate_catalog(seed=7, count=60)
    with_problems = {problem.product_id for problem in catalog.problems}
    clean = [product for product in catalog.products if product.product_id not in with_problems]

    assert check_feed_conflicts(clean, PACKS) == ()
