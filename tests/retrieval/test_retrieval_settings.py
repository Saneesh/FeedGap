"""Tests for the embedding settings: off by default, a model name and a cache folder."""

from pathlib import Path

import pytest

from feedgap.config.errors import ConfigError
from feedgap.retrieval.settings import load_retrieval_settings


def test_defaults_turn_embeddings_off() -> None:
    settings = load_retrieval_settings()

    assert settings.embeddings is False
    assert settings.embedding_model == "BAAI/bge-small-en-v1.5"
    assert settings.model_cache == Path("data/models")


def test_embeddings_can_be_turned_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEEDGAP_EMBEDDINGS", "On")

    assert load_retrieval_settings().embeddings is True


def test_an_invalid_switch_names_the_setting_and_the_choices(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FEEDGAP_EMBEDDINGS", "maybe")

    with pytest.raises(ConfigError) as excinfo:
        load_retrieval_settings()

    (problem,) = excinfo.value.problems
    assert "FEEDGAP_EMBEDDINGS" in problem
    assert "'maybe'" in problem
    assert "on, off" in problem


def test_the_model_and_cache_can_be_replaced(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEEDGAP_EMBEDDING_MODEL", "BAAI/bge-base-en-v1.5")
    monkeypatch.setenv("FEEDGAP_EMBEDDING_CACHE", "/tmp/models")

    settings = load_retrieval_settings()

    assert settings.embedding_model == "BAAI/bge-base-en-v1.5"
    assert settings.model_cache == Path("/tmp/models")


def test_an_empty_model_name_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEEDGAP_EMBEDDING_MODEL", "  ")

    with pytest.raises(ConfigError, match="FEEDGAP_EMBEDDING_MODEL"):
        load_retrieval_settings()


def test_values_come_from_the_env_file(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("FEEDGAP_EMBEDDINGS=on\nFEEDGAP_EMBEDDING_CACHE=cache\n", encoding="utf-8")

    settings = load_retrieval_settings(env_file)

    assert settings.embeddings is True
    assert settings.model_cache == Path("cache")


def test_defaults_turn_the_reranker_off() -> None:
    settings = load_retrieval_settings()

    assert settings.reranker is False
    assert settings.reranker_model == "Xenova/ms-marco-MiniLM-L-6-v2"


@pytest.mark.parametrize("embeddings", ["on", "off"])
def test_the_reranker_turns_on_with_embeddings_on_or_off(
    monkeypatch: pytest.MonkeyPatch, embeddings: str
) -> None:
    monkeypatch.setenv("FEEDGAP_RERANKER", "on")
    monkeypatch.setenv("FEEDGAP_EMBEDDINGS", embeddings)

    settings = load_retrieval_settings()

    assert settings.reranker is True
    assert settings.embeddings is (embeddings == "on")


def test_an_invalid_reranker_switch_names_the_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEEDGAP_RERANKER", "maybe")

    with pytest.raises(ConfigError) as excinfo:
        load_retrieval_settings()

    (problem,) = excinfo.value.problems
    assert "FEEDGAP_RERANKER" in problem
    assert "on, off" in problem


def test_the_reranker_model_can_be_replaced(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEEDGAP_RERANKER_MODEL", "Xenova/ms-marco-MiniLM-L-12-v2")

    assert load_retrieval_settings().reranker_model == "Xenova/ms-marco-MiniLM-L-12-v2"
