"""Generating a reproducible catalog from a seed."""

import random
from collections.abc import Mapping
from dataclasses import dataclass

from feedgap.catalog.product import Attribute, Product
from feedgap.packs.pack import CategoryPack, load_packs
from feedgap.synth.draft import DIMENSIONS, Draft, Source, frozen, render
from feedgap.synth.values import draw

_PREFIXES = {"washing_machine": "WM", "refrigerator": "RF", "dishwasher": "DW"}
_NOUNS = {
    "washing_machine": "Washing Machine",
    "refrigerator": "Fridge Freezer",
    "dishwasher": "Dishwasher",
}
_BRANDS = ("Nordvik", "Alvera", "Kestrel", "Brightwell", "Sorrento", "Halden")
_SERIES = ("Calm", "Pure", "Eco", "Prime", "Studio", "Compact")
_COMPACT_SHARE = 1 / 3


@dataclass(frozen=True)
class Catalog:
    """A generated catalog: its products and the drafts they were rendered from."""

    seed: int
    count: int
    drafts: tuple[Draft, ...]
    products: tuple[Product, ...]


def generate_clean_catalog(
    seed: int, count: int, packs: Mapping[str, CategoryPack] | None = None
) -> Catalog:
    """A catalog of `count` products with no planted problems."""
    if count < 1:
        raise ValueError(f"The product count must be at least 1, got {count}.")
    packs = packs if packs is not None else load_packs()
    rng = random.Random(seed)
    categories = sorted(packs)
    drafts = tuple(
        clean_draft(index, packs[categories[index % len(categories)]], rng)
        for index in range(count)
    )
    return catalog_from(seed, count, drafts, packs)


def catalog_from(
    seed: int, count: int, drafts: tuple[Draft, ...], packs: Mapping[str, CategoryPack]
) -> Catalog:
    """Render `drafts` into a catalog."""
    products = tuple(render(draft, packs[draft.category]) for draft in drafts)
    return Catalog(seed=seed, count=count, drafts=drafts, products=products)


def clean_draft(index: int, pack: CategoryPack, rng: random.Random) -> Draft:
    """A product whose every field is filled, and whose text states only true values."""
    truth = {spec.name: draw(spec, rng) for spec in pack.fields}
    names = tuple(spec.name for spec in pack.fields)
    return Draft(
        product_id=f"{_PREFIXES.get(pack.category, 'XX')}-{index + 1:03d}",
        category=pack.category,
        name=_product_name(pack.category, rng),
        truth=frozen(truth),
        feed=frozen(
            {spec.name: Attribute(value=truth[spec.name], unit=spec.unit) for spec in pack.fields}
        ),
        stated_by=frozen(
            {
                Source.DESCRIPTION: tuple(name for name in names if name in DIMENSIONS),
                Source.BULLETS: tuple(name for name in names if name not in DIMENSIONS),
                Source.IMAGE: names,
            }
        ),
        compact=rng.random() < _COMPACT_SHARE,
    )


def _product_name(category: str, rng: random.Random) -> str:
    """A brand, a series and a noun: `Nordvik Calm Dishwasher`. Never any digits."""
    return f"{rng.choice(_BRANDS)} {rng.choice(_SERIES)} {_NOUNS.get(category, 'Appliance')}"
