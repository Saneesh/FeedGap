"""Tests for the retrieval queries that ship with FeedGap."""

from collections import Counter

from feedgap.packs.pack import load_packs
from feedgap.retrieval.evaluate import evaluate
from feedgap.retrieval.queries import load_queries
from feedgap.retrieval.truth import Truth
from feedgap.shop.missions import load_missions
from feedgap.synth.answer_key import AnswerKey, answer_key_text
from feedgap.synth.generate import generate_catalog
from feedgap.synth.write import DEFAULT_COUNT, DEFAULT_SEED


def test_shipped_file_has_30_queries_with_ten_per_category() -> None:
    queries = load_queries()

    assert len(queries) == 30
    assert Counter(query.category for query in queries.values()) == {
        category: 10 for category in load_packs()
    }


def test_each_query_is_a_shipped_mission_with_the_same_text_and_requirements() -> None:
    missions = load_missions()

    for query in load_queries().values():
        mission = missions[query.id]
        assert mission.request == query.text
        assert mission.category == query.category
        assert mission.requirements == query.requirements


def test_each_mission_is_a_query_with_its_request_as_text() -> None:
    queries = load_queries()

    for mission in load_missions().values():
        query = queries[mission.id]
        assert query.text == mission.request
        assert query.category == mission.category
        assert query.requirements == mission.requirements


def test_every_shipped_query_has_a_relevant_product_in_the_default_catalog() -> None:
    packs = load_packs()
    catalog = generate_catalog(DEFAULT_SEED, DEFAULT_COUNT, packs)
    # The key as the generator would write it, without going through a file.
    key = AnswerKey.model_validate_json(answer_key_text(catalog))
    truth = Truth.of(catalog.products, key, packs)

    empty = [query.id for query in load_queries().values() if not truth.relevant_ids(query)]

    assert empty == []


def test_filters_score_zero_on_hidden_facts_in_the_default_catalog() -> None:
    packs = load_packs()
    catalog = generate_catalog(DEFAULT_SEED, DEFAULT_COUNT, packs)
    key = AnswerKey.model_validate_json(answer_key_text(catalog))
    truth = Truth.of(catalog.products, key, packs)

    evaluation = evaluate(load_queries().values(), catalog.products, truth, packs, k=10)

    filters = next(result for result in evaluation.results if result.method == "filters")
    hidden = next(row for row in filters.hidden if row.kind == "all")
    assert hidden.total > 0
    assert hidden.found == 0
