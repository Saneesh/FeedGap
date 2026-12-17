import pytest

from feedgap.packs.pack import load_packs
from feedgap.scan.gaps import GapKind, scan_feed_gaps
from feedgap.synth.generate import generate_catalog
from feedgap.synth.plant import ProblemKind

PACKS = load_packs()

EXPECTED_GAP = {
    ProblemKind.MISSING_TEXT: GapKind.MISSING,
    ProblemKind.MISSING_IMAGE: GapKind.MISSING,
    ProblemKind.MISSING_NOWHERE: GapKind.MISSING,
    ProblemKind.WRONG_UNIT: GapKind.IMPLAUSIBLE,
}


@pytest.mark.parametrize("seed", [7, 8, 42])
def test_gaps_on_a_generated_catalog_equal_those_its_answer_key_expects(seed: int) -> None:
    catalog = generate_catalog(seed=seed, count=60)
    expected = {
        (problem.product_id, problem.field, EXPECTED_GAP[problem.kind])
        for problem in catalog.problems
        if problem.kind in EXPECTED_GAP
    }

    found = {
        (gap.product_id, gap.field, gap.kind) for gap in scan_feed_gaps(catalog.products, PACKS)
    }

    assert found - expected == set(), "found in addition"
    assert expected - found == set(), "missed"


def test_clean_products_have_no_gaps() -> None:
    catalog = generate_catalog(seed=7, count=60)
    with_problems = {problem.product_id for problem in catalog.problems}
    clean = [product for product in catalog.products if product.product_id not in with_problems]

    assert clean
    assert scan_feed_gaps(clean, PACKS) == ()
