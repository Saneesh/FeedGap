"""Build a chat model client for a pipeline role.

Every agent asks this module for its model by role ("persona", "critic", ...) and never names a
provider or model itself. Changing the shopper's model is a configuration change
(`FEEDGAP_MODEL_PERSONA`), not a code change.

Libraries:
- `langchain-core` defines `BaseChatModel`, the provider-neutral interface every chat model follows.
  The agent loop is written against it, so it works with any provider's model and with the tests'
  scripted fake.
- `langchain-groq` provides `ChatGroq`, the `BaseChatModel` for Groq, FeedGap's default provider.
"""

from langchain_core.language_models import BaseChatModel
from langchain_groq import ChatGroq

from feedgap.config.errors import ConfigError
from feedgap.config.model_ref import ModelRef
from feedgap.config.roles import Role
from feedgap.config.settings import Settings

# How long to wait for one reply, in seconds.
TIMEOUT_SECONDS = 60.0

# The client makes no retries of its own: the model gateway retries, so every retry is counted on
# the step and logged (see `gateway/retry.py`).
MAX_RETRIES = 0

# The longest reply one call may produce, in tokens. This bounds the cost of a call.
MAX_OUTPUT_TOKENS = 1024

# Temperature 0 asks for the most likely reply every time, so a simulation repeats as far as the
# provider allows. ChatGroq sends 1e-8 instead of exactly 0 (a Groq API workaround).
TEMPERATURE = 0

# Providers the configuration accepts but that have no client yet, and the package to add one.
_PACKAGE_FOR_PROVIDER: dict[str, str] = {
    "openai": "langchain-openai",
    "anthropic": "langchain-anthropic",
    "google": "langchain-google-genai",
}


def chat_model_for(role: Role, settings: Settings) -> BaseChatModel:
    """The chat model the role should use, ready to bind tools to.

    Building it sends no request. Raises `ConfigError` when the role's provider has no client yet.
    """
    model = settings.models[role]
    if model.provider == "groq":
        return _groq(model, settings)
    package = _PACKAGE_FOR_PROVIDER.get(model.provider, f"a LangChain package for {model.provider}")
    raise ConfigError(
        f"The {role.value!r} role uses provider {model.provider!r}, which has no client yet. "
        f"Adding one needs the {package} package; until then, use a groq: model for this role."
    )


def _groq(model: ModelRef, settings: Settings) -> ChatGroq:
    # Stage 0's settings check guarantees a key for every provider in use. The key is a `SecretStr`,
    # so printing the client shows `**********`, never the key.
    return ChatGroq(
        model=model.model_id,
        api_key=settings.api_keys["groq"],
        temperature=TEMPERATURE,
        timeout=TIMEOUT_SECONDS,
        max_retries=MAX_RETRIES,
        max_tokens=MAX_OUTPUT_TOKENS,
    )
