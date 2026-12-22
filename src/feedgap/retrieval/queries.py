"""Retrieval queries: searches with a known right answer, for measuring each search method.

A query is shaped like a mission: `text` is what a customer would type, and `requirements` states
the same need in structured form. The requirements never reach a text search; they decide which
products are relevant (see `truth.py`), and they are what the `filters` method searches with.
"""

import json
from collections.abc import Mapping
from importlib.resources import files
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from feedgap.packs.pack import CategoryPack, load_packs
from feedgap.shop.filters import Filter
from feedgap.shop.missions import duplicate_ids, requirement_problems


class QueryFileError(Exception):
    """Raised when a query file can't be used. Carries every problem found."""

    def __init__(self, path: Path, problems: tuple[str, ...]) -> None:
        lines = "\n".join(f"  - {problem}" for problem in problems)
        super().__init__(f"Query file {path.name} is invalid:\n{lines}")
        self.problems = problems


class RetrievalQuery(BaseModel):
    """One search in a category, with the requirements a relevant product meets."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    category: str = Field(min_length=1)
    text: str = Field(min_length=1)
    requirements: tuple[Filter, ...] = Field(min_length=1)


class _QueryFile(BaseModel):
    # Kept as plain dicts here, so each query is validated on its own and an error names it.
    model_config = ConfigDict(extra="forbid")

    queries: tuple[dict[str, object], ...]


def shipped_queries_path() -> Path:
    """The query file that ships inside the `feedgap` package."""
    return Path(str(files("feedgap.retrieval") / "data" / "queries.json"))


def load_queries(
    path: Path | None = None, packs: Mapping[str, CategoryPack] | None = None
) -> dict[str, RetrievalQuery]:
    """Load and check the queries in `path` (default: the shipped file), by ID in file order."""
    source = path or shipped_queries_path()
    known_packs = packs if packs is not None else load_packs()
    try:
        raw = _QueryFile.model_validate(json.loads(source.read_bytes())).queries
    except (OSError, ValueError, ValidationError) as error:  # ValueError covers malformed JSON
        raise QueryFileError(source, (str(error),)) from None
    parsed = tuple(_parse(index, item) for index, item in enumerate(raw, start=1))
    queries = tuple(query for query, _ in parsed if query is not None)
    problems = tuple(problem for _, found in parsed for problem in found)
    for query in queries:
        problems += requirement_problems(
            f"Query {query.id!r}", query.category, query.requirements, known_packs
        )
    problems += duplicate_ids("Query", (query.id for query in queries))
    if problems:
        raise QueryFileError(source, problems)
    return {query.id: query for query in queries}


def _parse(index: int, item: dict[str, object]) -> tuple[RetrievalQuery | None, tuple[str, ...]]:
    try:
        return RetrievalQuery.model_validate(item), ()
    except ValidationError as error:
        name = f"Query {item.get('id', f'#{index}')!r}"
        return None, tuple(
            f"{name}: {'.'.join(str(part) for part in detail['loc'])}: {detail['msg']}"
            for detail in error.errors()
        )
