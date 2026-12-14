from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType

from feedgap.config.model_ref import ModelRef


class Role(StrEnum):
    """A part of the pipeline that can have its own model."""

    PERSONA = "persona"
    FIXER = "fixer"
    VISION = "vision"
    CRITIC = "critic"
    GUARD = "guard"


def resolve_models(
    default: ModelRef, overrides: Mapping[Role, ModelRef]
) -> Mapping[Role, ModelRef]:
    """Return a read-only mapping giving every role its override, or the default model."""
    return MappingProxyType({role: overrides.get(role, default) for role in Role})
