"""Load a prompt by its ID, such as `shopper/v1`.

A prompt lives in `<prompts folder>/<name>/v<number>.md`, and the file's first line repeats its ID
(`prompt: shopper/v1`). The repeated ID catches a file copied to a new version without updating it:
a run would otherwise record `shopper/v2` while sending v1's text.

Changing a prompt means adding a new version file, never editing an old one, so a recorded prompt ID
always means the same text.
"""

import re
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path

# `(?P<name>...)` is a named group: after a match, `match["name"]` gives that part of the text.
_ID = re.compile(r"^(?P<name>[a-z][a-z_]*)/v(?P<version>\d+)$")
_HEADER = re.compile(r"^prompt: (?P<id>\S+)$")


class PromptError(Exception):
    """Raised when a prompt can't be loaded."""


# `frozen=True` makes instances read-only: assigning to a field raises an error. A loaded prompt
# should never change while a run uses it.
@dataclass(frozen=True)
class Prompt:
    """A prompt's ID and its text, without the ID line."""

    id: str
    text: str


def shipped_prompts_folder() -> Path:
    """The folder of prompts that ship inside the `feedgap` package."""
    # `importlib.resources.files` finds a package's own files wherever it's installed.
    return Path(str(files("feedgap.prompts")))


def load_prompt(prompt_id: str, folder: Path | None = None) -> Prompt:
    """Load prompt `prompt_id` from `folder` (default: the shipped prompts)."""
    match = _ID.match(prompt_id)
    if not match:
        raise PromptError(f"Prompt ID {prompt_id!r} must have the form <name>/v<number>.")
    root = folder or shipped_prompts_folder()
    path = root / match["name"] / f"v{match['version']}.md"
    if not path.is_file():
        raise PromptError(_not_found(prompt_id, root / match["name"]))
    first_line, _, rest = path.read_text(encoding="utf-8").partition("\n")
    header = _HEADER.match(first_line.strip())
    if not header:
        raise PromptError(
            f"{path.name} for {prompt_id!r} must start with the first line 'prompt: {prompt_id}'."
        )
    if header["id"] != prompt_id:
        raise PromptError(
            f"The file for {prompt_id!r} declares {header['id']!r} on its first line."
        )
    return Prompt(id=prompt_id, text=rest.strip())


def _not_found(prompt_id: str, name_folder: Path) -> str:
    # Sort versions as numbers, so v10 comes after v9 rather than after v1.
    versions = sorted(
        (int(path.stem[1:]) for path in name_folder.glob("v*.md") if path.stem[1:].isdigit()),
    )
    if not versions:
        return f"No prompt {prompt_id!r}: there are no prompts called {name_folder.name!r}."
    listed = ", ".join(f"v{version}" for version in versions)
    return f"No prompt {prompt_id!r}. Versions of {name_folder.name!r}: {listed}."
