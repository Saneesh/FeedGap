"""The quality bar: the pass rate a shopper setup must reach to be good enough.

"The right level of quality" is a product decision, not something code can work out, so the human
writes it in a file. Like a prompt, the bar has a version ID: a change means a new ID, and each
chosen setup records the bar it cleared.
"""

import json
from datetime import date
from importlib.resources import files
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pydantic_core import ErrorDetails

# What reports say when there is no bar file yet.
NO_BAR = "no bar set"

# `bar/v1`, `bar/v2`, ...: a new version for every change.
_ID_PATTERN = r"^bar/v[0-9]+$"


class BarError(Exception):
    """The bar file can't be read, or breaks a rule. `problems` lists every one found."""

    def __init__(self, path: Path, problems: list[str]) -> None:
        self.problems = problems
        super().__init__(f"Quality bar {path} is invalid: " + "; ".join(problems))


class QualityBar(BaseModel):
    """The bar: its ID, the least pass rate a setup needs (0 to 1), why, and when it was set."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(pattern=_ID_PATTERN)
    min_pass_rate: float = Field(ge=0, le=1)
    reason: str = Field(min_length=1)
    set_on: date | None = None


def bar_path() -> Path:
    """Where the bar file lives, inside the package, so CI reads the same committed file."""
    return Path(str(files("feedgap.evals") / "data" / "quality_bar.json"))


def load_bar(path: Path) -> QualityBar | None:
    """The bar in `path`, or None when there is no file yet. Raises `BarError` for a bad file."""
    if not path.exists():
        return None
    try:
        raw: object = json.loads(path.read_text(encoding="utf-8"))
        return QualityBar.model_validate(raw)
    except json.JSONDecodeError as error:
        raise BarError(path, [f"not JSON: {error}"]) from None
    except ValidationError as error:
        raise BarError(path, [_problem(issue) for issue in error.errors()]) from None


def _problem(issue: ErrorDetails) -> str:
    """One pydantic error as a short line naming the field, such as `id: Field required`."""
    field = ".".join(str(part) for part in issue["loc"]) or "file"
    if issue["type"] == "string_pattern_mismatch":
        return f"{field} must read like bar/v1"
    return f"{field}: {issue['msg']}"


def clears(bar: QualityBar, pass_rate: float) -> bool:
    """True when `pass_rate` is at least the bar's minimum. The point estimate decides: with 18
    runs, requiring the interval's lower bound to clear the bar would need far more runs."""
    return pass_rate >= bar.min_pass_rate


def bar_text(bar: QualityBar | None) -> str:
    """The bar as reports show it, such as `bar/v1: pass rate at least 0.9`."""
    if bar is None:
        return NO_BAR
    return f"{bar.id}: pass rate at least {bar.min_pass_rate:g}"
