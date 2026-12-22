"""Tests for `feedgap retrieval`, on a generated catalog, with Typer's test runner."""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from feedgap import cli
from feedgap.config.roles import Role
from feedgap.config.settings import Settings
from feedgap.synth.write import DEFAULT_COUNT, DEFAULT_SEED, write_catalog

runner = CliRunner()


# `scope="module"` builds the catalog once for every test in this file, not once per test.
@pytest.fixture(scope="module")
def catalog(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("generated")
    write_catalog(out=out, seed=DEFAULT_SEED, count=DEFAULT_COUNT)
    return out


@pytest.fixture(autouse=True)
def no_chat_model(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(role: Role, settings: Settings) -> object:
        raise AssertionError("feedgap retrieval must not build a chat model")

    monkeypatch.setattr(cli, "chat_model_for", refuse)


def _retrieval(catalog: Path, *extra: str) -> str:
    result = runner.invoke(
        cli.app,
        [
            "retrieval",
            "--feed",
            str(catalog / "feed.jsonl"),
            "--answer-key",
            str(catalog / "answer_key.json"),
            *extra,
        ],
    )
    assert result.exit_code == 0, result.output
    return result.stdout


def test_report_prints_each_metric_for_filters_and_keyword(catalog: Path) -> None:
    output = _retrieval(catalog)

    assert "30 queries" in output
    assert "k = 10" in output
    for heading in ("recall@10", "nDCG@10", "MRR"):
        assert heading in output
    lines = output.splitlines()
    assert any(line.startswith("filters ") for line in lines)
    assert any(line.startswith("keyword ") for line in lines)
    assert "Not measured: embeddings, hybrid" in output


def test_report_prints_hidden_fact_recall_by_problem_kind(catalog: Path) -> None:
    output = _retrieval(catalog)

    assert "hidden facts" in output
    for kind in ("all", "missing_text", "missing_image", "missing_nowhere", "wrong_unit"):
        assert kind in output


def test_k_option_changes_k(catalog: Path) -> None:
    output = _retrieval(catalog, "--k", "5")

    assert "k = 5" in output
    assert "recall@5" in output


def test_a_missing_answer_key_fails_naming_the_file_and_the_generate_command(
    catalog: Path, tmp_path: Path
) -> None:
    missing = tmp_path / "nowhere" / "answer_key.json"

    result = runner.invoke(
        cli.app,
        ["retrieval", "--feed", str(catalog / "feed.jsonl"), "--answer-key", str(missing)],
    )

    assert result.exit_code != 0
    assert str(missing) in result.output
    assert "feedgap data generate" in result.output


def test_an_invalid_query_file_fails_naming_it(catalog: Path, tmp_path: Path) -> None:
    queries = tmp_path / "my_queries.json"
    queries.write_text('{"queries": [{"id": "x"}]}', encoding="utf-8")

    result = runner.invoke(
        cli.app,
        [
            "retrieval",
            "--feed",
            str(catalog / "feed.jsonl"),
            "--answer-key",
            str(catalog / "answer_key.json"),
            "--queries",
            str(queries),
        ],
    )

    assert result.exit_code != 0
    assert "my_queries.json" in result.output
