"""Build a chat model client for a pipeline role.

Every agent in FeedGap asks this module for its model, by role ("persona", "critic", ...). The
agent never names a provider or a model itself, so changing which model the shopper uses is a
configuration change (stage 0's `FEEDGAP_MODEL_PERSONA`), not a code change.

Libraries used here:
- `langchain-core` defines `BaseChatModel`, the provider-neutral interface every chat model follows.
  Our agent loop is written against that interface, so it works with any provider's model, and with
  the scripted fake model the tests use.
- `langchain-groq` provides `ChatGroq`, the `BaseChatModel` for Groq's API, FeedGap's default
  provider.
"""

# `from X import Y` brings one name from a module into this file.
from langchain_core.language_models import BaseChatModel
from langchain_groq import ChatGroq

from feedgap.config.errors import ConfigError
from feedgap.config.model_ref import ModelRef
from feedgap.config.roles import Role
from feedgap.config.settings import Settings

# Constants: names in CAPITALS are, by convention, values that never change while the program runs.
# Python doesn't enforce this; it's a signal to the reader.

# How long to wait for one reply before giving up, in seconds.
TIMEOUT_SECONDS = 60.0

# How many times the client itself retries a failed request (for example a rate limit) before the
# error reaches our agent loop. Rate limiting across many runs is stage 5's job.
MAX_RETRIES = 2

# The longest reply, in tokens, a single call may produce. This bounds the cost of one call.
MAX_OUTPUT_TOKENS = 1024

# Providers the configuration accepts but that have no client yet, mapped to the package that would
# add one. `dict[str, str]` is a type hint: a dictionary whose keys and values are strings.
_PACKAGE_FOR_PROVIDER: dict[str, str] = {
    "openai": "langchain-openai",
    "anthropic": "langchain-anthropic",
    "google": "langchain-google-genai",
}


def chat_model_for(role: Role, settings: Settings) -> BaseChatModel:
    """The chat model the given role should use, ready to bind tools to.

    Building the client sends no request: the first request happens when the agent calls it.
    Raises `ConfigError` when the role's provider has no client in this version of FeedGap.
    """
    # `settings.models` maps every role to its model: its own override, or the default model.
    model = settings.models[role]
    if model.provider == "groq":
        return _groq(model, settings)
    # An f-string (f"...") fills in the values inside {braces}. `!r` shows a value the way Python
    # would write it, with quotes, which makes names stand out in error messages.
    package = _PACKAGE_FOR_PROVIDER.get(model.provider, f"a LangChain package for {model.provider}")
    raise ConfigError(
        f"The {role.value!r} role uses provider {model.provider!r}, which has no client yet. "
        f"Adding one needs the {package} package; until then, use a groq: model for this role."
    )


def _groq(model: ModelRef, settings: Settings) -> ChatGroq:
    # A leading underscore marks a function as internal to this module: other modules shouldn't call
    # it. Like CAPITALS for constants, it's a convention, not a rule Python enforces.
    #
    # Stage 0's settings check guarantees a key for every provider in use, so the key is there.
    # `SecretStr` keeps it hidden: printing the client shows `**********`, never the key itself.
    key = settings.api_keys["groq"]
    return ChatGroq(
        model=model.model_id,
        api_key=key,
        # Temperature 0 asks for the most likely reply every time, so the same request gives the
        # same answer as far as the provider allows. A simulation should be as repeatable as it can.
        # (ChatGroq quietly sends 1e-8 instead of exactly 0, a workaround for Groq's API.)
        temperature=0,
        timeout=TIMEOUT_SECONDS,
        max_retries=MAX_RETRIES,
        max_tokens=MAX_OUTPUT_TOKENS,
    )
