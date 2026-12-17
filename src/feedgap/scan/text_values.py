"""Finding the values a listing's text states for a pack's fields.

Three forms count: a field label with a number and a unit (`Height: 85 cm`), compact dimensions
(`W600×D650mm`), and a labelled triple (`(W×H×D): 60 x 85 x 60 cm`). A number with no label, such
as `86 cm`, is ignored on purpose: deciding which field it belongs to is the Fixer's job.
"""

import re
from dataclasses import dataclass
from decimal import Decimal

from feedgap.packs.pack import CategoryPack, FieldSpec
from feedgap.packs.units import Kind, convert, kind_of, known_units, plain

_NUMBER = r"\d+(?:\.\d+)?"
_UNIT = "(?:" + "|".join(re.escape(unit) for unit in known_units()) + r")(?!\w)"
_TIMES = r"\s*[×x]\s*"
_LETTERS = {"W": "width", "H": "height", "D": "depth"}
_COMPACT_PART = rf"[WHD]\s?{_NUMBER}"
_COMPACT = re.compile(
    rf"(?<!\w)(?P<parts>{_COMPACT_PART}(?:{_TIMES}{_COMPACT_PART})*)\s*(?P<unit>{_UNIT})"
)
_TRIPLE = re.compile(
    rf"(?<!\w)W{_TIMES}H{_TIMES}D\)?\s*:?\s*"
    rf"(?P<w>{_NUMBER}){_TIMES}(?P<h>{_NUMBER}){_TIMES}(?P<d>{_NUMBER})\s*(?P<unit>{_UNIT})"
)


@dataclass(frozen=True)
class TextValue:
    """A value the text states for a field, converted to the pack's unit."""

    field: str
    value: Decimal
    unit: str
    text: str
    start: int


def find_values(text: str, pack: CategoryPack) -> tuple[TextValue, ...]:
    """Every value `text` states for the pack's fields, in text order, each (field, value) once."""
    found = sorted(
        [*_labelled(text, pack), *_compact(text, pack), *_triples(text, pack)],
        key=lambda value: (value.start, value.field),
    )
    seen: set[tuple[str, Decimal]] = set()
    unique: list[TextValue] = []
    for value in found:
        if (value.field, value.value) not in seen:
            seen.add((value.field, value.value))
            unique.append(value)
    return tuple(unique)


def _labelled(text: str, pack: CategoryPack) -> list[TextValue]:
    values: list[TextValue] = []
    for spec in pack.fields:
        unit = f"(?P<unit>{_UNIT})" + ("?" if spec.kind is Kind.COUNT else "")
        for label in spec.labels:
            name = re.escape(label) if len(label) == 1 else f"(?i:{re.escape(label)})"
            pattern = rf"(?<!\w){name}\s*:?\s*(?P<number>{_NUMBER})\s*{unit}"
            for match in re.finditer(pattern, text):
                value = _value(spec, match.group("number"), match.group("unit"), match)
                if value:
                    values.append(value)
    return values


def _compact(text: str, pack: CategoryPack) -> list[TextValue]:
    values: list[TextValue] = []
    for match in _COMPACT.finditer(text):
        for part in re.finditer(
            rf"(?P<letter>[WHD])\s?(?P<number>{_NUMBER})", match.group("parts")
        ):
            spec = _dimension(pack, _LETTERS[part.group("letter")])
            value = spec and _value(spec, part.group("number"), match.group("unit"), match)
            if value:
                values.append(value)
    return values


def _triples(text: str, pack: CategoryPack) -> list[TextValue]:
    values: list[TextValue] = []
    for match in _TRIPLE.finditer(text):
        for group, name in (("w", "width"), ("h", "height"), ("d", "depth")):
            spec = _dimension(pack, name)
            value = spec and _value(spec, match.group(group), match.group("unit"), match)
            if value:
                values.append(value)
    return values


def _dimension(pack: CategoryPack, name: str) -> FieldSpec | None:
    return next((spec for spec in pack.fields if spec.name == name), None)


def _value(
    spec: FieldSpec, number: str, unit: str | None, match: re.Match[str]
) -> TextValue | None:
    """The stated value in the pack's unit, or None when its unit is of another kind."""
    unit = unit or spec.unit
    if kind_of(unit) is not spec.kind:
        return None
    return TextValue(
        field=spec.name,
        value=plain(convert(Decimal(number), unit, spec.unit)),
        unit=spec.unit,
        text=match.group(0),
        start=match.start(),
    )
