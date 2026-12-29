"""The Fixer's two possible answers: a claim with its evidence, or "not found", and its sources.

`source` is a plain string, not an enum, because it comes from a model: the evidence check, not the
type, refuses a source that isn't one of the listing's parts, so the refusal has a readable reason
the Fixer can act on in round 2.
"""

from dataclasses import dataclass
from decimal import Decimal

SOURCES = ("title", "bullets", "description")

# Stage 8: in an image job the claim may also quote the spec image's transcript. A text job keeps
# `SOURCES`, so `image` stays an unknown source there and stage 7's results don't change.
IMAGE_SOURCE = "image"
IMAGE_JOB_SOURCES = (*SOURCES, IMAGE_SOURCE)


@dataclass(frozen=True)
class Claim:
    """A value for the job's field, with the listing part it came from and a verbatim quote."""

    value: Decimal
    unit: str
    source: str
    quote: str


@dataclass(frozen=True)
class NotFound:
    """The Fixer's answer when the listing's text doesn't state the field."""

    reason: str


Answer = Claim | NotFound
