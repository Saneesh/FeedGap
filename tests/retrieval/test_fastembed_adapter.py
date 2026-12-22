"""Tests for loading the fastembed embedder: never imported when off, explained when missing.

No test here loads or downloads a model. Setting `sys.modules["fastembed"]` to None makes any
`import fastembed` fail, as if the package weren't installed.
"""

import sys
from pathlib import Path

import pytest

from feedgap.config.errors import ConfigError
from feedgap.retrieval.local_models import load_embedder
from feedgap.retrieval.settings import RetrievalSettings


def _settings(embeddings: bool) -> RetrievalSettings:
    return RetrievalSettings(
        embeddings=embeddings, embedding_model="BAAI/bge-small-en-v1.5", model_cache=Path("x")
    )


@pytest.fixture
def no_fastembed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "fastembed", None)


@pytest.mark.usefixtures("no_fastembed")
def test_off_gives_no_embedder_and_never_imports_fastembed() -> None:
    assert load_embedder(_settings(embeddings=False)) is None


@pytest.mark.usefixtures("no_fastembed")
def test_on_without_the_package_names_the_setting_and_the_install_command() -> None:
    with pytest.raises(ConfigError) as excinfo:
        load_embedder(_settings(embeddings=True))

    (problem,) = excinfo.value.problems
    assert "FEEDGAP_EMBEDDINGS" in problem
    assert "uv sync --extra embeddings" in problem
