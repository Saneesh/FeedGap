"""The price file: list prices per million tokens for each model, with a version and a date.

Prices are kept in the repository, not fetched, so a run's cost can be traced back to the exact
prices used: each run records the file's `version`.
"""

import json
from datetime import date
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
from typing import Any, cast

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class PriceError(Exception):
    """Raised when a price file can't be used. Carries every problem found."""

    def __init__(self, path: Path, problems: tuple[str, ...]) -> None:
        lines = "\n".join(f"  - {problem}" for problem in problems)
        super().__init__(f"Price file {path.name} is invalid:\n{lines}")
        self.problems = problems


class ModelPrice(BaseModel):
    """US dollars per million tokens. `cached_input` is None when the provider lists none."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    # Decimal, not float: costs are sums of tiny products, and float would round them.
    # `Field(ge=0)` makes pydantic reject a negative price.
    input: Decimal = Field(ge=0)
    cached_input: Decimal | None = Field(default=None, ge=0)
    output: Decimal = Field(ge=0)


class PriceFile(BaseModel):
    """The whole price file. Models are keyed `<provider>:<model-id>`, as in FeedGap's settings."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: str
    checked_on: date
    source: str
    currency: str = "USD"
    models: dict[str, ModelPrice]

    def price_for(self, provider: str, model_id: str) -> ModelPrice | None:
        """The price of one model, or None when the file doesn't list it."""
        return self.models.get(f"{provider}:{model_id}")


def shipped_price_path() -> Path:
    """The price file that ships with FeedGap, inside the installed package."""
    # importlib.resources finds package data whether FeedGap runs from the
    # source tree or from an installed wheel.
    return Path(str(files("feedgap.pricing") / "data" / "prices.json"))


def load_shipped_prices() -> PriceFile:
    """Load the price file that ships with FeedGap."""
    return load_price_file(shipped_price_path())


def load_price_file(path: Path) -> PriceFile:
    """Load and validate a price file, reporting every problem at once."""
    text = path.read_text(encoding="utf-8")
    problems = _model_name_problems(json.loads(text))
    try:
        prices = PriceFile.model_validate_json(text)
    except ValidationError as error:
        raise PriceError(path, problems + _describe(error)) from None
    if problems:
        raise PriceError(path, problems)
    return prices


def _model_name_problems(document: Any) -> tuple[str, ...]:
    # Checked on the raw JSON, so a badly named model is reported even when
    # other parts of the file also fail validation.
    # `json.loads` returns untyped values; `cast` tells the type checker what
    # the isinstance checks have just confirmed (JSON object keys are always str).
    if not isinstance(document, dict):
        return ()
    models = cast(dict[str, Any], document).get("models")
    if not isinstance(models, dict):
        return ()
    return tuple(
        f"Model {name!r} must be written <provider>:<model-id>."
        for name in cast(dict[str, Any], models)
        if not _is_model_name(name)
    )


def _is_model_name(name: str) -> bool:
    provider, separator, model_id = name.partition(":")
    return bool(separator and provider and model_id)


def _describe(error: ValidationError) -> tuple[str, ...]:
    return tuple(_describe_one(detail["loc"], detail["msg"]) for detail in error.errors())


def _describe_one(location: tuple[int | str, ...], message: str) -> str:
    # A location such as ("models", "groq:x", "output") reads as "Model 'groq:x', output: ...".
    if len(location) == 3 and location[0] == "models":
        return f"Model {location[1]!r}, {location[2]}: {message}"
    return f"{'.'.join(str(part) for part in location) or 'file'}: {message}"
