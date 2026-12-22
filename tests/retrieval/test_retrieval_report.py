"""Tests for the text of `feedgap retrieval`: which setting each unmeasured method needs."""

from feedgap.retrieval.evaluate import ALL_METHODS, Evaluation
from feedgap.retrieval.report import retrieval_report


def _not_measured_lines(measured: tuple[str, ...], embedder: str | None, reranker: str | None):
    evaluation = Evaluation(
        k=10,
        query_count=1,
        results=(),
        not_measured=tuple(method for method in ALL_METHODS if method not in measured),
    )
    lines = retrieval_report(evaluation, embedder, reranker)
    return [line for line in lines if line.startswith("Not measured")]


def test_both_off_names_each_setting_for_what_it_blocks() -> None:
    lines = _not_measured_lines(("filters", "keyword"), None, None)

    assert lines == [
        "Not measured: embeddings, hybrid, embeddings+rerank, hybrid+rerank "
        "(FEEDGAP_EMBEDDINGS is off)",
        "Not measured: keyword+rerank (FEEDGAP_RERANKER is off)",
    ]


def test_with_embeddings_on_the_missing_rerank_rows_blame_the_reranker() -> None:
    lines = _not_measured_lines(("filters", "keyword", "embeddings", "hybrid"), "bge", None)

    assert lines == [
        "Not measured: keyword+rerank, embeddings+rerank, hybrid+rerank (FEEDGAP_RERANKER is off)"
    ]


def test_with_the_reranker_on_the_missing_rows_blame_embeddings() -> None:
    lines = _not_measured_lines(("filters", "keyword", "keyword+rerank"), None, "minilm")

    assert lines == [
        "Not measured: embeddings, hybrid, embeddings+rerank, hybrid+rerank "
        "(FEEDGAP_EMBEDDINGS is off)"
    ]
