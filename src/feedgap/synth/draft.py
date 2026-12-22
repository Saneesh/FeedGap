"""A product before rendering: its true values and which source states which field.

Planting a problem changes a draft; rendering turns a draft into a product, so the listing text
always says exactly what the draft plans.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from types import MappingProxyType

from feedgap.catalog.product import Attribute, Product
from feedgap.packs.pack import CategoryPack
from feedgap.synth.phrases import phrase
from feedgap.synth.values import number_text, quantity_text

DIMENSIONS = ("width", "height", "depth")
_COMPACT_LETTERS = {"width": "W", "height": "H", "depth": "D"}
_FEATURES = {
    "washing_machine": ("Quick wash programme", "Delay start"),
    "refrigerator": ("Frost free", "Reversible door"),
    "dishwasher": ("Half load option", "Child lock"),
}


class Source(StrEnum):
    """Where a listing can state a value."""

    TITLE = "title"
    BULLETS = "bullets"
    DESCRIPTION = "description"
    IMAGE = "image"


def frozen[K, V](mapping: Mapping[K, V]) -> Mapping[K, V]:
    """A read-only copy of `mapping`."""
    return MappingProxyType(dict(mapping))


@dataclass(frozen=True)
class Draft:
    """Everything needed to render one product, plus the truth behind it."""

    product_id: str
    category: str
    name: str
    truth: Mapping[str, Decimal]
    feed: Mapping[str, Attribute]
    stated_by: Mapping[Source, tuple[str, ...]]
    compact: bool = False
    overrides: Mapping[tuple[Source, str], Decimal] = field(default_factory=lambda: frozen({}))
    # The fields a problem was planted in. They get no descriptive sentence (see `phrases.py`).
    planted: tuple[str, ...] = ()

    def states(self, source: Source) -> tuple[str, ...]:
        """The fields `source` states, in pack order."""
        return self.stated_by.get(source, ())

    def stated_value(self, source: Source, name: str) -> Decimal:
        """The value `source` states for field `name`: the truth unless planted otherwise."""
        return self.overrides.get((source, name), self.truth[name])


def render(draft: Draft, pack: CategoryPack) -> Product:
    """The product a draft describes."""
    return Product(
        product_id=draft.product_id,
        category=draft.category,
        title=_title(draft, pack),
        description=_description(draft, pack),
        bullets=_bullets(draft, pack),
        images=(f"images/{draft.product_id}.png",),
        attributes=draft.feed,
    )


def _labelled(draft: Draft, pack: CategoryPack, source: Source, name: str, colon: bool) -> str:
    spec = pack.field(name)
    separator = ": " if colon else " "
    return f"{spec.labels[0]}{separator}{quantity_text(spec, draft.stated_value(source, name))}"


def _title(draft: Draft, pack: CategoryPack) -> str:
    stated = [
        _labelled(draft, pack, Source.TITLE, name, False) for name in draft.states(Source.TITLE)
    ]
    return ", ".join([draft.name, *stated])


def _bullets(draft: Draft, pack: CategoryPack) -> tuple[str, ...]:
    stated = [_labelled(draft, pack, Source.BULLETS, n, True) for n in draft.states(Source.BULLETS)]
    return (*stated, *_FEATURES.get(draft.category, ()))


def _description(draft: Draft, pack: CategoryPack) -> str:
    names = draft.states(Source.DESCRIPTION)
    dimensions = [name for name in names if name in DIMENSIONS]
    others = [name for name in names if name not in DIMENSIONS]
    sentences = [f"The {draft.name} is built for everyday use.", *_descriptive(draft, pack)]
    if dimensions and draft.compact:
        parts = "×".join(_compact_part(draft, name) for name in dimensions)
        sentences.append(f"It fits a {parts}mm space.")
    elif dimensions:
        stated = [_labelled(draft, pack, Source.DESCRIPTION, n, False) for n in dimensions]
        sentences.append(f"Dimensions: {', '.join(stated)}.")
    sentences += [f"{_labelled(draft, pack, Source.DESCRIPTION, n, False)}." for n in others]
    return " ".join(sentences)


def _descriptive(draft: Draft, pack: CategoryPack) -> list[str]:
    """One sentence for each unplanted field whose true value is low or high, in pack order."""
    sentences = (
        phrase(draft.category, spec, draft.truth[spec.name], draft.product_id)
        for spec in pack.fields
        if spec.name not in draft.planted
    )
    return [sentence for sentence in sentences if sentence is not None]


def _compact_part(draft: Draft, name: str) -> str:
    millimetres = draft.stated_value(Source.DESCRIPTION, name) * 10
    return f"{_COMPACT_LETTERS[name]}{number_text(millimetres)}"
