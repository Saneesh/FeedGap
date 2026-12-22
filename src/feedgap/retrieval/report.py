"""The text of `feedgap retrieval`: one metrics table, and one table of recall on hidden facts."""

from feedgap.retrieval.evaluate import Evaluation, HiddenRecall

_METHOD_WIDTH = 18
_CELL_WIDTH = 16


def retrieval_report(
    evaluation: Evaluation, embedding_model: str | None, reranker_model: str | None
) -> list[str]:
    """The report's lines: the setup, the metrics per method, what wasn't measured, and the
    hidden-fact recall per method and problem kind."""
    k = evaluation.k
    lines = [
        f"Retrieval: {evaluation.query_count} queries, k = {k}",
        f"Embeddings: {embedding_model or 'off'}",
        f"Reranker:   {reranker_model or 'off'}",
        "",
        f"{'Method':<{_METHOD_WIDTH}}{f'recall@{k}':>10}{f'nDCG@{k}':>10}{'MRR':>10}",
    ]
    for result in evaluation.results:
        scores = result.scores
        lines.append(
            f"{result.method:<{_METHOD_WIDTH}}"
            f"{scores.recall:>10.3f}{scores.ndcg:>10.3f}{scores.reciprocal_rank:>10.3f}"
        )
    lines += _not_measured(evaluation.not_measured, embeddings_on=embedding_model is not None)
    lines += _hidden_table(evaluation)
    return lines


def _not_measured(methods: tuple[str, ...], *, embeddings_on: bool) -> list[str]:
    if not methods:
        return []
    # A missing method that uses embeddings is blamed on embeddings when they are off; every other
    # missing method is a `+rerank` one, so the reranker is off.
    needs_embeddings = (
        [] if embeddings_on else [m for m in methods if m.startswith(("embeddings", "hybrid"))]
    )
    needs_reranker = [m for m in methods if m not in needs_embeddings]
    lines = [""]
    if needs_embeddings:
        lines.append(f"Not measured: {', '.join(needs_embeddings)} (FEEDGAP_EMBEDDINGS is off)")
    if needs_reranker:
        lines.append(f"Not measured: {', '.join(needs_reranker)} (FEEDGAP_RERANKER is off)")
    return lines


def _hidden_table(evaluation: Evaluation) -> list[str]:
    if not evaluation.results:
        return []
    kinds = [hidden.kind for hidden in evaluation.results[0].hidden]
    lines = [
        "",
        f"Recall@{evaluation.k} on hidden facts: relevant products whose feed hides or garbles a",
        "field the query requires, found / such products, by planted problem kind.",
        "",
        f"{'Method':<{_METHOD_WIDTH}}" + "".join(f"{kind:>{_CELL_WIDTH}}" for kind in kinds),
    ]
    for result in evaluation.results:
        cells = "".join(f"{_cell(hidden):>{_CELL_WIDTH}}" for hidden in result.hidden)
        lines.append(f"{result.method:<{_METHOD_WIDTH}}{cells}")
    return lines


def _cell(hidden: HiddenRecall) -> str:
    """`0.50 (3/6)`, or `-` when no relevant product has this kind of hidden fact."""
    if hidden.recall is None:
        return "-"
    return f"{hidden.recall:.2f} ({hidden.found}/{hidden.total})"
