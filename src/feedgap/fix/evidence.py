"""The evidence check: code-only rules that a Fixer's claim must pass before the Critic sees it.

Each rule catches one way a model invents evidence (design.md, decision 3):
1. quoting from memory: the quote must be in the listing part it names;

Each rule returns None when the claim passes it, or the reason it fails, written for the Fixer to
read in round 2.
"""

import re

from feedgap.catalog.product import Product
from feedgap.fix.claim import SOURCES, Claim

_SPACES = re.compile(r"\s+")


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


def _normal(text: str) -> str:
    """Lowercased, with each run of whitespace (spaces, tabs, line breaks) made one space."""
    return _SPACES.sub(" ", text).strip().lower()
