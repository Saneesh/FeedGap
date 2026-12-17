import json
import re
import socket
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from feedgap.cli import app
from feedgap.synth.write import write_catalog

runner = CliRunner()


@pytest.fixture(scope="module")
def generated(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("catalog")
    write_catalog(out=out, seed=7, count=60)
    return out


def count_of(output: str, kind: str) -> int:
    match = re.search(rf"^\s*{kind}\s+(\d+)\s*$", output, flags=re.MULTILINE)
    assert match, f"no count for {kind} in:\n{output}"
    return int(match.group(1))


def test_scan_lists_findings_per_product_and_counts(generated: Path) -> None:
    result = runner.invoke(app, ["scan", str(generated / "feed.jsonl")])

    assert result.exit_code == 0, result.output
    key = json.loads((generated / "answer_key.json").read_text(encoding="utf-8"))
    conflict = next(p for p in key["problems"] if p["kind"] == "conflict")
    wrong_unit = next(p for p in key["problems"] if p["kind"] == "wrong_unit")
    assert re.search(rf"^{conflict['product_id']}\b", result.stdout, flags=re.MULTILINE)
    assert f"conflict     {conflict['field']}" in result.stdout
    assert f"implausible  {wrong_unit['field']}" in result.stdout
    assert count_of(result.stdout, "missing") == 24
    assert count_of(result.stdout, "implausible") == 8
    assert count_of(result.stdout, "invalid_unit") == 0
    assert count_of(result.stdout, "conflict") == 8


def test_scan_with_answer_key_reports_a_perfect_match(generated: Path) -> None:
    result = runner.invoke(
        app,
        [
            "scan",
            str(generated / "feed.jsonl"),
            "--answer-key",
            str(generated / "answer_key.json"),
        ],
    )

    assert result.exit_code == 0, result.output
    assert re.search(r"^missing\s+24\s+0\s+0$", result.stdout, flags=re.MULTILINE)
    assert re.search(r"^conflict\s+8\s+0\s+0$", result.stdout, flags=re.MULTILINE)
    assert "Matches the answer key" in result.stdout


def test_scan_lists_missed_and_extra_findings(generated: Path, tmp_path: Path) -> None:
    key = json.loads((generated / "answer_key.json").read_text(encoding="utf-8"))
    dropped = key["problems"].pop(0)
    key["problems"].append(
        {**dropped, "product_id": "XX-999", "kind": "missing_nowhere", "field": "width"}
    )
    edited = tmp_path / "answer_key.json"
    edited.write_text(json.dumps(key), encoding="utf-8")

    result = runner.invoke(
        app, ["scan", str(generated / "feed.jsonl"), "--answer-key", str(edited)]
    )

    assert result.exit_code == 0, result.output
    assert f"extra   {dropped['product_id']} {dropped['field']}" in result.stdout
    assert "missed  XX-999 width" in result.stdout
    assert "Matches the answer key" not in result.stdout


def test_unreadable_feed_fails_with_the_import_error(tmp_path: Path) -> None:
    feed = tmp_path / "feed.jsonl"
    feed.write_text("{not json\n", encoding="utf-8")

    result = runner.invoke(app, ["scan", str(feed)])

    assert result.exit_code != 0
    assert "Line 1" in result.output


def test_missing_feed_file_fails(tmp_path: Path) -> None:
    result = runner.invoke(app, ["scan", str(tmp_path / "nowhere.jsonl")])

    assert result.exit_code != 0


def test_bad_answer_key_fails(generated: Path, tmp_path: Path) -> None:
    key = tmp_path / "answer_key.json"
    key.write_text('{"format_version": 9}', encoding="utf-8")

    result = runner.invoke(app, ["scan", str(generated / "feed.jsonl"), "--answer-key", str(key)])

    assert result.exit_code != 0
    assert "format_version" in result.output


def test_scan_makes_no_network_connection(generated: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse_connection(*args: Any, **kwargs: Any) -> socket.socket:
        raise AssertionError("scan must not open a network connection")

    monkeypatch.setattr(socket, "socket", refuse_connection)
    monkeypatch.setattr(socket, "create_connection", refuse_connection)

    result = runner.invoke(
        app,
        ["scan", str(generated / "feed.jsonl"), "--answer-key", str(generated / "answer_key.json")],
    )

    assert result.exit_code == 0, result.output
