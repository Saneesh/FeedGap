"""What `feedgap losses` prints: verdicts and loss classes per group, and the products losing most.

`judge_runs` picks the runs that can be judged against this feed's answer key and judges each;
`losses_report` and `loss_summary_lines` turn the result into text. Neither calls a model.
"""

from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from feedgap.catalog.product import Product
from feedgap.losses.classify import Judgement, LossClass, Verdict, judge
from feedgap.packs.pack import CategoryPack
from feedgap.retrieval.truth import Truth
from feedgap.shop.agent import RunRecord
from feedgap.shop.missions import Mission
from feedgap.synth.answer_key import AnswerKeyError, read_answer_key
from feedgap.synth.plant import ProblemKind

# The classes a feed fix could recover, or a merchant must resolve: the Fixer's work list.
FEED_LOSSES = (LossClass.CONFLICT, LossClass.DATA_LOSS)
# How many products the "losing most" list shows.
MOST_LOSING = 10


class LossGroup(StrEnum):
    """A field the losses report can group runs by (`--by`)."""

    PERSONA = "persona"
    RUNNER = "runner"
    MISSION = "mission"


_GROUP_KEYS: dict[LossGroup, Callable[[RunRecord], str]] = {
    LossGroup.PERSONA: lambda record: record.persona_id or "none",
    LossGroup.RUNNER: lambda record: record.runner,
    LossGroup.MISSION: lambda record: record.mission_id,
}


@dataclass(frozen=True)
class JudgedRun:
    record: RunRecord
    judgement: Judgement


@dataclass(frozen=True)
class Selection:
    """The judged runs, and how many runs were left out and why."""

    judged: tuple[JudgedRun, ...]
    other_feed: int
    unknown_mission: int


def judge_runs(
    records: Iterable[RunRecord], missions: Mapping[str, Mission], truth: Truth, fingerprint: str
) -> Selection:
    """Judge each run that ran on the feed with `fingerprint`, and count the others.

    A run on another feed (or one that recorded no feed) is left out: its products' true values
    could differ from this answer key's.
    """
    judged: list[JudgedRun] = []
    other_feed = unknown_mission = 0
    for record in records:
        mission = missions.get(record.mission_id)
        if record.feed_fingerprint != fingerprint:
            other_feed += 1
        elif mission is None:
            unknown_mission += 1
        else:
            judged.append(JudgedRun(record, judge(record, mission, truth)))
    return Selection(tuple(judged), other_feed, unknown_mission)


def losses_report(selection: Selection, by: Sequence[LossGroup]) -> list[str]:
    """The text `feedgap losses` prints: what was left out, the totals, each group, then the
    products losing most to the feed."""
    lines = _left_out_lines(selection)
    if not selection.judged:
        return [*lines, "No runs to judge."]
    lines += _block("All runs", selection.judged)
    for key, runs in _groups(selection.judged, by):
        label = ", ".join(f"{field}={value}" for field, value in zip(by, key, strict=True))
        lines += _block(label, runs)
    return lines + _most_losing_lines(selection.judged)


def loss_summary_lines(selection: Selection) -> list[str]:
    """The two lines the swarm's batch summary adds: verdicts and loss classes."""
    return [
        f"Verdicts: {_verdicts_text(selection.judged)}",
        f"Losses:   {_classes_text(selection.judged)}",
    ]


def _left_out_lines(selection: Selection) -> list[str]:
    lines: list[str] = []
    if selection.other_feed:
        lines.append(f"Left out: {_count(selection.other_feed, 'run')} that ran on another feed")
    if selection.unknown_mission:
        runs = _count(selection.unknown_mission, "run")
        lines.append(f"Left out: {runs} whose mission isn't in the missions file")
    return lines


def _groups(
    judged: Sequence[JudgedRun], by: Sequence[LossGroup]
) -> list[tuple[tuple[str, ...], list[JudgedRun]]]:
    if not by:
        return []
    groups: dict[tuple[str, ...], list[JudgedRun]] = {}
    for run in judged:
        key = tuple(_GROUP_KEYS[field](run.record) for field in by)
        groups.setdefault(key, []).append(run)
    return sorted(groups.items())


def _block(label: str, runs: Sequence[JudgedRun]) -> list[str]:
    return [
        f"{label}: {_count(len(runs), 'run')}",
        f"  verdicts: {_verdicts_text(runs)}",
        f"  classes:  {_classes_text(runs)}",
    ]


def _verdicts_text(runs: Sequence[JudgedRun]) -> str:
    # `Counter` counts how often each value occurs.
    counts = Counter(run.judgement.verdict for run in runs)
    return _counts_text(counts, Verdict)


def _classes_text(runs: Sequence[JudgedRun]) -> str:
    counts = Counter(loss.loss for run in runs for loss in run.judgement.losses)
    return _counts_text(counts, LossClass)


def _counts_text[E: StrEnum](counts: Counter[E], order: type[E]) -> str:
    """Each non-zero count in the enum's order, such as `won 2, data_loss 1`; or `none`."""
    # `def f[E: StrEnum]` makes E a type parameter: the function works for any StrEnum.
    return ", ".join(f"{value.value} {counts[value]}" for value in order if counts[value]) or "none"


def _most_losing_lines(judged: Sequence[JudgedRun]) -> list[str]:
    """The products with the most `conflict` and `data_loss` classes, most first."""
    classes: dict[str, Counter[LossClass]] = {}
    hidden: dict[str, set[tuple[str, ProblemKind]]] = {}
    for run in judged:
        for loss in run.judgement.losses:
            if loss.loss in FEED_LOSSES:
                classes.setdefault(loss.product_id, Counter())[loss.loss] += 1
                hidden.setdefault(loss.product_id, set()).update(loss.hidden)
    title = "Losing most to data_loss and conflict:"
    if not classes:
        return [f"{title} none"]
    ranked = sorted(classes, key=lambda product_id: (-classes[product_id].total(), product_id))
    lines = [title]
    for product_id in ranked[:MOST_LOSING]:
        counts = classes[product_id]
        kinds = _counts_text(counts, LossClass)
        facts = ", ".join(f"{field} ({kind.value})" for field, kind in sorted(hidden[product_id]))
        runs = _count(counts.total(), "run")
        lines.append(f"  {product_id}: {runs} ({kinds}); hidden: {facts}")
    return lines


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


class AnswerKeyMissing(Exception):
    """The answer key can't be read, so no run can be judged. The message says how to make one."""


def read_truth(products: Iterable[Product], path: Path, packs: Mapping[str, CategoryPack]) -> Truth:
    """The true values of `products` from the answer key at `path`; raises `AnswerKeyMissing`."""
    if not path.is_file():
        raise AnswerKeyMissing(
            f"There is no answer key at {path}. Run `feedgap data generate` to make one."
        )
    try:
        return Truth.of(products, read_answer_key(path), packs)
    except AnswerKeyError as error:
        raise AnswerKeyMissing(str(error)) from None
