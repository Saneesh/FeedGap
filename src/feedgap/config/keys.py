from collections.abc import Mapping
from types import MappingProxyType

from pydantic import SecretStr

from feedgap.config.model_ref import ModelRef
from feedgap.config.roles import Role

PROVIDER_KEY_SETTINGS: Mapping[str, str] = MappingProxyType(
    {
        "groq": "GROQ_API_KEY",
        "openai": "OPENAI_API_KEY",
        "anthropic": "ANTHROPIC_API_KEY",
        "google": "GOOGLE_API_KEY",
    }
)


def missing_key_problems(
    default: ModelRef, models: Mapping[Role, ModelRef], api_keys: Mapping[str, SecretStr]
) -> tuple[str, ...]:
    """One problem per provider in use that has no key, naming what uses it."""
    users = _users_by_provider(default, models)
    return tuple(
        f"{provider} has no API key: set {PROVIDER_KEY_SETTINGS[provider]}. "
        f"Used by: {', '.join(used_by)}."
        for provider, used_by in users.items()
        if provider not in api_keys
    )


def _users_by_provider(default: ModelRef, models: Mapping[Role, ModelRef]) -> dict[str, list[str]]:
    users: dict[str, list[str]] = {default.provider: ["default model"]}
    for role, model in models.items():
        users.setdefault(model.provider, []).append(role.value)
    return users
