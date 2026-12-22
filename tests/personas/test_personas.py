"""Tests for persona files: found by listing their folders, and loaded like prompts.

No test here counts the shipped personas: adding a persona is adding a folder, and that must not
break a test.
"""

from pathlib import Path

import pytest

from feedgap.personas.loader import PersonaError, load_persona, persona_ids

MAX_CHARS = 800


def _persona(folder: Path, persona_id: str, text: str = "Read every listing.") -> None:
    name, version = persona_id.split("/")
    (folder / name).mkdir(parents=True, exist_ok=True)
    (folder / name / f"{version}.md").write_text(f"prompt: {persona_id}\n\n{text}\n", "utf-8")


@pytest.mark.parametrize("persona_id", persona_ids())
def test_every_shipped_persona_loads_with_a_short_text(persona_id: str) -> None:
    persona = load_persona(persona_id)

    assert persona.id == persona_id
    assert persona.text
    assert len(persona.text) < MAX_CHARS


def test_the_three_styles_of_this_stage_ship() -> None:
    assert {"careful/v1", "hurried/v1", "text_first/v1"} <= set(persona_ids())


def test_an_unknown_persona_fails_naming_every_persona() -> None:
    with pytest.raises(PersonaError) as raised:
        load_persona("picky/v1")

    message = str(raised.value)
    assert "'picky/v1'" in message
    for persona_id in persona_ids():
        assert persona_id in message


def test_a_persona_id_must_have_a_version() -> None:
    with pytest.raises(PersonaError, match="<name>/v<number>"):
        load_persona("careful")


def test_a_new_persona_folder_is_found_with_no_code_change(tmp_path: Path) -> None:
    _persona(tmp_path, "careful/v1")
    _persona(tmp_path, "bargain/v1", "Pick the cheapest product that fits.")

    assert persona_ids(tmp_path) == ("bargain/v1", "careful/v1")
    assert load_persona("bargain/v1", tmp_path).text == "Pick the cheapest product that fits."


def test_versions_are_listed_in_number_order_and_other_folders_are_ignored(
    tmp_path: Path,
) -> None:
    for persona_id in ("careful/v2", "careful/v10", "careful/v1"):
        _persona(tmp_path, persona_id)
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "notes.txt").write_text("not a persona", "utf-8")

    assert persona_ids(tmp_path) == ("careful/v1", "careful/v2", "careful/v10")


def test_a_persona_file_with_the_wrong_id_line_is_refused(tmp_path: Path) -> None:
    (tmp_path / "bargain").mkdir()
    (tmp_path / "bargain" / "v1.md").write_text("prompt: careful/v1\n\nText.\n", "utf-8")

    with pytest.raises(PersonaError, match="'bargain/v1'"):
        load_persona("bargain/v1", tmp_path)
