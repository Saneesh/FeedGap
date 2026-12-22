"""Which code produced a run: FeedGap's package version and, in a git checkout, the commit."""

import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

GIT_TIMEOUT_SECONDS = 2


@dataclass(frozen=True)
class GitState:
    """The checkout's short commit, and whether tracked files have uncommitted changes."""

    commit: str
    dirty: bool


def code_version(
    *,
    package_version: str | None = None,
    git_state: Callable[[], GitState | None] | None = None,
) -> str:
    """Such as `0.1.0@1a2b3c4`, with `+dirty` for uncommitted changes, or `0.1.0` outside git.

    Tests pass `git_state` instead of running git.
    """
    # `importlib.metadata.version` reads the version of the installed package (from pyproject).
    base = package_version or version("feedgap")
    state = (git_state or read_git_state)()
    if state is None:
        return base
    return f"{base}@{state.commit}{'+dirty' if state.dirty else ''}"


def read_git_state() -> GitState | None:
    """Ask git about the checkout holding this file; None when git or a checkout is missing."""
    folder = Path(__file__).parent
    try:
        commit = _git(folder, "rev-parse", "--short", "HEAD")
        # Untracked files (generated data, run stores) don't change the code, so they don't count.
        changes = _git(folder, "status", "--porcelain", "--untracked-files=no")
    except (OSError, subprocess.SubprocessError):
        # OSError: git isn't installed. SubprocessError: not a checkout, or git took too long.
        return None
    return GitState(commit=commit, dirty=bool(changes))


def _git(folder: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=folder,
        capture_output=True,
        text=True,
        check=True,
        timeout=GIT_TIMEOUT_SECONDS,
    )
    return result.stdout.strip()
