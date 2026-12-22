"""Tests for the descriptive sentences in generated listings."""

import random
import re
from dataclasses import replace
from decimal import Decimal

from feedgap.packs.pack import load_packs
from feedgap.synth.draft import Draft, frozen, render
from feedgap.synth.generate import clean_draft, generate_catalog
from feedgap.synth.phrases import PHRASES
from feedgap.synth.write import DEFAULT_COUNT, DEFAULT_SEED

PACKS = load_packs()
DISHWASHER = PACKS["dishwasher"]
QUIET = PHRASES["dishwasher"]["noise"]["low"]
# Middle-third values for every dishwasher field, so no field gets a sentence.
MIDDLE = {"width": 52, "height": 85, "depth": 57, "place_settings": 11, "noise": 45}


def _dishwasher(**truth: int) -> Draft:
    draft = clean_draft(0, DISHWASHER, random.Random(1))
    values = {name: Decimal(value) for name, value in (MIDDLE | truth).items()}
    return replace(draft, truth=frozen(values))


def _description(draft: Draft) -> str:
    return render(draft, DISHWASHER).description


def test_a_quiet_dishwasher_gets_a_quiet_sentence() -> None:
    description = _description(_dishwasher(noise=39))

    assert sum(sentence in description for sentence in QUIET) == 1


def test_a_middle_value_gets_no_sentence() -> None:
    description = _description(_dishwasher())

    assert not any(sentence in description for sentence in QUIET)


def test_a_planted_field_gets_no_sentence() -> None:
    planted = replace(_dishwasher(noise=39), planted=("noise",))

    assert not any(sentence in _description(planted) for sentence in QUIET)


def test_no_phrase_contains_a_digit() -> None:
    sentences = [
        sentence
        for fields in PHRASES.values()
        for bands in fields.values()
        for options in bands.values()
        for sentence in options
    ]

    assert sentences
    assert not [sentence for sentence in sentences if re.search(r"\d", sentence)]


def test_every_phrase_names_a_real_field_and_band() -> None:
    for category, fields in PHRASES.items():
        names = {spec.name for spec in PACKS[category].fields}
        assert set(fields) <= names
        for bands in fields.values():
            assert set(bands) <= {"low", "high"}


def test_the_same_product_always_gets_the_same_sentence() -> None:
    assert _description(_dishwasher(noise=39)) == _description(_dishwasher(noise=39))


def test_family_appears_only_where_a_phrase_says_it() -> None:
    assert "family" not in _description(_dishwasher()).lower()


def test_generated_products_have_no_sentence_for_their_planted_field() -> None:
    catalog = generate_catalog(DEFAULT_SEED, DEFAULT_COUNT, PACKS)
    products = {product.product_id: product for product in catalog.products}

    for problem in catalog.problems:
        product = products[problem.product_id]
        bands = PHRASES.get(product.category, {}).get(problem.field, {})
        sentences = [sentence for options in bands.values() for sentence in options]
        assert not [s for s in sentences if s in product.description], problem


def test_generated_catalog_has_descriptive_sentences() -> None:
    catalog = generate_catalog(DEFAULT_SEED, DEFAULT_COUNT, PACKS)
    quiet = [p for p in catalog.products if any(s in p.description for s in QUIET)]

    assert quiet
