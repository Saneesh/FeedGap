"""Find and load personas.

A persona file follows the prompt file rules (see `prompts/loader.py`): its first line repeats its
ID, such as `prompt: careful/v1`, and a change is a new version file. So personas load with the
prompt loader. This module adds what the prompt loader can't do: list every persona, so an unknown
ID can name the ones that exist, and so a swarm can run them all.
"""

import re
from importlib.resources import files
from pathlib import Path

from feedgap.prompts.loader import Prompt, PromptError, load_prompt

# A persona folder's name: lower-case letters and underscores, like a prompt name. Anything else in
# the folder, such as `__pycache__` or this module, is not a persona.
_NAME = re.compile(r"^[a-z][a-z_]*$")
_VERSION = re.compile(r"^v(\d+)$")
_ID = re.compile(r"^[a-z][a-z_]*/v\d+$")


class PersonaError(Exception):
    """Raised when a persona can't be loaded."""


def shipped_personas_folder() -> Path:
    """The folder of personas that ship inside the `feedgap` package."""
    return Path(str(files("feedgap.personas")))


def persona_ids(folder: Path | None = None) -> tuple[str, ...]:
    """Every persona in `folder` (default: the shipped ones), such as `careful/v1`, sorted by name
    and then by version number."""
    root = folder or shipped_personas_folder()
    found: list[tuple[str, int]] = []
    for name_folder in root.iterdir():
        if not (name_folder.is_dir() and _NAME.match(name_folder.name)):
            continue
        for path in name_folder.glob("v*.md"):
            version = _VERSION.match(path.stem)
            if version:
                found.append((name_folder.name, int(version.group(1))))
    # Sorting the (name, number) pairs puts v10 after v9, not after v1.
    return tuple(f"{name}/v{number}" for name, number in sorted(found))


def load_persona(persona_id: str, folder: Path | None = None) -> Prompt:
    """Load persona `persona_id` from `folder` (default: the shipped personas)."""
    if not _ID.match(persona_id):
        raise PersonaError(f"Persona ID {persona_id!r} must have the form <name>/v<number>.")
    root = folder or shipped_personas_folder()
    known = persona_ids(root)
    if persona_id not in known:
        listed = ", ".join(known) if known else "none"
        raise PersonaError(f"There is no persona {persona_id!r}. Personas: {listed}.")
    try:
        return load_prompt(persona_id, root)
    except PromptError as error:
        raise PersonaError(f"Persona {persona_id!r} can't be loaded: {error}") from None
