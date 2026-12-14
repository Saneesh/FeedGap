from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType

from feedgap.config.errors import ConfigError
from feedgap.config.model_ref import ModelRef, parse_model_ref

ROLE_SETTING_PREFIX = "FEEDGAP_MODEL_"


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


def parse_role_overrides(variables: Mapping[str, str]) -> Mapping[Role, ModelRef]:
    """Read every FEEDGAP_MODEL_<ROLE> setting; raise one ConfigError listing all problems."""
    overrides: dict[Role, ModelRef] = {}
    problems: list[str] = []
    for name, value in variables.items():
        if not name.upper().startswith(ROLE_SETTING_PREFIX) or not value:
            continue
        role_name = name.upper().removeprefix(ROLE_SETTING_PREFIX).lower()
        if role_name not in Role:
            valid = ", ".join(Role)
            problems.append(f"{name} names an unknown role {role_name!r}. Valid roles: {valid}.")
            continue
        try:
            overrides[Role(role_name)] = parse_model_ref(value, name)
        except ConfigError as error:
            problems.extend(error.problems)
    if problems:
        raise ConfigError(*problems)
    return MappingProxyType(overrides)
