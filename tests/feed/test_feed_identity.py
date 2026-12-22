"""Tests for a feed's fingerprint and its single merchant."""

import pytest

from feedgap.catalog.product import Product
from feedgap.feed.identity import feed_fingerprint, single_merchant
from feedgap.feed.jsonl import FeedError
from feedgap.packs.pack import load_packs
from feedgap.synth.generate import generate_catalog


def _product(product_id: str, merchant_id: str = "demo") -> Product:
    return Product(
        merchant_id=merchant_id, product_id=product_id, category="dishwasher", title=product_id
    )


def test_feeds_from_different_seeds_have_different_fingerprints() -> None:
    packs = load_packs()
    first = generate_catalog(1, 12, packs).products
    second = generate_catalog(2, 12, packs).products

    assert feed_fingerprint(first) != feed_fingerprint(second)


def test_the_same_products_in_another_order_have_the_same_fingerprint() -> None:
    products = generate_catalog(1, 12, load_packs()).products

    assert feed_fingerprint(products) == feed_fingerprint(tuple(reversed(products)))


def test_fingerprint_is_64_hex_characters() -> None:
    fingerprint = feed_fingerprint((_product("DW-001"),))

    assert len(fingerprint) == 64
    assert set(fingerprint) <= set("0123456789abcdef")


def test_a_feed_of_one_merchant_gives_that_merchant() -> None:
    assert single_merchant((_product("DW-001"), _product("DW-002"))) == "demo"


def test_a_feed_with_two_merchants_is_refused_naming_both() -> None:
    with pytest.raises(FeedError) as raised:
        single_merchant((_product("DW-001"), _product("DW-002", merchant_id="acme")))

    assert "acme" in str(raised.value)
    assert "demo" in str(raised.value)


def test_an_empty_feed_is_refused() -> None:
    with pytest.raises(FeedError, match="no products"):
        single_merchant(())
