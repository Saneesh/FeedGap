"""The evidence check: code-only rules that a Fixer's claim must pass before the Critic sees it.

Each rule catches one way a model invents evidence (design.md, decision 3):
1. quoting from memory: the quote must be in the listing part it names;
2. the right sentence with the wrong number: the claimed number must be one of the quote's numbers;

Each rule returns None when the claim passes it, or the reason it fails, written for the Fixer to
read in round 2.
"""

import re
from decimal import Decimal

from feedgap.catalog.product import Product
from feedgap.fix.claim import SOURCES, Claim
from feedgap.packs.units import plain

_SPACES = re.compile(r"\s+")
# A whole number in the text: no digit or decimal point just before it, and the regex takes all its
# digits, so `60` is never found inside `600` or `57.5`. A letter before it is fine (`W600`).
_NUMBER = re.compile(r"(?<![\d.])\d+(?:\.\d+)?")


def quote_reason(claim: Claim, product: Product) -> str | None:
    """Rule 1: the quote appears in its source, ignoring case and runs of whitespace.

    A bullets quote must sit within one bullet point, so joining two bullets can't make a quote.
    """
    if claim.source not in SOURCES:
        return f"{claim.source!r} isn't a source; use {', '.join(SOURCES[:-1])} or {SOURCES[-1]}."
    quote = _normal(claim.quote)
    if not quote:
        return "The quote is empty."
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


def _normal(text: str) -> str:
    """Lowercased, with each run of whitespace (spaces, tabs, line breaks) made one space."""
    return _SPACES.sub(" ", text).strip().lower()
