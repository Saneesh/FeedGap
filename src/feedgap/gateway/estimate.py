"""The most a call could use, estimated before it is sent, for the rate limit and the budget.

Input tokens are estimated at one per three characters of the messages (as LangChain serialises
them) and the tool schemas. English text averages about four characters a token, so the estimate
errs high, which is the safe side for both a limit and a cap. A tokenizer would be exact, but there
is one per model family, and a safe estimate is all either check needs.
"""

import json
import math
from collections.abc import Sequence

from langchain_core.messages import BaseMessage, messages_to_dict

CHARS_PER_TOKEN = 3


def estimated_input_tokens(messages: Sequence[BaseMessage], *, tools_chars: int) -> int:
    """The input tokens a call with `messages` and tool schemas of `tools_chars` may use."""
    # `messages_to_dict` is langchain-core's own serialisation of messages, tool calls included.
    text = json.dumps(messages_to_dict(messages), ensure_ascii=False)
    return math.ceil((len(text) + tools_chars) / CHARS_PER_TOKEN)
