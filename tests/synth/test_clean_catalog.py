import re
from decimal import Decimal

import pytest

from feedgap.catalog.product import Product
from feedgap.feed.jsonl import feed_text
from feedgap.packs.pack import CategoryPack, load_packs
from feedgap.synth.generate import generate_clean_catalog

PACKS = load_packs()
COMPACT = re.compile(r"((?:[WHD]\d+(?:\.\d+)?×?)+)mm")
COMPACT_PART = re.compile(r"([WHD])(\d+(?:\.\d+)?)")
LETTER_TO_FIELD = {"W": "width", "H": "height", "D": "depth"}


def stated_values(product: Product, pack: CategoryPack) -> list[tuple[str, Decimal]]:
    """Every (field, value) the product's text states, in labelled or compact form."""
    text = "\n".join((product.title, product.description, *product.bullets))
    found: list[tuple[str, Decimal]] = []
    for spec in pack.fields:
        for label in spec.labels:
            pattern = rf"\b{re.escape(label)}:? (\d+(?:\.\d+)?)"
            for match in re.finditer(pattern, text):
                found.append((spec.name, Decimal(match.group(1))))
    for compact in COMPACT.finditer(text):
        for letter, millimetres in COMPACT_PART.findall(compact.group(1)):
            found.append((LETTER_TO_FIELD[letter], Decimal(millimetres) / 10))
    return found


def test_same_seed_gives_the_same_catalog() -> None:
    first = generate_clean_catalog(seed=7, count=60)
    second = generate_clean_catalog(seed=7, count=60)

    assert first.products == second.products
    assert feed_text(first.products) == feed_text(second.products)


def test_different_seed_gives_a_different_catalog() -> None:
    assert feed_text(generate_clean_catalog(seed=7, count=60).products) != feed_text(
        generate_clean_catalog(seed=8, count=60).products
    )


def test_count_products_with_unique_ids_across_all_categories() -> None:
    products = generate_clean_catalog(seed=7, count=60).products

    assert len(products) == 60
    assert len({product.product_id for product in products}) == 60
    assert {product.category for product in products} == set(PACKS)


def test_every_required_field_is_filled_in_range_and_canonical_unit() -> None:
    for product in generate_clean_catalog(seed=7, count=60).products:
        for spec in PACKS[product.category].fields:
            attribute = product.attribute(spec.name)
            assert attribute.value is not None, (product.product_id, spec.name)
            assert attribute.unit == spec.unit
            assert spec.min <= attribute.value <= spec.max


def test_every_stated_value_matches_the_attribute() -> None:
    for product in generate_clean_catalog(seed=7, count=60).products:
        pack = PACKS[product.category]
        stated = stated_values(product, pack)
        assert stated, product.product_id
        for name, value in stated:
            assert value == product.attribute(name).value, (product.product_id, name)


def test_titles_contain_no_digits() -> None:
    for product in generate_clean_catalog(seed=7, count=60).products:
        assert not re.search(r"\d", product.title), product.title


def test_every_product_references_its_spec_image() -> None:
    for product in generate_clean_catalog(seed=7, count=60).products:
        assert product.images == (f"images/{product.product_id}.png",)


def test_some_descriptions_use_compact_dimensions() -> None:
    products = generate_clean_catalog(seed=7, count=60).products

    assert any(COMPACT.search(product.description) for product in products)


@pytest.mark.parametrize("count", [0, -1])
def test_count_must_be_positive(count: int) -> None:
    with pytest.raises(ValueError, match="count"):
        generate_clean_catalog(seed=7, count=count)
