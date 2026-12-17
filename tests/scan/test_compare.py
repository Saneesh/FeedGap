import json
from pathlib import Path
from typing import Any

import pytest

from feedgap.packs.pack import load_packs
from feedgap.scan.compare import Finding, compare, expected_findings, findings_of
from feedgap.scan.conflicts import check_feed_conflicts
from feedgap.scan.gaps import scan_feed_gaps
from feedgap.synth.answer_key import AnswerKeyError, read_answer_key, write_answer_key
from feedgap.synth.generate import generate_catalog

PACKS = load_packs()


def write_key(path: Path, problems: list[dict[str, Any]], version: int = 1) -> Path:
    key = {"format_version": version, "seed": 1, "product_count": 3, "problems": problems}
    path.write_text(json.dumps(key), encoding="utf-8")
    return path


def entry(product_id: str, field: str, kind: str) -> dict[str, Any]:
    return {
        "product_id": product_id,
        "field": field,
        "kind": kind,
        "true_value": "60",
        "unit": "cm",
        "feed_value": None,
        "sources": [],
        "stated_values": {},
    }


def test_answer_key_round_trip(tmp_path: Path) -> None:
    catalog = generate_catalog(seed=7, count=12)
    path = tmp_path / "answer_key.json"
    write_answer_key(catalog, path)

    key = read_answer_key(path)

    assert (key.seed, key.product_count) == (7, 12)
    assert {(e.product_id, e.field, e.kind) for e in key.entries} == {
        (p.product_id, p.field, p.kind.value) for p in catalog.problems
    }


def test_other_format_version_is_refused(tmp_path: Path) -> None:
    with pytest.raises(AnswerKeyError, match="format_version"):
        read_answer_key(write_key(tmp_path / "key.json", [], version=2))


def test_malformed_key_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "key.json"
    path.write_text('{"format_version": 1}', encoding="utf-8")

    with pytest.raises(AnswerKeyError, match="key.json"):
        read_answer_key(path)


def test_expected_findings_map_problem_kinds(tmp_path: Path) -> None:
    key = read_answer_key(
        write_key(
            tmp_path / "key.json",
            [
                entry("A", "width", "missing_text"),
                entry("B", "width", "missing_image"),
                entry("C", "width", "missing_nowhere"),
                entry("D", "height", "wrong_unit"),
                entry("E", "noise", "conflict"),
            ],
        )
    )

    assert expected_findings(key) == {
        Finding("A", "width", "missing"),
        Finding("B", "width", "missing"),
        Finding("C", "width", "missing"),
        Finding("D", "height", "implausible"),
        Finding("E", "noise", "conflict"),
    }


def test_counts_found_missed_and_extra_per_kind() -> None:
    expected = {
        Finding("A", "width", "missing"),
        Finding("B", "depth", "missing"),
        Finding("C", "noise", "conflict"),
    }
    found = {
        Finding("A", "width", "missing"),
        Finding("C", "noise", "conflict"),
        Finding("D", "height", "invalid_unit"),
    }

    result = compare(expected, found)

    rows = {row.kind: row for row in result.rows}
    assert (
        len(rows["missing"].found),
        len(rows["missing"].missed),
        len(rows["missing"].extra),
    ) == (
        1,
        1,
        0,
    )
    assert rows["missing"].missed == (Finding("B", "depth", "missing"),)
    assert rows["invalid_unit"].extra == (Finding("D", "height", "invalid_unit"),)
    assert len(rows["conflict"].found) == 1
    assert [row.kind for row in result.rows] == [
        "missing",
        "invalid_unit",
        "implausible",
        "conflict",
    ]
    assert not result.matches


def test_perfect_match() -> None:
    findings = {Finding("A", "width", "missing")}

    assert compare(findings, findings).matches


def test_generated_catalog_matches_its_own_key(tmp_path: Path) -> None:
    catalog = generate_catalog(seed=7, count=60)
    path = tmp_path / "answer_key.json"
    write_answer_key(catalog, path)

    found = findings_of(
        scan_feed_gaps(catalog.products, PACKS), check_feed_conflicts(catalog.products, PACKS)
    )
    result = compare(expected_findings(read_answer_key(path)), found)

    assert result.matches
    assert sum(len(row.found) for row in result.rows) == len(catalog.problems)


def test_unknown_problem_kind_is_refused(tmp_path: Path) -> None:
    with pytest.raises(AnswerKeyError, match="kind"):
        read_answer_key(write_key(tmp_path / "key.json", [entry("A", "width", "missing_colour")]))
