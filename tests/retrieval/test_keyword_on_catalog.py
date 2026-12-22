"""Keyword search on the generated catalog finds what its descriptive sentences say."""

from feedgap.packs.pack import load_packs
from feedgap.retrieval.index import ProductIndex
from feedgap.synth.generate import generate_catalog
from feedgap.synth.phrases import band
from feedgap.synth.write import DEFAULT_COUNT, DEFAULT_SEED


def test_quiet_finds_only_dishwashers_with_a_low_stated_noise() -> None:
    packs = load_packs()
    catalog = generate_catalog(DEFAULT_SEED, DEFAULT_COUNT, packs)
    products = {product.product_id: product for product in catalog.products}
    noise = packs["dishwasher"].field("noise")

    found = ProductIndex.build(catalog.products, packs).keyword_ids("quiet", "dishwasher")

    assert found
    for product_id in found:
        stated = products[product_id].attribute("noise").value
        assert stated is not None
        assert band(noise, stated) == "low", product_id
