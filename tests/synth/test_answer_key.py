import json
from pathlib import Path
from typing import Any

import pytest

from feedgap.synth.answer_key import FORMAT_VERSION, answer_key_text, write_answer_key
from feedgap.synth.generate import Catalog, generate_catalog


@pytest.fixture(scope="module")
def catalog() -> Catalog:
    return generate_catalog(seed=7, count=60)


@pytest.fixture(scope="module")
def key(catalog: Catalog) -> dict[str, Any]:
    return json.loads(answer_key_text(catalog))


def entries(key: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    return [entry for entry in key["problems"] if entry["kind"] == kind]


def test_header_has_version_seed_and_count(key: dict[str, Any]) -> None:
    assert FORMAT_VERSION == 1
    assert key["format_version"] == 1
    assert key["seed"] == 7
    assert key["product_count"] == 60


def test_one_entry_per_planted_problem_sorted_by_product(
    catalog: Catalog, key: dict[str, Any]
) -> None:
    ids = [entry["product_id"] for entry in key["problems"]]

    assert len(ids) == len(catalog.problems)
    assert ids == sorted(ids)
    assert {(e["product_id"], e["field"], e["kind"]) for e in key["problems"]} == {
        (p.product_id, p.field, p.kind.value) for p in catalog.problems
    }


def test_every_entry_has_the_same_keys(key: dict[str, Any]) -> None:
    expected = [
        "product_id",
        "field",
        "kind",
        "true_value",
        "unit",
        "feed_value",
        "sources",
        "stated_values",
    ]
    assert all(list(entry) == expected for entry in key["problems"])


def test_missing_image_entry_has_empty_feed_value_and_only_image_source(
    key: dict[str, Any],
) -> None:
    for entry in entries(key, "missing_image"):
        assert entry["feed_value"] is None
        assert entry["sources"] == ["image"]
        assert entry["stated_values"] == {}


def test_missing_nowhere_entry_has_no_source(key: dict[str, Any]) -> None:
    assert all(entry["sources"] == [] for entry in entries(key, "missing_nowhere"))


def test_wrong_unit_entry_gives_the_value_as_written(key: dict[str, Any]) -> None:
    for entry in entries(key, "wrong_unit"):
        assert entry["unit"] == "cm"
        assert entry["feed_value"]["unit"] == "cm"
        assert float(entry["feed_value"]["value"]) == float(entry["true_value"]) * 10


def test_conflict_entry_lists_both_stated_values(key: dict[str, Any]) -> None:
    for entry in entries(key, "conflict"):
        stated = entry["stated_values"]
        assert set(stated) == {"title", "bullets"}
        assert stated["title"] != stated["bullets"]
        assert entry["true_value"] in stated.values()
        assert entry["feed_value"]["value"] == entry["true_value"]


def test_values_are_written_as_exact_strings(key: dict[str, Any]) -> None:
    assert all(isinstance(entry["true_value"], str) for entry in key["problems"])
    assert not any("E" in entry["true_value"] for entry in key["problems"])


def test_writing_twice_gives_byte_identical_files(catalog: Catalog, tmp_path: Path) -> None:
    first, second = tmp_path / "a.json", tmp_path / "b.json"

    write_answer_key(catalog, first)
    write_answer_key(generate_catalog(seed=7, count=60), second)

    assert first.read_bytes() == second.read_bytes()
    assert first.read_text(encoding="utf-8").endswith("\n")
