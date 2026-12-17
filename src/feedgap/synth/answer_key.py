"""The answer key: every planted problem with its truth. The golden set for later stages."""

import json
from pathlib import Path
from typing import Any, cast

from pydantic import BaseModel, ConfigDict, ValidationError

from feedgap.catalog.product import Attribute
from feedgap.synth.generate import Catalog
from feedgap.synth.plant import Problem, ProblemKind
from feedgap.synth.values import number_text

FORMAT_VERSION = 1


class AnswerKeyError(Exception):
    """Raised when an answer-key file can't be read."""


class KeyEntry(BaseModel):
    """One planted problem as the answer-key file records it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    product_id: str
    field: str
    kind: ProblemKind
    true_value: str
    unit: str
    feed_value: dict[str, str | None] | None
    sources: tuple[str, ...]
    stated_values: dict[str, str]


class AnswerKey(BaseModel):
    """A read answer key."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    format_version: int
    seed: int
    product_count: int
    problems: tuple[KeyEntry, ...]

    @property
    def entries(self) -> tuple[KeyEntry, ...]:
        """The planted problems."""
        return self.problems


def read_answer_key(path: Path) -> AnswerKey:
    """Read an answer key, refusing any format version but this one."""
    try:
        raw: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise AnswerKeyError(f"Can't read answer key {path.name}: {error}") from None
    version = cast(dict[str, object], raw).get("format_version") if isinstance(raw, dict) else None
    if version != FORMAT_VERSION:
        raise AnswerKeyError(
            f"Answer key {path.name} has format_version {version!r}; "
            f"this FeedGap reads version {FORMAT_VERSION}."
        )
    try:
        return AnswerKey.model_validate(raw)
    except ValidationError as error:
        raise AnswerKeyError(f"Answer key {path.name} is invalid: {error}") from None


def write_answer_key(catalog: Catalog, path: Path) -> None:
    """Write the catalog's answer key to `path` as UTF-8 JSON."""
    path.write_text(answer_key_text(catalog), encoding="utf-8", newline="\n")


def answer_key_text(catalog: Catalog) -> str:
    """The answer key as JSON text, with problems sorted by product ID."""
    key = {
        "format_version": FORMAT_VERSION,
        "seed": catalog.seed,
        "product_count": catalog.count,
        "problems": [_entry(problem) for problem in sorted(catalog.problems, key=_order)],
    }
    return json.dumps(key, ensure_ascii=False, indent=2) + "\n"


def _order(problem: Problem) -> tuple[str, str]:
    return (problem.product_id, problem.field)


def _entry(problem: Problem) -> dict[str, Any]:
    return {
        "product_id": problem.product_id,
        "field": problem.field,
        "kind": problem.kind.value,
        "true_value": number_text(problem.true_value),
        "unit": problem.unit,
        "feed_value": _feed_value(problem.feed_value),
        "sources": [source.value for source in problem.sources],
        "stated_values": {
            source.value: number_text(value) for source, value in problem.stated_values
        },
    }


def _feed_value(attribute: Attribute | None) -> dict[str, str | None] | None:
    if attribute is None or attribute.value is None:
        return None
    return {"value": number_text(attribute.value), "unit": attribute.unit}
