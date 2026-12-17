"""The answer key: every planted problem with its truth. The golden set for later stages."""

import json
from pathlib import Path
from typing import Any

from feedgap.catalog.product import Attribute
from feedgap.synth.generate import Catalog
from feedgap.synth.plant import Problem
from feedgap.synth.values import number_text

FORMAT_VERSION = 1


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
