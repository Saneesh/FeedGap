"""Tests for the retrieval metrics, with values worked out by hand."""

import math

import pytest

from feedgap.retrieval.metrics import Scores, average, score


def test_known_ranking_gives_the_hand_computed_values() -> None:
    # Relevant A and B; the ranking finds A first and B third.
    result = score(("A", "C", "B"), frozenset({"A", "B"}), k=3)

    assert result.recall == 1
    assert result.reciprocal_rank == 1
    # DCG: A at rank 1 gives 1/log2(2) = 1, B at rank 3 gives 1/log2(4) = 0.5.
    # The ideal ranking puts both first: 1/log2(2) + 1/log2(3).
    assert result.ndcg == pytest.approx((1 + 1 / math.log2(4)) / (1 + 1 / math.log2(3)))


def test_nothing_relevant_in_the_top_k_gives_zero_for_all_three() -> None:
    result = score(("C", "D", "A"), frozenset({"A"}), k=2)

    assert result == Scores(recall=0, ndcg=0, reciprocal_rank=0)


def test_recall_counts_only_the_top_k() -> None:
    result = score(("A", "C", "B"), frozenset({"A", "B"}), k=2)

    assert result.recall == 0.5


def test_reciprocal_rank_uses_the_first_relevant_result() -> None:
    assert score(("C", "D", "B", "A"), frozenset({"A", "B"}), k=4).reciprocal_rank == 1 / 3


def test_ideal_dcg_is_cut_at_k_when_more_products_are_relevant() -> None:
    # Three relevant, k = 2: the two found in the first two places are a perfect ranking.
    assert score(("A", "B"), frozenset({"A", "B", "C"}), k=2).ndcg == 1


def test_averages_are_over_queries() -> None:
    first = Scores(recall=1, ndcg=1, reciprocal_rank=1)
    second = Scores(recall=0, ndcg=0.5, reciprocal_rank=0.25)

    assert average([first, second]) == Scores(recall=0.5, ndcg=0.75, reciprocal_rank=0.625)


def test_k_below_one_is_rejected() -> None:
    with pytest.raises(ValueError, match="k"):
        score(("A",), frozenset({"A"}), k=0)
