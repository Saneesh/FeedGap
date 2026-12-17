"""Missions: what a customer asks an AI shopper to find.

The shopper sees only `request`, the customer's own words. `requirements` states the same request in
structured form, for checking the shopper's pick now and for classifying losses in stage 5.
"""

import json
from collections import Counter
from collections.abc import Mapping
from importlib.resources import files
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from feedgap.packs.pack import CategoryPack, load_packs
from feedgap.shop.filters import Filter, filter_problem


class MissionError(Exception):
    """Raised when a missions file can't be used. Carries every problem found."""

    def __init__(self, path: Path, problems: tuple[str, ...]) -> None:
        lines = "\n".join(f"  - {problem}" for problem in problems)
        super().__init__(f"Missions file {path.name} is invalid:\n{lines}")
        self.problems = problems


class Mission(BaseModel):
    """One customer request, in a category, with its requirements."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    category: str = Field(min_length=1)
    request: str = Field(min_length=1)
    requirements: tuple[Filter, ...] = Field(min_length=1)


class _MissionsFile(BaseModel):
    # Each mission is kept as a plain dict here and validated on its own, so an error can name
    # the mission it belongs to.
    model_config = ConfigDict(extra="forbid")

    missions: tuple[dict[str, object], ...]


def shipped_missions_path() -> Path:
    """The missions file that ships inside the `feedgap` package."""
    return Path(str(files("feedgap.shop") / "data" / "missions.json"))


def load_missions(
    path: Path | None = None, packs: Mapping[str, CategoryPack] | None = None
) -> dict[str, Mission]:
    """Load and check the missions in `path` (default: the shipped file), by ID in file order."""
    source = path or shipped_missions_path()
    known_packs = packs if packs is not None else load_packs()
    try:
        raw = _MissionsFile.model_validate(json.loads(source.read_bytes())).missions
    except (ValueError, ValidationError) as error:  # ValueError covers malformed JSON
        raise MissionError(source, (str(error),)) from None
    checked = tuple(_check(index, item, known_packs) for index, item in enumerate(raw, start=1))
    problems = tuple(problem for _, found in checked for problem in found)
    missions = tuple(mission for mission, _ in checked if mission is not None)
    problems += _duplicates(missions)
    if problems:
        raise MissionError(source, problems)
    return {mission.id: mission for mission in missions}


def _check(
    index: int, item: dict[str, object], packs: Mapping[str, CategoryPack]
) -> tuple[Mission | None, tuple[str, ...]]:
    name = f"Mission {item.get('id', f'#{index}')!r}"
    try:
        mission = Mission.model_validate(item)
    except ValidationError as error:
        return None, tuple(
            f"{name}: {'.'.join(str(part) for part in detail['loc'])}: {detail['msg']}"
            for detail in error.errors()
        )
    pack = packs.get(mission.category)
    if pack is None:
        return None, (
            f"{name}: unknown category {mission.category!r}. Known: {', '.join(sorted(packs))}.",
        )
    # A conditional comprehension: keep only the requirements that have a problem.
    problems = tuple(
        f"{name}: {problem}"
        for requirement in mission.requirements
        if (problem := filter_problem(requirement, pack)) is not None
    )
    return (None if problems else mission), problems


def _duplicates(missions: tuple[Mission, ...]) -> tuple[str, ...]:
    counts = Counter(mission.id for mission in missions)
    return tuple(
        f"Mission ID {mission_id!r} appears {count} times."
        for mission_id, count in counts.items()
        if count > 1
    )
