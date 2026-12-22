"""Tests for reciprocal rank fusion (RRF) with k = 60."""

import pytest

from feedgap.retrieval.fusion import rrf, rrf_scores


def test_scores_add_one_over_sixty_plus_rank() -> None:
    keyword = ["A", "B"]
    embedding = ["B", "C", "A"]

    scores = rrf_scores([keyword, embedding])

    assert scores["A"] == pytest.approx(1 / 61 + 1 / 63)
    assert scores["B"] == pytest.approx(1 / 62 + 1 / 61)


def test_a_product_ranked_well_by_both_comes_first() -> None:
    assert rrf([["A", "B"], ["B", "C", "A"]])[:2] == ("B", "A")


def test_a_product_found_by_one_method_only_is_kept() -> None:
    scores = rrf_scores([[], ["X"]])

    assert scores == {"X": pytest.approx(1 / 61)}
    assert rrf([["A"], ["X"]]) == ("A", "X")  # equal scores: by product ID


def test_ties_go_to_the_product_id() -> None:
    # Z is 1st and 2nd, Y is 2nd and 1st: the same score, so Y (the lower ID) comes first.
    assert rrf([["Z", "Y"], ["Y", "Z"]]) == ("Y", "Z")


def test_no_rankings_give_nothing() -> None:
    assert rrf([]) == ()
