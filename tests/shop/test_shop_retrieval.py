"""Tests for `feedgap shop`'s prompt choice and text search setup, with a scripted model."""

from collections.abc import Sequence
from pathlib import Path

import pytest
from scripted_model import ScriptedChatModel, tool_reply
from test_shop_cli import MISSION, PICK, refuse_model, use_model
from typer.testing import CliRunner

from feedgap import cli
from feedgap.retrieval.settings import RetrievalSettings
from feedgap.runs.store import RunStore

runner = CliRunner()

pytestmark = pytest.mark.usefixtures("no_network", "isolated", "configured")


def _picking_model() -> ScriptedChatModel:
    return ScriptedChatModel(replies=[tool_reply(PICK, input_tokens=100, output_tokens=10)])


def _shop(feed: Path, store: Path, *extra: str) -> str:
    result = runner.invoke(
        cli.app, ["shop", MISSION, "--feed", str(feed), "--store", str(store), *extra]
    )
    assert result.exit_code == 0, result.output
    return result.stdout


def test_default_is_v2_and_v1_can_be_chosen_with_the_same_tools(
    monkeypatch: pytest.MonkeyPatch, feed: Path, tmp_path: Path
) -> None:
    store_path = tmp_path / "runs.sqlite"
    use_model(monkeypatch, _picking_model())
    _shop(feed, store_path)
    use_model(monkeypatch, _picking_model())
    _shop(feed, store_path, "--prompt", "shopper/v1")

    store = RunStore.open(store_path)
    records = [store.load(run_id) for run_id in store.run_ids()]

    assert sorted(record.prompt_id for record in records) == ["shopper/v1", "shopper/v2"]
    assert len({record.tools_fingerprint for record in records}) == 1


def test_an_unknown_prompt_fails_before_any_model(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    refuse_model(monkeypatch)

    result = runner.invoke(
        cli.app, ["shop", MISSION, "--feed", str(feed), "--prompt", "shopper/v99"]
    )

    assert result.exit_code != 0
    assert "shopper/v99" in result.output
    assert "v1" in result.output
    assert "v2" in result.output


def test_the_header_says_text_search_is_keyword_only(
    monkeypatch: pytest.MonkeyPatch, feed: Path, tmp_path: Path
) -> None:
    use_model(monkeypatch, _picking_model())

    out = _shop(feed, tmp_path / "runs.sqlite")

    assert "Search:   keyword only, no reranker" in out
    assert out.index("Search:") < out.index("Step 1")


class _Embedder:
    model_name = "fake/embedder"

    def embed_passages(self, texts: Sequence[str]) -> tuple[tuple[float, ...], ...]:
        return tuple((1.0, 0.0) for _ in texts)

    def embed_query(self, text: str) -> tuple[float, ...]:
        return (1.0, 0.0)


class _Reranker:
    model_name = "fake/reranker"

    def scores(self, query: str, texts: Sequence[str]) -> tuple[float, ...]:
        return tuple(0.0 for _ in texts)


def test_the_header_names_the_embedding_and_reranker_models(
    monkeypatch: pytest.MonkeyPatch, feed: Path, tmp_path: Path
) -> None:
    def embedder(settings: RetrievalSettings) -> _Embedder:
        return _Embedder()

    def reranker(settings: RetrievalSettings) -> _Reranker:
        return _Reranker()

    monkeypatch.setattr(cli, "load_embedder", embedder)
    monkeypatch.setattr(cli, "load_reranker", reranker)
    use_model(monkeypatch, _picking_model())

    out = _shop(feed, tmp_path / "runs.sqlite")

    assert "Search:   hybrid (keyword + fake/embedder), reranker fake/reranker" in out


def test_an_invalid_embeddings_setting_fails_before_any_model(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    monkeypatch.setenv("FEEDGAP_EMBEDDINGS", "maybe")
    refuse_model(monkeypatch)

    result = runner.invoke(cli.app, ["shop", MISSION, "--feed", str(feed)])

    assert result.exit_code != 0
    assert "FEEDGAP_EMBEDDINGS" in result.output
