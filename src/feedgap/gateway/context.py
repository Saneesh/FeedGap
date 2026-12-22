"""The call context: who is making a model call, passed with every call to the gateway."""

from dataclasses import dataclass

from feedgap.config.model_ref import ModelRef
from feedgap.shop.run_context import RunContext


@dataclass(frozen=True)
class CallContext:
    """Who is calling: the run and its context, plus the model and its tools.

    The model and the tools' fingerprint are part of what makes two calls the same call, for the
    cache; `tools_chars`, the length of the tool schemas, goes into the call's token estimate. The
    rest labels the call in logs and spans.
    """

    run_id: str
    model: ModelRef
    tools_fingerprint: str
    tools_chars: int
    run: RunContext
