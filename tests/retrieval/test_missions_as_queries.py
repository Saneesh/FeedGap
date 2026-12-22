"""Tests for the shipped missions as retrieval queries, on the default catalog."""

from feedgap.packs.pack import load_packs
from feedgap.retrieval.evaluate import evaluate
from feedgap.retrieval.truth import Truth
from feedgap.shop.missions import load_missions
from feedgap.synth.answer_key import AnswerKey, answer_key_text
from feedgap.synth.generate import generate_catalog
from feedgap.synth.write import DEFAULT_COUNT, DEFAULT_SEED


def test_every_shipped_query_has_a_relevant_product_in_the_default_catalog() -> None:
    packs = load_packs()
    catalog = generate_catalog(DEFAULT_SEED, DEFAULT_COUNT, packs)
    # The key as the generator would write it, without going through a file.
    key = AnswerKey.model_validate_json(answer_key_text(catalog))
    truth = Truth.of(catalog.products, key, packs)

    empty = [query.id for query in load_missions().values() if not truth.relevant_ids(query)]

    assert empty == []


def test_filters_score_zero_on_hidden_facts_in_the_default_catalog() -> None:
    packs = load_packs()
    catalog = generate_catalog(DEFAULT_SEED, DEFAULT_COUNT, packs)
    key = AnswerKey.model_validate_json(answer_key_text(catalog))
    truth = Truth.of(catalog.products, key, packs)

    evaluation = evaluate(load_missions().values(), catalog.products, truth, packs, k=10)

    filters = next(result for result in evaluation.results if result.method == "filters")
    hidden = next(row for row in filters.hidden if row.kind == "all")
    assert hidden.total > 0
    assert hidden.found == 0
