"""Category packs: the fields a shopper needs for one product category, loaded from a JSON file."""

from collections import Counter
from decimal import Decimal
from importlib.resources import files
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from feedgap.packs.units import Kind, kind_of


class PackError(Exception):
    """Raised when a pack file can't be used. Carries every problem found."""

    def __init__(self, path: Path, problems: tuple[str, ...]) -> None:
        lines = "\n".join(f"  - {problem}" for problem in problems)
        super().__init__(f"Category pack {path.name} is invalid:\n{lines}")
        self.problems = problems


class FieldSpec(BaseModel):
    """One fact a shopper needs, such as a dishwasher's width in centimetres."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    kind: Kind
    unit: str
    min: Decimal
    max: Decimal
    labels: tuple[str, ...]


class CategoryPack(BaseModel):
    """The required fields of one product category."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    category: str
    description: str = ""
    fields: tuple[FieldSpec, ...]

    def field(self, name: str) -> FieldSpec:
        """The field called `name`; raises KeyError if the pack has none."""
        for spec in self.fields:
            if spec.name == name:
                return spec
        raise KeyError(f"Pack {self.category!r} has no field {name!r}.")


def shipped_packs_folder() -> Path:
    """The folder holding the packs that ship with FeedGap."""
    return Path(str(files("feedgap.packs") / "data"))


def load_packs(folder: Path | None = None) -> dict[str, CategoryPack]:
    """Load every `<category>.json` pack in `folder` (default: the shipped packs), by category."""
    paths = sorted((folder or shipped_packs_folder()).glob("*.json"))
    packs = tuple((path, load_pack(path)) for path in paths)
    for path, pack in packs:
        if pack.category != path.stem:
            raise PackError(
                path, (f"Category {pack.category!r} does not match the file name {path.name!r}.",)
            )
    return {pack.category: pack for _, pack in packs}


def load_pack(path: Path) -> CategoryPack:
    """Load and validate one pack file, reporting every problem at once."""
    try:
        pack = CategoryPack.model_validate_json(path.read_bytes())
    except ValidationError as error:
        raise PackError(path, _describe(error)) from None
    problems = pack_problems(pack)
    if problems:
        raise PackError(path, problems)
    return pack


def pack_problems(pack: CategoryPack) -> tuple[str, ...]:
    """Every rule the pack breaks, in field order; empty when the pack is valid."""
    counts = Counter(spec.name for spec in pack.fields)
    duplicates = tuple(
        f"Field {name!r} appears {count} times." for name, count in counts.items() if count > 1
    )
    return duplicates + tuple(problem for spec in pack.fields for problem in _field_problems(spec))


def _field_problems(spec: FieldSpec) -> tuple[str, ...]:
    problems: list[str] = []
    if not spec.labels:
        problems.append(f"Field {spec.name!r} has no labels.")
    if spec.min > spec.max:
        problems.append(f"Field {spec.name!r} has min {spec.min} above max {spec.max}.")
    unit_kind = kind_of(spec.unit)
    if unit_kind is None:
        problems.append(f"Field {spec.name!r} uses unknown unit {spec.unit!r}.")
    elif unit_kind is not spec.kind:
        problems.append(
            f"Field {spec.name!r} is a {spec.kind} but its unit {spec.unit!r} is a {unit_kind}."
        )
    return tuple(problems)


def _describe(error: ValidationError) -> tuple[str, ...]:
    return tuple(
        f"{'.'.join(str(part) for part in detail['loc']) or 'file'}: {detail['msg']}"
        for detail in error.errors()
    )
