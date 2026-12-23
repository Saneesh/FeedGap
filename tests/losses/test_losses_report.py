"""Tests for the losses report: verdicts and classes per group, and the products losing most."""

from dataclasses import replace

from losses_fixtures import FINGERPRINT, MISSION, PRODUCTS, a_run, four_runs

from feedgap.losses.report import LossGroup, judge_runs, loss_summary_lines, losses_report
from feedgap.packs.pack import load_packs
from feedgap.retrieval.truth import Truth
from feedgap.shop.missions import load_missions
from feedgap.synth.answer_key import AnswerKey, KeyEntry
from feedgap.synth.plant import ProblemKind

PACKS = load_packs()
MISSIONS = load_missions(packs=PACKS)


def _entry(product_id: str, kind: ProblemKind) -> KeyEntry:
    return KeyEntry(
        product_id=product_id,
        field="width",
        kind=kind,
        true_value="44",
        unit="cm",
        feed_value=None,
        sources=("description",),
        stated_values={},
    )


KEY = AnswerKey(
    format_version=1,
    seed=7,
    product_count=4,
    problems=(_entry("DW-004", ProblemKind.MISSING_TEXT), _entry("DW-005", ProblemKind.CONFLICT)),
)
TRUTH = Truth.of(PRODUCTS, KEY, PACKS)


def test_the_report_counts_verdicts_and_classes_per_persona() -> None:
    selection = judge_runs(four_runs(), MISSIONS, TRUTH, FINGERPRINT)

    lines = losses_report(selection, [LossGroup.PERSONA])

    assert "All runs: 4 runs" in lines
    assert "  verdicts: right_pick 2, wrong_pick 1, missed 1" in lines
    # The careful runs win DW-001 and lose DW-004 and DW-005 to the feed; the wrong pick and the
    # no pick lose DW-001 as shopper misses; DW-009 never fits.
    assert "  classes:  won 2, conflict 4, data_loss 4, shopper_miss 2, genuine_misfit 4" in lines
    assert "persona=careful/v1: 2 runs" in lines
    assert "  verdicts: right_pick 2" in lines
    assert "persona=hurried/v1: 2 runs" in lines
    assert "  verdicts: wrong_pick 1, missed 1" in lines


def test_the_products_losing_most_to_the_feed_show_their_hidden_fields_and_kinds() -> None:
    lines = losses_report(judge_runs(four_runs(), MISSIONS, TRUTH, FINGERPRINT), [])

    start = lines.index("Losing most to data_loss and conflict:")
    assert lines[start + 1 : start + 3] == [
        "  DW-004: 4 runs (data_loss 4); hidden: width (missing_text)",
        "  DW-005: 4 runs (conflict 4); hidden: width (conflict)",
    ]


def test_runs_on_another_feed_are_left_out_and_counted() -> None:
    other = [a_run(f"o{n}", "careful/v1", "DW-001", feed_fingerprint="f" * 64) for n in range(3)]

    selection = judge_runs([*four_runs(), *other], MISSIONS, TRUTH, FINGERPRINT)

    assert len(selection.judged) == 4
    assert "Left out: 3 runs that ran on another feed" in losses_report(selection, [])


def test_a_run_with_an_unknown_mission_is_left_out_and_counted() -> None:
    lost = replace(a_run("x", "careful/v1", "DW-001"), mission_id="gone")

    lines = losses_report(judge_runs([lost], MISSIONS, TRUTH, FINGERPRINT), [])

    assert "Left out: 1 run whose mission isn't in the missions file" in lines
    assert "No runs to judge." in lines


def test_the_swarm_summary_has_one_line_of_verdicts_and_one_of_classes() -> None:
    lines = loss_summary_lines(judge_runs(four_runs(), MISSIONS, TRUTH, FINGERPRINT))

    assert lines == [
        "Verdicts: right_pick 2, wrong_pick 1, missed 1",
        "Losses:   won 2, conflict 4, data_loss 4, shopper_miss 2, genuine_misfit 4",
    ]


def test_the_mission_in_the_fixture_is_shipped() -> None:
    assert MISSION in MISSIONS
