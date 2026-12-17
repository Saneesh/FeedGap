"""Tests for loading versioned prompt files, using prompt files written to a temporary folder."""

from pathlib import Path

import pytest

from feedgap.prompts.loader import PromptError, load_prompt


def write_prompt(folder: Path, path: str, text: str) -> None:
    file = folder / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")


@pytest.fixture
def prompts(tmp_path: Path) -> Path:
    write_prompt(tmp_path, "shopper/v1.md", "prompt: shopper/v1\n\nYou are a careful shopper.\n")
    write_prompt(tmp_path, "shopper/v2.md", "prompt: shopper/v2\n\nYou are a quick shopper.\n")
    return tmp_path


def test_prompt_loads_with_its_id_and_text(prompts: Path) -> None:
    prompt = load_prompt("shopper/v1", prompts)

    assert prompt.id == "shopper/v1"
    assert prompt.text == "You are a careful shopper."


def test_unknown_version_names_the_versions_that_exist(prompts: Path) -> None:
    with pytest.raises(PromptError, match="shopper/v99") as error:
        load_prompt("shopper/v99", prompts)

    assert "v1, v2" in str(error.value)


def test_unknown_prompt_name_fails(prompts: Path) -> None:
    with pytest.raises(PromptError, match="critic/v1"):
        load_prompt("critic/v1", prompts)


def test_file_declaring_another_id_fails_naming_both(prompts: Path) -> None:
    write_prompt(prompts, "shopper/v3.md", "prompt: shopper/v1\n\nCopied by mistake.\n")

    with pytest.raises(PromptError) as error:
        load_prompt("shopper/v3", prompts)

    assert "shopper/v3" in str(error.value)
    assert "shopper/v1" in str(error.value)


def test_file_without_an_id_line_fails(prompts: Path) -> None:
    write_prompt(prompts, "shopper/v4.md", "You are a shopper.\n")

    with pytest.raises(PromptError, match="first line"):
        load_prompt("shopper/v4", prompts)


@pytest.mark.parametrize("prompt_id", ["shopper", "shopper/1", "../secrets/v1", "Shopper/v1"])
def test_malformed_ids_are_rejected(prompts: Path, prompt_id: str) -> None:
    with pytest.raises(PromptError, match="<name>/v<number>"):
        load_prompt(prompt_id, prompts)


def test_prompt_is_immutable(prompts: Path) -> None:
    prompt = load_prompt("shopper/v1", prompts)

    with pytest.raises(AttributeError):
        prompt.text = "changed"  # type: ignore[misc]
