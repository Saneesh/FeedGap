"""Descriptive sentences for generated listings, chosen from a product's true values.

Real listings describe products in words ("whisper-quiet", "fits narrow kitchens"), not only in
numbers, and text search depends on those words. Each field has a few sentences for a **low** value
(the bottom third of the pack's range) and a **high** one (the top third), and only where a shop
would say it: a quiet dishwasher is praised, a loud one isn't called loud.

No sentence contains a digit, so none states a value: the gap scan, the conflict check and the
answer key see exactly what they saw before. A field with a planted problem gets no sentence, so the
text never hints at a value the feed hides.
"""

import zlib
from collections.abc import Mapping
from decimal import Decimal

from feedgap.packs.pack import FieldSpec

# category -> field -> band ("low" or "high") -> the sentences to pick from.
PHRASES: Mapping[str, Mapping[str, Mapping[str, tuple[str, ...]]]] = {
    "dishwasher": {
        "width": {
            "low": (
                "A slimline design for narrow kitchens.",
                "Slim enough for a tight gap beside the sink.",
                "A compact width that suits small kitchens.",
            ),
            "high": (
                "A full-size width with a roomy interior.",
                "A full-width model for big loads.",
            ),
        },
        "depth": {
            "low": ("A shallow body that sits flush with the worktop.",),
        },
        "place_settings": {
            "low": (
                "Right-sized for couples and small households.",
                "Just enough room for one or two people.",
            ),
            "high": (
                "Holds the dishes from a big family dinner.",
                "Plenty of room for large households.",
            ),
        },
        "noise": {
            "low": (
                "Whisper-quiet, so you can talk over it.",
                "Runs quietly in an open-plan kitchen.",
                "Silent enough to run overnight.",
            ),
        },
    },
    "refrigerator": {
        "width": {
            "low": (
                "A narrow fridge for tight kitchen spaces.",
                "A slim design that fits between cabinets.",
            ),
            "high": ("An extra-wide, American-style fridge.",),
        },
        "height": {
            "low": (
                "Under-counter height, ideal for an alcove.",
                "A compact, low fridge that fits beneath a worktop.",
            ),
            "high": ("A tall, full-height fridge freezer.",),
        },
        "depth": {
            "low": ("A shallow body that lines up with kitchen units.",),
        },
        "total_capacity": {
            "low": ("A compact fridge for one or two people.",),
            "high": (
                "A huge capacity for the weekly family shop.",
                "Generous storage for big households.",
            ),
        },
        "noise": {
            "low": (
                "Whisper-quiet for open-plan living.",
                "Barely audible, even at night.",
            ),
        },
    },
    "washing_machine": {
        "depth": {
            "low": (
                "A shallow body for tight utility rooms.",
                "A slim depth that fits small spaces.",
            ),
        },
        "capacity": {
            "low": ("A compact drum for one or two people.",),
            "high": (
                "A big drum for bulky duvets and large family loads.",
                "A large capacity for big households.",
            ),
        },
        "spin_speed": {
            "low": ("A gentle spin for delicate fabrics.",),
            "high": (
                "A fast spin that leaves clothes nearly dry.",
                "A powerful high-speed spin for quicker drying.",
            ),
        },
    },
}


def band(spec: FieldSpec, value: Decimal) -> str | None:
    """`low` for the bottom third of the field's range, `high` for the top third, else None."""
    third = (spec.max - spec.min) / 3
    if value <= spec.min + third:
        return "low"
    if value >= spec.max - third:
        return "high"
    return None


def phrase(category: str, spec: FieldSpec, value: Decimal, product_id: str) -> str | None:
    """The sentence a product gets for one field's true value, or None.

    The pick uses a checksum of the product ID and field (`zlib.crc32`), not the generator's random
    numbers, so the same product always gets the same sentence and adding sentences changes no
    other generated value.
    """
    which = band(spec, value)
    options = PHRASES.get(category, {}).get(spec.name, {}).get(which or "", ())
    if not options:
        return None
    return options[zlib.crc32(f"{product_id}:{spec.name}".encode()) % len(options)]
