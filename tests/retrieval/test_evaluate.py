"""Tests for scoring each search method on retrieval queries, with a small prepared catalog."""

from decimal import Decimal

from fake_models import FakeEmbedder, FakeReranker

from feedgap.catalog.product import Attribute, Product
from feedgap.packs.pack import load_packs
from feedgap.retrieval.embeddings import Embedder
from feedgap.retrieval.evaluate import Evaluation, MethodResult, evaluate
from feedgap.retrieval.queries import RetrievalQuery
from feedgap.retrieval.rerank import Reranker
from feedgap.retrieval.truth import Truth
from feedgap.shop.filters import Filter
from feedgap.synth.answer_key import AnswerKey, KeyEntry
from feedgap.synth.plant import ProblemKind

PACKS = load_packs()


def _dishwasher(product_id: str, description: str, width: str | None = None) -> Product:
    attributes = {} if width is None else {"width": Attribute(value=Decimal(width), unit="cm")}
    return Product(
        product_id=product_id,
        category="dishwasher",
        title=f"Model {product_id}",
        description=description,
        attributes=attributes,
    )


# D1: width empty in the feed, stated only in the description (missing_text), truly 44 cm.
# D2: 60 cm wide, not relevant. D3: width empty, shown only on an image (missing_image), 44 cm.
# D4: 42 cm in the feed, no problem.
PRODUCTS = (
    _dishwasher("D1", "A slim dishwasher, 44 cm wide."),
    _dishwasher("D2", "Room for big pans.", "60"),
    _dishwasher("D3", "Clean lines in white."),
    _dishwasher("D4", "Fits most kitchens.", "42"),
)


def _entry(product_id: str, kind: ProblemKind) -> KeyEntry:
    return KeyEntry(
        product_id=product_id,
        field="width",
        kind=kind,
        true_value="44",
        unit="cm",
        feed_value=None,
        sources=(),
        stated_values={},
    )


KEY = AnswerKey(
    format_version=1,
    seed=7,
    product_count=4,
    problems=(_entry("D1", ProblemKind.MISSING_TEXT), _entry("D3", ProblemKind.MISSING_IMAGE)),
)
QUERY = RetrievalQuery(
    id="narrow",
    category="dishwasher",
    text="slim dishwasher",
    requirements=(Filter(field="width", operator="max", value=Decimal(45), unit="cm"),),
)


def _run(embedder: Embedder | None = None, reranker: Reranker | None = None) -> Evaluation:
    truth = Truth.of(PRODUCTS, KEY, PACKS)
    return evaluate([QUERY], PRODUCTS, truth, PACKS, k=10, embedder=embedder, reranker=reranker)


def _row(evaluation: Evaluation, method: str) -> MethodResult:
    return next(result for result in evaluation.results if result.method == method)


def _hidden(result: MethodResult, kind: str) -> tuple[int, int]:
    found = next(hidden for hidden in result.hidden if hidden.kind == kind)
    return found.found, found.total


def test_filters_find_no_relevant_product_whose_required_width_is_hidden() -> None:
    filters = _row(_run(), "filters")

    assert filters.scores.recall == 1 / 3  # D4 only, of D1, D3 and D4
    assert _hidden(filters, "all") == (0, 2)
    assert _hidden(filters, "missing_text") == (0, 1)
    assert _hidden(filters, "missing_image") == (0, 1)


def test_keyword_finds_the_product_whose_width_is_stated_only_in_the_description() -> None:
    keyword = _row(_run(), "keyword")

    assert _hidden(keyword, "missing_text") == (1, 1)
    assert _hidden(keyword, "missing_image") == (0, 1)


def test_with_embeddings_off_only_filters_and_keyword_are_measured() -> None:
    evaluation = _run()

    assert [result.method for result in evaluation.results] == ["filters", "keyword"]
    assert "embeddings" in evaluation.not_measured
    assert "hybrid" in evaluation.not_measured
    assert evaluation.query_count == 1
    assert evaluation.k == 10


def test_a_fake_embedder_adds_embeddings_and_hybrid_rows() -> None:
    embedder = FakeEmbedder({"slim": (1.0, 0.0), "Room": (0.0, 1.0)})

    evaluation = _run(embedder=embedder)

    assert [result.method for result in evaluation.results] == [
        "filters",
        "keyword",
        "embeddings",
        "hybrid",
    ]
    assert "embeddings" not in evaluation.not_measured


def test_a_fake_reranker_with_embeddings_off_adds_keyword_rerank() -> None:
    evaluation = _run(reranker=FakeReranker({"slim": 1.0}))

    assert [result.method for result in evaluation.results] == [
        "filters",
        "keyword",
        "keyword+rerank",
    ]
    assert "hybrid+rerank" in evaluation.not_measured


def test_both_fake_models_add_every_rerank_row() -> None:
    embedder = FakeEmbedder({"slim": (1.0, 0.0), "Room": (0.0, 1.0)})

    evaluation = _run(embedder=embedder, reranker=FakeReranker({"slim": 1.0}))

    assert [result.method for result in evaluation.results] == [
        "filters",
        "keyword",
        "embeddings",
        "hybrid",
        "keyword+rerank",
        "embeddings+rerank",
        "hybrid+rerank",
    ]
    assert evaluation.not_measured == ()


def test_a_kind_no_relevant_product_has_shows_zero_products_and_no_recall() -> None:
    conflict = next(
        hidden for hidden in _row(_run(), "keyword").hidden if hidden.kind == "conflict"
    )

    assert (conflict.found, conflict.total, conflict.recall) == (0, 0, None)
