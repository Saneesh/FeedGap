"""Tests for loading retrieval query files."""

import json
from pathlib import Path
from typing import Any

import pytest

from feedgap.retrieval.queries import QueryFileError, load_queries


def _query(query_id: str, **changes: Any) -> dict[str, Any]:
    query: dict[str, Any] = {
        "id": query_id,
        "category": "dishwasher",
        "text": "a narrow dishwasher for a small kitchen",
        "requirements": [{"field": "width", "operator": "max", "value": 45, "unit": "cm"}],
    }
    return query | changes


def _write(tmp_path: Path, *queries: dict[str, Any]) -> Path:
    path = tmp_path / "queries.json"
    path.write_text(json.dumps({"queries": list(queries)}), encoding="utf-8")
    return path


def test_valid_file_loads_by_id_in_file_order(tmp_path: Path) -> None:
    path = _write(tmp_path, _query("narrow"), _query("quiet", text="a quiet dishwasher"))

    queries = load_queries(path)

    assert list(queries) == ["narrow", "quiet"]
    assert queries["quiet"].text == "a quiet dishwasher"
    assert queries["narrow"].requirements[0].field == "width"


def test_duplicate_id_and_wrong_unit_fail_together_naming_both(tmp_path: Path) -> None:
    kg_width = [{"field": "width", "operator": "max", "value": 45, "unit": "kg"}]
    path = _write(
        tmp_path, _query("narrow"), _query("narrow"), _query("heavy", requirements=kg_width)
    )

    with pytest.raises(QueryFileError) as raised:
        load_queries(path)

    message = str(raised.value)
    assert "'narrow' appears 2 times" in message
    assert "'heavy'" in message
    assert "'kg'" in message


def test_unknown_category_names_the_known_ones(tmp_path: Path) -> None:
    path = _write(tmp_path, _query("toast", category="toaster"))

    with pytest.raises(QueryFileError, match="'toaster'") as raised:
        load_queries(path)

    assert "dishwasher, refrigerator, washing_machine" in str(raised.value)


def test_malformed_json_names_the_file(tmp_path: Path) -> None:
    path = tmp_path / "queries.json"
    path.write_text("{", encoding="utf-8")

    with pytest.raises(QueryFileError, match="queries.json"):
        load_queries(path)
