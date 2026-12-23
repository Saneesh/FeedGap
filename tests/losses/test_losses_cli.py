"""Tests for `feedgap losses`, over a store, feed and answer key in a temporary folder."""

import socket
from pathlib import Path
from typing import Any

import pytest
from losses_fixtures import a_run, four_runs, store_with, write_feed_and_key
from typer.testing import CliRunner

from feedgap import cli

runner = CliRunner()


@pytest.fixture(autouse=True)
def no_model_and_no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail any test that builds a model client or opens a network connection."""

    def refuse(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("feedgap losses must not call a model or open a connection")

    monkeypatch.setattr(cli, "chat_model_for", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)


def _args(tmp_path: Path, *extra: str) -> list[str]:
    feed, key = write_feed_and_key(tmp_path / "generated")
    return ["losses", "--feed", str(feed), "--answer-key", str(key), *extra]


def test_losses_by_persona_prints_each_persona_then_the_products_losing_most(
    tmp_path: Path,
) -> None:
    store = store_with(tmp_path / "runs.sqlite", *four_runs())

    args = _args(tmp_path, "--store", str(store), "--batch", "b1", "--by", "persona")
    result = runner.invoke(cli.app, args)

    assert result.exit_code == 0, result.output
    out = result.stdout
    assert "persona=careful/v1: 2 runs" in out
    assert "persona=hurried/v1: 2 runs" in out
    assert "  DW-004: 4 runs (data_loss 4); hidden: width (missing_text)" in out
    assert "  DW-005: 4 runs (conflict 4); hidden: width (conflict)" in out


def test_batch_selects_only_that_batch(tmp_path: Path) -> None:
    store = store_with(
        tmp_path / "runs.sqlite", *four_runs(), a_run("z", "careful/v1", None, batch_id="b2")
    )

    result = runner.invoke(cli.app, _args(tmp_path, "--store", str(store), "--batch", "b1"))

    assert "All runs: 4 runs" in result.stdout


def test_runs_on_another_feed_are_left_out_and_counted(tmp_path: Path) -> None:
    others = [a_run(f"o{n}", "careful/v1", "DW-001", feed_fingerprint="f" * 64) for n in range(3)]
    store = store_with(tmp_path / "runs.sqlite", *four_runs(), *others)

    result = runner.invoke(cli.app, _args(tmp_path, "--store", str(store)))

    assert result.exit_code == 0, result.output
    assert "Left out: 3 runs that ran on another feed" in result.stdout
    assert "All runs: 4 runs" in result.stdout


def test_a_missing_answer_key_names_the_file_and_how_to_make_it(tmp_path: Path) -> None:
    feed, _ = write_feed_and_key(tmp_path / "generated")
    missing = tmp_path / "nowhere" / "answer_key.json"

    result = runner.invoke(cli.app, ["losses", "--feed", str(feed), "--answer-key", str(missing)])

    assert result.exit_code == 1
    assert str(missing) in result.output
    assert "feedgap data generate" in result.output


def test_an_empty_store_has_no_runs_to_judge(tmp_path: Path) -> None:
    result = runner.invoke(cli.app, _args(tmp_path, "--store", str(tmp_path / "none.sqlite")))

    assert result.exit_code == 0, result.output
    assert "No runs to judge." in result.stdout
    assert not (tmp_path / "none.sqlite").exists()


def test_by_at_most_twice(tmp_path: Path) -> None:
    by = ["--by", "persona", "--by", "runner", "--by", "mission"]

    result = runner.invoke(cli.app, _args(tmp_path, *by))

    assert result.exit_code == 1
    assert "Give --by at most twice." in result.output
