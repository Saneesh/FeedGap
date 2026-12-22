"""Tests for reranking the top 20 text search results with a cross-encoder."""

import sys
from pathlib import Path

import pytest
from fake_models import FakeEmbedder, FakeReranker  # sibling modules in this test folder

from feedgap.catalog.product import Product
from feedgap.config.errors import ConfigError
from feedgap.packs.pack import load_packs
from feedgap.retrieval.embeddings import EmbeddingIndex
from feedgap.retrieval.index import ProductIndex
from feedgap.retrieval.local_models import load_reranker
from feedgap.retrieval.rerank import TOP, rerank_top
from feedgap.retrieval.settings import RetrievalSettings
from feedgap.retrieval.text_search import TextSearch


def _text(product_id: str) -> str:
    return f"listing {product_id}"


def test_the_reranker_reorders_the_results() -> None:
    reranker = FakeReranker({"C": 3.0, "A": 2.0, "B": 1.0})

    assert rerank_top(("A", "B", "C"), "query", _text, reranker) == ("C", "A", "B")


def test_only_the_top_20_are_scored_and_the_rest_keep_their_order() -> None:
    ranking = tuple(f"P{n:02d}" for n in range(1, 26))
    reranker = FakeReranker({"P20": 9.0})

    reranked = rerank_top(ranking, "query", _text, reranker)

    ((query, texts),) = reranker.calls
    assert query == "query"
    assert TOP == 20
    assert texts == [_text(pid) for pid in ranking[:TOP]]
    assert reranked[0] == "P20"
    assert reranked[TOP:] == ranking[TOP:]


def test_equal_scores_go_to_the_product_id() -> None:
    reranker = FakeReranker({})

    assert rerank_top(("Z", "X", "Y"), "query", _text, reranker) == ("X", "Y", "Z")


PRODUCTS = (
    Product(product_id="DW-001", category="dishwasher", title="Calm", description="Quiet."),
    Product(product_id="DW-002", category="dishwasher", title="Hush", description="Quiet, silent."),
)


@pytest.fixture
def index() -> ProductIndex:
    return ProductIndex.build(PRODUCTS, load_packs())


def test_keyword_results_reranked_are_named_keyword_rerank(index: ProductIndex) -> None:
    reranker = FakeReranker({"Hush": 5.0})

    result = TextSearch(index, reranker=reranker).search("quiet", "dishwasher")

    assert result.method == "keyword+rerank"
    assert result.product_ids[0] == "DW-002"
    # The reranker reads the same listing text the index holds.
    ((_, texts),) = reranker.calls
    assert sorted(texts) == ["Calm\nQuiet.", "Hush\nQuiet, silent."]


def test_hybrid_results_reranked_are_named_hybrid_rerank(index: ProductIndex) -> None:
    embeddings = EmbeddingIndex.build(PRODUCTS, FakeEmbedder({"quiet": (1.0, 0.0)}))

    result = TextSearch(index, embeddings, FakeReranker({})).search("quiet", "dishwasher")

    assert result.method == "hybrid+rerank"


def _settings(reranker: bool) -> RetrievalSettings:
    return RetrievalSettings(
        embeddings=False, embedding_model="m", model_cache=Path("x"), reranker=reranker
    )


def test_off_gives_no_reranker_and_never_imports_fastembed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "fastembed", None)

    assert load_reranker(_settings(reranker=False)) is None


def test_on_without_the_package_names_the_setting_and_the_install_command(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "fastembed", None)

    with pytest.raises(ConfigError) as excinfo:
        load_reranker(_settings(reranker=True))

    (problem,) = excinfo.value.problems
    assert "FEEDGAP_RERANKER" in problem
    assert "uv sync --extra embeddings" in problem
