"""Planting known problems into clean drafts, and recording each one for the answer key."""

import random
from collections.abc import Callable
from dataclasses import dataclass, replace
from decimal import Decimal
from enum import StrEnum

from feedgap.catalog.product import Attribute
from feedgap.packs.pack import CategoryPack, FieldSpec
from feedgap.packs.units import plain
from feedgap.synth.draft import DIMENSIONS, Draft, Source, frozen
from feedgap.synth.values import STEPS

_TEXT_SOURCES = (Source.TITLE, Source.BULLETS, Source.DESCRIPTION)
_CONFLICT_SHARE = Decimal("0.1")
_MIN_CONFLICT_SHARE = Decimal("0.03")


class ProblemKind(StrEnum):
    """The kinds of feed problem the generator plants."""

    MISSING_TEXT = "missing_text"
    MISSING_IMAGE = "missing_image"
    MISSING_NOWHERE = "missing_nowhere"
    WRONG_UNIT = "wrong_unit"
    CONFLICT = "conflict"


@dataclass(frozen=True)
class Problem:
    """One planted problem: what is wrong, the truth, and where the truth is stated."""

    product_id: str
    field: str
    kind: ProblemKind
    true_value: Decimal
    unit: str
    feed_value: Attribute | None
    sources: tuple[Source, ...]
    stated_values: tuple[tuple[Source, Decimal], ...] = ()


def plant(
    draft: Draft, kind: ProblemKind, pack: CategoryPack, rng: random.Random, name: str
) -> tuple[Draft, Problem]:
    """Plant one problem of `kind` in field `name` of `draft`, and record the field as planted."""
    planted, problem = _PLANTERS[kind](draft, pack.field(name), rng)
    return replace(planted, planted=(*planted.planted, name)), problem


def field_for(kind: ProblemKind, pack: CategoryPack, rng: random.Random) -> str:
    """A field the problem kind can be planted in: `wrong_unit` needs a length."""
    names = [spec.name for spec in pack.fields]
    if kind is ProblemKind.WRONG_UNIT:
        names = [name for name in names if name in DIMENSIONS]
    return rng.choice(names)


def _without(draft: Draft, name: str, sources: tuple[Source, ...]) -> dict[Source, tuple[str, ...]]:
    return {
        source: tuple(n for n in fields if not (n == name and source in sources))
        for source, fields in draft.stated_by.items()
    }


def _with(
    stated_by: dict[Source, tuple[str, ...]], source: Source, name: str, pack_order: tuple[str, ...]
) -> dict[Source, tuple[str, ...]]:
    present = set(stated_by.get(source, ())) | {name}
    return stated_by | {source: tuple(n for n in pack_order if n in present)}


def _problem(
    draft: Draft, spec: FieldSpec, kind: ProblemKind, sources: tuple[Source, ...], **extra: object
) -> Problem:
    feed_value = draft.feed.get(spec.name)
    return Problem(
        product_id=draft.product_id,
        field=spec.name,
        kind=kind,
        true_value=draft.truth[spec.name],
        unit=spec.unit,
        feed_value=None if feed_value is None or feed_value.is_empty else feed_value,
        sources=sources,
        **extra,  # type: ignore[arg-type]
    )


def _emptied(draft: Draft, spec: FieldSpec) -> dict[str, Attribute]:
    return {**draft.feed, spec.name: Attribute()}


def _missing_text(draft: Draft, spec: FieldSpec, rng: random.Random) -> tuple[Draft, Problem]:
    order = tuple(draft.truth)
    stated_by = _with(
        _without(draft, spec.name, _TEXT_SOURCES), Source.DESCRIPTION, spec.name, order
    )
    compact = draft.compact or spec.name in ("width", "depth")
    planted = replace(
        draft, feed=frozen(_emptied(draft, spec)), stated_by=frozen(stated_by), compact=compact
    )
    return planted, _problem(
        planted, spec, ProblemKind.MISSING_TEXT, (Source.DESCRIPTION, Source.IMAGE)
    )


def _missing_image(draft: Draft, spec: FieldSpec, rng: random.Random) -> tuple[Draft, Problem]:
    stated_by = _without(draft, spec.name, _TEXT_SOURCES)
    planted = replace(draft, feed=frozen(_emptied(draft, spec)), stated_by=frozen(stated_by))
    return planted, _problem(planted, spec, ProblemKind.MISSING_IMAGE, (Source.IMAGE,))


def _missing_nowhere(draft: Draft, spec: FieldSpec, rng: random.Random) -> tuple[Draft, Problem]:
    stated_by = _without(draft, spec.name, (*_TEXT_SOURCES, Source.IMAGE))
    planted = replace(draft, feed=frozen(_emptied(draft, spec)), stated_by=frozen(stated_by))
    return planted, _problem(planted, spec, ProblemKind.MISSING_NOWHERE, ())


def _wrong_unit(draft: Draft, spec: FieldSpec, rng: random.Random) -> tuple[Draft, Problem]:
    stated_by = _without(draft, spec.name, _TEXT_SOURCES)
    wrong = Attribute(value=plain(draft.truth[spec.name] * 10), unit=spec.unit)
    planted = replace(
        draft, feed=frozen({**draft.feed, spec.name: wrong}), stated_by=frozen(stated_by)
    )
    return planted, _problem(planted, spec, ProblemKind.WRONG_UNIT, (Source.IMAGE,))


def _conflict(draft: Draft, spec: FieldSpec, rng: random.Random) -> tuple[Draft, Problem]:
    order = tuple(draft.truth)
    stated_by = _without(draft, spec.name, _TEXT_SOURCES)
    stated_by = _with(
        _with(stated_by, Source.TITLE, spec.name, order), Source.BULLETS, spec.name, order
    )
    wrong_source = rng.choice((Source.TITLE, Source.BULLETS))
    true_source = Source.BULLETS if wrong_source is Source.TITLE else Source.TITLE
    true_value = draft.truth[spec.name]
    wrong_value = _other_value(spec, true_value, rng)
    planted = replace(
        draft,
        stated_by=frozen(stated_by),
        overrides=frozen({**draft.overrides, (wrong_source, spec.name): wrong_value}),
    )
    stated = {true_source: true_value, wrong_source: wrong_value}
    return planted, _problem(
        planted,
        spec,
        ProblemKind.CONFLICT,
        (true_source, Source.IMAGE),
        stated_values=tuple((source, stated[source]) for source in (Source.TITLE, Source.BULLETS)),
    )


def _other_value(spec: FieldSpec, value: Decimal, rng: random.Random) -> Decimal:
    """A plausible value about 10% (at least one step) away from `value`, on the step grid.

    Narrow ranges, such as a dishwasher's 80-90 cm height, leave less than 10% of room, so the
    gap shrinks to fit. At least 3% keeps it well clear of the conflict check's 1% tolerance.
    """
    step = STEPS[spec.kind]
    options: list[Decimal] = []
    for sign, room in ((1, spec.max - value), (-1, value - spec.min)):
        amount = (min(max(value * _CONFLICT_SHARE, step), room) // step) * step
        if amount >= value * _MIN_CONFLICT_SHARE and amount > 0:
            options.append(plain(value + sign * amount))
    if not options:
        raise ValueError(f"No plausible conflicting value for {spec.name} = {value}.")
    return rng.choice(options)


_PLANTERS: dict[ProblemKind, Callable[[Draft, FieldSpec, random.Random], tuple[Draft, Problem]]] = {
    ProblemKind.MISSING_TEXT: _missing_text,
    ProblemKind.MISSING_IMAGE: _missing_image,
    ProblemKind.MISSING_NOWHERE: _missing_nowhere,
    ProblemKind.WRONG_UNIT: _wrong_unit,
    ProblemKind.CONFLICT: _conflict,
}
