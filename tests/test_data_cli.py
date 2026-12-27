import json
import socket
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from feedgap.cli import app
from feedgap.feed.jsonl import import_feed

runner = CliRunner()


def test_generate_writes_feed_answer_key_and_images(tmp_path: Path) -> None:
    out = tmp_path / "catalog"

    result = runner.invoke(app, ["data", "generate", "--out", str(out), "--count", "9"])

    assert result.exit_code == 0, result.output
    products = import_feed(out / "feed.jsonl")
    assert len(products) == 9
    assert json.loads((out / "answer_key.json").read_text(encoding="utf-8"))["product_count"] == 9
    assert len(list((out / "images").glob("*.png"))) == 9
    assert str(out / "feed.jsonl") in result.stdout
    assert str(out / "answer_key.json") in result.stdout
    assert str(out / "images") in result.stdout


def test_default_run_writes_to_data_generated(isolated_settings: Path) -> None:
    result = runner.invoke(app, ["data", "generate"])

    assert result.exit_code == 0, result.output
    out = isolated_settings / "data" / "generated"
    assert len(import_feed(out / "feed.jsonl")) == 60
    assert json.loads((out / "answer_key.json").read_text(encoding="utf-8"))["seed"] == 7
    assert len(list((out / "images").glob("*.png"))) == 60


def test_seed_option_changes_the_catalog(tmp_path: Path) -> None:
    runner.invoke(app, ["data", "generate", "--out", str(tmp_path / "a"), "--count", "6"])
    runner.invoke(
        app, ["data", "generate", "--out", str(tmp_path / "b"), "--count", "6", "--seed", "8"]
    )

    assert (tmp_path / "a" / "feed.jsonl").read_bytes() != (
        tmp_path / "b" / "feed.jsonl"
    ).read_bytes()


def test_invalid_count_fails(tmp_path: Path) -> None:
    result = runner.invoke(app, ["data", "generate", "--out", str(tmp_path), "--count", "0"])

    assert result.exit_code != 0


def test_generate_makes_no_network_connection(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def refuse_connection(*args: Any, **kwargs: Any) -> socket.socket:
        raise AssertionError("data generate must not open a network connection")

    monkeypatch.setattr(socket, "socket", refuse_connection)
    monkeypatch.setattr(socket, "create_connection", refuse_connection)

    result = runner.invoke(app, ["data", "generate", "--out", str(tmp_path), "--count", "3"])

    assert result.exit_code == 0, result.output


# `--clean` writes a feed with no planted problems: stage 6 judges the shopper on it, so that every
# miss is the shopper's and not the feed's.


def test_clean_writes_feed_answer_key_with_no_problems_and_images(tmp_path: Path) -> None:
    out = tmp_path / "clean"

    result = runner.invoke(app, ["data", "generate", "--clean", "--out", str(out), "--count", "9"])

    assert result.exit_code == 0, result.output
    assert len(import_feed(out / "feed.jsonl")) == 9
    key = json.loads((out / "answer_key.json").read_text(encoding="utf-8"))
    assert key["problems"] == []
    assert len(list((out / "images").glob("*.png"))) == 9
    assert "0 planted problems" in result.stdout


def test_clean_with_the_same_seed_gives_the_same_feed(tmp_path: Path) -> None:
    for name in ("a", "b"):
        args = ["data", "generate", "--clean", "--seed", "7", "--count", "6"]
        runner.invoke(app, [*args, "--out", str(tmp_path / name)])

    assert (tmp_path / "a" / "feed.jsonl").read_bytes() == (
        tmp_path / "b" / "feed.jsonl"
    ).read_bytes()


def test_clean_default_folder_is_data_generated_clean(isolated_settings: Path) -> None:
    result = runner.invoke(app, ["data", "generate", "--clean"])

    assert result.exit_code == 0, result.output
    out = isolated_settings / "data" / "generated" / "clean"
    assert len(import_feed(out / "feed.jsonl")) == 60
    # The planted feed's folder is left alone.
    assert not (isolated_settings / "data" / "generated" / "feed.jsonl").exists()
