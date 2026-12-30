"""Reports on a fix run, from the proposals file: the answer-key comparison and the cost report.

The answer key (stage 1) knows each planted problem's true value and where it is stated. On text
alone, only a value the title, bullets or description states can honestly be proposed. A proposal
for any other is a hallucination that got past the evidence check and the Critic, even when its
number happens to be right (design.md, decision 11). These are counts, not a bar: stage 9 turns
them into rates and sets one.

In the image pass (stage 8) the spec image is a source too, so a value the key says the image
states counts as stated there. A value stated nowhere (`missing_nowhere`) is never right to propose.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from decimal import Decimal

from feedgap.fix.loop import Outcome
from feedgap.fix.proposals import CallLine, ProposalLine
from feedgap.packs.units import UnitError, convert, plain
from feedgap.pricing.cost import decimal_text, total_cost
from feedgap.synth.answer_key import AnswerKey, KeyEntry

TEXT_SOURCES = ("title", "bullets", "description")
# What the image pass can read: the listing's text and the spec image.
IMAGE_PASS_SOURCES = (*TEXT_SOURCES, "image")
_REFUSED = ("not_found", "rejected")


@dataclass(frozen=True)
class KeyComparison:
    """How each job compares with the answer key. `not_judged` counts jobs that ended `error`."""

    right: int
    wrong: int
    missed: int
    right_not_found: int
    unkeyed: int
    not_judged: int
    wrong_lines: tuple[str, ...]


def compare_with_key(lines: Iterable[ProposalLine], key: AnswerKey) -> KeyComparison:
    """Count each job as right, wrong, missed, right not found, unkeyed or not judged."""
    entries = {(entry.product_id, entry.field): entry for entry in key.entries}
    counts = {"right": 0, "wrong": 0, "missed": 0, "right_not_found": 0, "unkeyed": 0}
    not_judged = 0
    wrong: list[str] = []
    for line in lines:
        entry = entries.get((line.product_id, line.field))
        if line.outcome == "error":
            not_judged += 1
        elif entry is None:
            counts["unkeyed"] += 1
        elif line.outcome == "proposed":
            problem = _proposal_problem(line, entry)
            if problem is None:
                counts["right"] += 1
            else:
                counts["wrong"] += 1
                wrong.append(f"{line.product_id} {line.field}: {problem}")
        elif line.outcome in _REFUSED:
            counts["missed" if _stated(entry, line) else "right_not_found"] += 1
    return KeyComparison(**counts, not_judged=not_judged, wrong_lines=tuple(wrong))


def key_lines(result: KeyComparison) -> list[str]:
    """The comparison as summary lines, with each wrong proposal listed."""
    lines = [
        f"Answer key: right {result.right}, wrong {result.wrong}, missed {result.missed}, "
        f"right not found {result.right_not_found}, unkeyed {result.unkeyed}, "
        f"not judged {result.not_judged}"
    ]
    if result.wrong_lines:
        lines += ["Wrong:", *(f"  {text}" for text in result.wrong_lines)]
    return lines


def _proposal_problem(line: ProposalLine, entry: KeyEntry) -> str | None:
    """Why a proposal is wrong, or None when it is the true value and the text states it."""
    proposed = f"proposed {plain(line.value or Decimal(0))} {line.unit}"
    if not _stated(entry, line):
        where = ", ".join(entry.sources) or "nowhere"
        readable = "the image pass's sources don't" if line.pass_ == "image" else "the text doesn't"
        return f"{proposed}, but {readable} state it (it is in: {where})"
    try:
        value = convert(line.value or Decimal(0), line.unit or "", entry.unit)
    except UnitError:
        value = None
    if value is None or plain(value) != plain(Decimal(entry.true_value)):
        return f"{proposed}, true {entry.true_value} {entry.unit}"
    return None


def _stated(entry: KeyEntry, line: ProposalLine) -> bool:
    """Whether the line's pass could read the value: the text, plus the image in the image pass."""
    readable = IMAGE_PASS_SOURCES if line.pass_ == "image" else TEXT_SOURCES
    return any(source in readable for source in entry.sources)


def cost_report(lines: Iterable[ProposalLine]) -> list[str]:
    """The outcomes (per pass too, when there are image jobs), and the calls, tokens and cost by
    role, by prompt and by gap kind.

    It reads only the proposals file, so it answers "what did the Critic cost?" or "which gaps
    are expensive?" after a run, with no model call.
    """
    jobs = tuple(lines)
    calls = [(job, call) for job in jobs for each in job.rounds for call in each.calls]
    report = [f"Jobs:     {len(jobs)}", f"Outcomes: {_outcomes(jobs)}"]
    # A file with image jobs (stage 8) also gives each pass's outcomes; a text-only file's report
    # is as stage 7 printed it.
    if any(job.pass_ == "image" for job in jobs):
        for name in ("text", "image"):
            of_pass = [job for job in jobs if job.pass_ == name]
            if of_pass:
                report.append(f"  {name:<8}{_outcomes(of_pass)}")
    report.append("")
    groups: tuple[tuple[str, Callable[[ProposalLine, CallLine], str]], ...] = (
        ("By role", lambda job, call: call.role),
        ("By prompt", lambda job, call: call.prompt_id),
        ("By gap kind", lambda job, call: job.gap_kind),
    )
    for index, (title, key_of) in enumerate(groups):
        header = f"{title:<14}calls  input  output  reasoning  cost" if index == 0 else title
        report.append(header)
        grouped: dict[str, list[CallLine]] = {}
        for job, call in calls:
            grouped.setdefault(key_of(job, call), []).append(call)
        report += [_row(f"  {name}", grouped[name]) for name in sorted(grouped)]
    report.append(_row("Total", [call for _, call in calls]))
    return report


def _outcomes(jobs: Iterable[ProposalLine]) -> str:
    """Each outcome with its count, every outcome listed even at 0."""
    counts = {outcome.value: 0 for outcome in Outcome}
    for job in jobs:
        counts[job.outcome] = counts.get(job.outcome, 0) + 1
    return ", ".join(f"{name} {count}" for name, count in counts.items())


def _row(label: str, calls: list[CallLine]) -> str:
    cost = total_cost(call.cost for call in calls)
    return (
        f"{label:<14}{len(calls):>5}  {_sum(c.input_tokens for c in calls):>5}  "
        f"{_sum(c.output_tokens for c in calls):>6}  "
        f"{_sum(c.reasoning_tokens for c in calls):>9}  "
        f"{'$' + decimal_text(cost) if cost is not None else 'unknown'}"
    )


def _sum(counts: Iterable[int | None]) -> str:
    """The total, or a dash when any count wasn't reported: a partial sum would mislead."""
    known = list(counts)
    if not known or any(count is None for count in known):
        return "-"
    return str(sum(count for count in known if count is not None))
