"""The proposals file: one line of JSON for each finished fix job, appended as each job ends.

It is the record of a fix run, and what the merchant's approval step (stage 11) will read: what to
change, the evidence, and how it was decided, round by round. Each call keeps the fields to slice
cost and quality by (role, prompt, model, tokens, latency), so `feedgap fix --report` needs only
this file (design.md, decision 8).

A line is written only when a job has finished, and flushed at once, so a run stopped part way
(by the daily limit, say) leaves only whole jobs. Running again skips the jobs already in the file.

Format version 2 (stage 8) adds `pass`: `text` for the text pass, `image` for the image pass,
which writes its own file. An image line also holds the image's path (never its data), the
transcript, and the reason when the job ended with no Fixer answer (no image, or nothing could be
read). A version 1 line, as stage 7 wrote it, reads as a text line.

Libraries: `pydantic` models give the line's shape. They check it when it is read back, and
`model_dump_json` writes `Decimal` values as strings, so costs and values stay exact.
"""

from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_serializer,
    model_validator,
)

from feedgap.fix.loop import CallRecord, JobResult, Round
from feedgap.packs.units import plain

FORMAT_VERSION = 2
DEFAULT_PROPOSALS = Path("data/fixes/proposals.jsonl")
# The image pass's own file, so each pass resumes, counts and reports on its own (decision 11).
DEFAULT_IMAGE_PROPOSALS = Path("data/fixes/image_proposals.jsonl")

Pass = Literal["text", "image"]

JobKey = tuple[str, str, str]


class ProposalsError(Exception):
    """Raised when the proposals file can't be read."""


class _Line(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class CallLine(_Line):
    """One Fixer or Critic call, as `CallRecord` holds it."""

    role: str
    round: int
    prompt_id: str
    model: str
    started_at: datetime
    duration_seconds: float
    input_tokens: int | None
    output_tokens: int | None
    reasoning_tokens: int | None
    cost: Decimal | None
    attempts: int
    cached: bool
    answer: dict[str, Any]

    # Written without trailing zeros or an exponent, as the run store writes costs.
    @field_serializer("cost")
    def _cost_text(self, cost: Decimal | None) -> str | None:
        return None if cost is None else str(plain(cost))


class CheckLine(_Line):
    """The evidence check's result for a round."""

    passed: bool
    reasons: tuple[str, ...]


class VerdictLine(_Line):
    """The Critic's verdict for a round."""

    accept: bool
    reason: str


class RoundLine(_Line):
    """One round: its calls, the check's result and the verdict, each None if it didn't run."""

    number: int
    check: CheckLine | None
    verdict: VerdictLine | None
    calls: tuple[CallLine, ...]


class ProposalLine(_Line):
    """One finished job. `value`, `unit`, `source` and `quote` are set only when `proposed`."""

    # `populate_by_name` lets code build a line with `pass_=...`; the file uses the alias `pass`.
    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    format_version: Literal[1, 2] = FORMAT_VERSION
    # `pass` is a Python keyword, so the attribute is `pass_`; the aliases are its name in the file
    # (read and written), while code builds a line with `pass_=...`.
    pass_: Pass = Field(default="text", validation_alias="pass", serialization_alias="pass")
    merchant_id: str
    product_id: str
    field: str
    gap_kind: str
    outcome: str
    run_id: str
    trace_id: str | None
    value: Decimal | None
    unit: str | None
    source: str | None
    quote: str | None
    error: str | None
    rounds: tuple[RoundLine, ...]
    image: str | None = None
    transcript: str | None = None
    reason: str | None = None

    @model_validator(mode="after")
    def _version_1_is_text(self) -> "ProposalLine":
        if self.format_version == 1 and self.pass_ != "text":
            raise ValueError("a version 1 line is from the text pass")
        return self

    @field_serializer("value")
    def _value_text(self, value: Decimal | None) -> str | None:
        return None if value is None else str(plain(value))

    @property
    def key(self) -> JobKey:
        """What a job is matched on when a run resumes."""
        return (self.merchant_id, self.product_id, self.field)


def proposal_line(result: JobResult) -> ProposalLine:
    """The line for a finished job."""
    claim = result.claim
    job = result.job
    return ProposalLine(
        pass_="image" if result.image_job else "text",
        merchant_id=job.merchant_id,
        product_id=job.product_id,
        field=job.field,
        gap_kind=job.gap_kind.value,
        outcome=result.outcome.value,
        run_id=result.run_id,
        trace_id=result.trace_id,
        value=claim.value if claim else None,
        unit=claim.unit if claim else None,
        source=claim.source if claim else None,
        quote=claim.quote if claim else None,
        error=result.error,
        rounds=tuple(_round_line(each) for each in result.rounds),
        image=result.image,
        transcript=result.transcript,
        reason=result.reason,
    )


def append_result(path: Path, result: JobResult) -> None:
    """Append the job's line to the file, creating it and its folder if needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(proposal_line(result).model_dump_json(by_alias=True) + "\n")
        file.flush()


def read_proposals(path: Path) -> tuple[ProposalLine, ...]:
    """Every line of the file, in order; none when the file doesn't exist yet."""
    if not path.exists():
        return ()
    lines: list[ProposalLine] = []
    text = path.read_text(encoding="utf-8")
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            lines.append(ProposalLine.model_validate_json(line))
        except ValidationError as error:
            raise ProposalsError(
                f"{path.name} line {number} can't be read: {error.error_count()} problem(s), "
                f"first: {error.errors()[0]['msg']}."
            ) from error
    return tuple(lines)


def done_jobs(lines: Iterable[ProposalLine]) -> set[JobKey]:
    """The jobs already in the file, by merchant, product and field."""
    return {line.key for line in lines}


def _round_line(each: Round) -> RoundLine:
    check = each.check
    verdict = each.verdict
    return RoundLine(
        number=each.number,
        check=CheckLine(passed=check.passed, reasons=check.reasons) if check else None,
        verdict=VerdictLine(accept=verdict.accept, reason=verdict.reason) if verdict else None,
        calls=tuple(_call_line(call) for call in each.calls),
    )


def _call_line(call: CallRecord) -> CallLine:
    return CallLine(
        role=call.role,
        round=call.round,
        prompt_id=call.prompt_id,
        model=call.model,
        started_at=call.started_at,
        duration_seconds=call.duration_seconds,
        input_tokens=call.input_tokens,
        output_tokens=call.output_tokens,
        reasoning_tokens=call.reasoning_tokens,
        cost=call.cost,
        attempts=call.attempts,
        cached=call.cached,
        answer=call.answer,
    )
