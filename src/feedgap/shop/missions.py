"""Missions: what a customer asks an AI shopper to find.

The shopper sees only `request`, the customer's own words. `requirements` states the same request in
structured form, for checking the shopper's pick and for classifying losses. The same missions are
the retrieval evals' queries: `request` is the text searched for, and `requirements` decide which
products are relevant.
"""

import json
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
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
    # Core missions are the swarm's default set: few enough to run every persona on each within a
    # free-tier day. The rest are there for retrieval evals and larger batches.
    core: bool = False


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
    # OSError: the file is missing or unreadable. ValueError: the JSON is malformed.
    except (OSError, ValueError, ValidationError) as error:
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
    problems = requirement_problems(name, mission.category, mission.requirements, packs)
    return (None if problems else mission), problems


def requirement_problems(
    name: str, category: str, requirements: Sequence[Filter], packs: Mapping[str, CategoryPack]
) -> tuple[str, ...]:
    """Why `requirements` can't apply to `category`, each prefixed with `name`: an unknown
    category, or a requirement its pack rejects. Shared by missions and retrieval queries."""
    pack = packs.get(category)
    if pack is None:
        return (f"{name}: unknown category {category!r}. Known: {', '.join(sorted(packs))}.",)
    # A conditional comprehension: keep only the requirements that have a problem.
    return tuple(
        f"{name}: {problem}"
        for requirement in requirements
        if (problem := filter_problem(requirement, pack)) is not None
    )


def duplicate_ids(kind: str, ids: Iterable[str]) -> tuple[str, ...]:
    """One problem per ID that appears more than once, such as "Mission ID 'x' appears 2 times"."""
    counts = Counter(ids)
    return tuple(
        f"{kind} ID {item_id!r} appears {count} times."
        for item_id, count in counts.items()
        if count > 1
    )


def _duplicates(missions: tuple[Mission, ...]) -> tuple[str, ...]:
    return duplicate_ids("Mission", (mission.id for mission in missions))
