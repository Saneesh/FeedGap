"""`search_products` must give exactly the stage 2 results, on a whole generated catalog.

The grid covers every field of every pack, each operator, at the pack's min, middle and max, and,
for `equals`, every value that appears in the catalog (otherwise `equals` would rarely match).
"""

import pytest
from reference_search import reference_search  # a sibling module in this test folder

from feedgap.packs.pack import load_packs
from feedgap.shop.filters import Filter
from feedgap.shop.missions import Mission, load_missions
from feedgap.shop.tools import MAX_LIMIT, search_products
from feedgap.shop.view import FeedView
from feedgap.synth.generate import generate_catalog
from feedgap.synth.write import DEFAULT_COUNT, DEFAULT_SEED

PACKS = load_packs()
CATALOG = generate_catalog(DEFAULT_SEED, DEFAULT_COUNT, PACKS)


def _grid() -> list[tuple[str, Filter]]:
    cases: list[tuple[str, Filter]] = []
    for category, pack in PACKS.items():
        for spec in pack.fields:
            points = {spec.min, (spec.min + spec.max) / 2, spec.max}
            for operator in ("max", "min", "equals"):
                for value in sorted(points):
                    cases.append(
                        (
                            category,
                            Filter(field=spec.name, operator=operator, value=value, unit=spec.unit),
                        )
                    )
            stated = {
                product.attribute(spec.name).value
                for product in CATALOG.products
                if product.category == category and product.attribute(spec.name).unit == spec.unit
            }
            for value in sorted(v for v in stated if v is not None):
                cases.append(
                    (
                        category,
                        Filter(field=spec.name, operator="equals", value=value, unit=spec.unit),
                    )
                )
    return cases


GRID = _grid()
MISSIONS = list(load_missions(packs=PACKS).values())


@pytest.fixture(scope="module")
def view() -> FeedView:
    return FeedView.of(CATALOG.products, PACKS)


@pytest.mark.parametrize(("category", "condition"), GRID)
def test_single_filter_matches_stage_2(view: FeedView, category: str, condition: Filter) -> None:
    for limit in (10, MAX_LIMIT):
        expected = reference_search(view, category, [condition], limit)
        assert search_products(view, category, [condition], limit) == expected


@pytest.mark.parametrize("mission", MISSIONS, ids=lambda mission: mission.id)
def test_mission_requirements_match_stage_2(view: FeedView, mission: Mission) -> None:
    for limit in (10, MAX_LIMIT):
        expected = reference_search(view, mission.category, mission.requirements, limit)
        assert search_products(view, mission.category, mission.requirements, limit) == expected


def test_the_grid_finds_matches() -> None:
    # A grid where nothing ever matches would compare empty results and prove nothing.
    view = FeedView.of(CATALOG.products, PACKS)
    matched = sum(
        1
        for category, condition in GRID
        if reference_search(view, category, [condition], 1)["matched"]
    )
    assert matched > len(GRID) // 2
