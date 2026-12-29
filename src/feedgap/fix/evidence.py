"""The evidence check: code-only rules that a Fixer's claim must pass before the Critic sees it.

Each rule catches one way a model invents evidence (design.md, decision 3):
1. quoting from memory: the quote must be in the listing part it names;
2. the right sentence with the wrong number: the claimed number must be one of the quote's numbers;
3. a value that can't be this field's: the unit must be of the field's kind and the value plausible;
4. another field's number: the quote mustn't label the number as a different field (depth for
   width). Only the forms the stage 1 text parser knows are caught; an unlabelled `86 cm` is left
   to the Critic.

Each rule returns None when the claim passes it, or the reason it fails, written for the Fixer to
read in round 2. `check_claim` runs them all and keeps every reason, so one round can fix them all.

In an image job (stage 8) the claim may quote the spec image's transcript, source `image`. Rule 1
then looks for the quote within one line of the transcript; the other rules are unchanged.
"""

import re
from dataclasses import dataclass
from decimal import Decimal

from feedgap.catalog.product import Product
from feedgap.fix.claim import IMAGE_JOB_SOURCES, IMAGE_SOURCE, SOURCES, Answer, Claim, NotFound
from feedgap.fix.vision import Transcript
from feedgap.packs.pack import CategoryPack, FieldSpec
from feedgap.packs.units import convert, kind_of, plain
from feedgap.scan.text_values import find_values

_SPACES = re.compile(r"\s+")
# A whole number in the text: no digit or decimal point just before it, and the regex takes all its
# digits, so `60` is never found inside `600` or `57.5`. A letter before it is fine (`W600`).
_NUMBER = re.compile(r"(?<![\d.])\d+(?:\.\d+)?")


@dataclass(frozen=True)
class CheckResult:
    """The check's result: no reasons means the claim passed."""

    reasons: tuple[str, ...]

    @property
    def passed(self) -> bool:
        return not self.reasons


def check_claim(
    answer: Answer,
    product: Product,
    pack: CategoryPack,
    field: str,
    transcript: Transcript | None = None,
) -> CheckResult:
    """Run every rule on the Fixer's answer for `field`, keeping each failure's reason in rule
    order. A not found answer has nothing to check, so it passes. `transcript` is the image's, in
    an image job; without it, `image` is not a source."""
    if isinstance(answer, NotFound):
        return CheckResult(reasons=())
    spec = pack.field(field)
    found = (
        quote_reason(answer, product, transcript),
        number_reason(answer),
        unit_reason(answer, spec),
        other_field_reason(answer, spec, pack),
    )
    return CheckResult(reasons=tuple(reason for reason in found if reason))


def quote_reason(
    claim: Claim, product: Product, transcript: Transcript | None = None
) -> str | None:
    """Rule 1: the quote appears in its source, ignoring case and runs of whitespace.

    A bullets quote must sit within one bullet point, so joining two bullets can't make a quote.
    An image quote must sit within one line of the transcript, one table row, for the same reason.
    """
    sources = SOURCES if transcript is None else IMAGE_JOB_SOURCES
    if claim.source not in sources:
        return f"{claim.source!r} isn't a source; use {', '.join(sources[:-1])} or {sources[-1]}."
    quote = _normal(claim.quote)
    if not quote:
        return "The quote is empty."
    if claim.source == IMAGE_SOURCE and transcript is not None:
        if any(quote in _normal(line) for line in transcript.text.splitlines()):
            return None
        return f"The quote {claim.quote!r} isn't in any one line of the image's transcript."
    if claim.source == "bullets":
        if any(quote in _normal(bullet) for bullet in product.bullets):
            return None
        return f"The quote {claim.quote!r} isn't in any one bullet point."
    text = product.title if claim.source == "title" else product.description
    if quote in _normal(text):
        return None
    return f"The quote {claim.quote!r} isn't in the {claim.source}."


def number_reason(claim: Claim) -> str | None:
    """Rule 2: the claimed number is one of the quote's numbers, compared as decimals.

    Comparing `Decimal`s, not strings, makes `600.0` the same number as `600`.
    """
    numbers = {Decimal(match.group()) for match in _NUMBER.finditer(claim.quote)}
    if claim.value in numbers:
        return None
    return f"The quote doesn't state {plain(claim.value)}."


def unit_reason(claim: Claim, spec: FieldSpec) -> str | None:
    """Rule 3: the unit measures what the field measures, and the value, converted to the pack's
    unit, is inside the field's plausible range."""
    kind = kind_of(claim.unit)
    if kind is None:
        return f"{claim.unit!r} isn't a unit FeedGap knows."
    if kind is not spec.kind:
        return f"{claim.unit!r} is a {kind}, not a {spec.kind}."
    value = plain(convert(claim.value, claim.unit, spec.unit))
    if spec.min <= value <= spec.max:
        return None
    stated = f"{plain(claim.value)} {claim.unit}"
    if claim.unit != spec.unit:
        stated += f" is {value} {spec.unit},"
    else:
        stated += " is"
    return (
        f"{stated} outside the plausible {spec.name} range "
        f"{plain(spec.min)}-{plain(spec.max)} {spec.unit}."
    )


def other_field_reason(claim: Claim, spec: FieldSpec, pack: CategoryPack) -> str | None:
    """Rule 4: the quote doesn't give the claimed number to a different field of the pack.

    The parser returns each labelled value in its own field's unit, so the claim is converted to
    that unit before comparing. When the quote labels the number as this field too (`W60 x D60
    cm` for a width of 60), the claim passes.
    """
    kind = kind_of(claim.unit)
    if kind is None:
        return None
    fields = [
        stated.field
        for stated in find_values(claim.quote, pack)
        if kind_of(stated.unit) is kind
        and convert(claim.value, claim.unit, stated.unit) == stated.value
    ]
    if not fields or spec.name in fields:
        return None
    other = fields[0].replace("_", " ")
    return (
        f"The quote gives {plain(claim.value)} {claim.unit} as the {other}, not the "
        f"{spec.name.replace('_', ' ')}."
    )


def _normal(text: str) -> str:
    """Lowercased, with each run of whitespace (spaces, tabs, line breaks) made one space."""
    return _SPACES.sub(" ", text).strip().lower()
