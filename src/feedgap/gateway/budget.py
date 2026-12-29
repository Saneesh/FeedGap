"""The run budget: the most one run may spend, checked before each model call.

A call's cost is only known after its reply, so the check uses the most the call *could* cost: its
estimated input tokens plus the output cap, at the model's prices. A call that could take the run
past its cap is never sent. This errs on the safe side: a run may stop a little before its cap,
never after it.
"""

import threading
from collections.abc import Sequence
from decimal import Decimal

from langchain_core.messages import BaseMessage

from feedgap.gateway.estimate import estimated_input_tokens
from feedgap.pricing.prices import ModelPrice

MILLION = Decimal(1_000_000)


class BudgetReached(Exception):
    """The next call could take the run past its cap, so it wasn't made."""

    def __init__(self, *, spent: Decimal, most_next_call: Decimal, cap: Decimal) -> None:
        super().__init__(
            f"The run budget of ${cap} is reached: ${spent} spent, and the next call could cost "
            f"up to ${most_next_call:.6f}."
        )
        self.spent = spent
        self.most_next_call = most_next_call
        self.cap = cap


def most_call_cost(
    messages: Sequence[BaseMessage],
    *,
    tools_chars: int,
    max_output_tokens: int,
    price: ModelPrice,
    image_tokens: int | None = None,
) -> Decimal:
    """The most a call could cost: its estimated input plus the output cap, at full input price.

    Cached input is cheaper, but which input the provider will find in its cache isn't known before
    the call, so the full price is the safe bound. `image_tokens` is what one image counts as on the
    call's model (see `estimate.py`).
    """
    input_tokens = estimated_input_tokens(
        messages, tools_chars=tools_chars, image_tokens=image_tokens
    )
    return (input_tokens * price.input + max_output_tokens * price.output) / MILLION


class RunBudget:
    """Each run's spending against one cap, shared by the runs of a process.

    Spending is kept per run ID, so parallel runs each get the whole cap. A lock guards the ledger
    because the swarm's runs call the gateway from several threads at once.
    """

    def __init__(self, cap: Decimal) -> None:
        self.cap = cap
        self._spent: dict[str, Decimal] = {}
        self._lock = threading.Lock()

    def check(self, run_id: str, most_next_call: Decimal) -> None:
        """Raise `BudgetReached` if the run's spending plus `most_next_call` would pass the cap."""
        spent = self.spent(run_id)
        if spent + most_next_call > self.cap:
            raise BudgetReached(spent=spent, most_next_call=most_next_call, cap=self.cap)

    def add(self, run_id: str, cost: Decimal) -> None:
        """Record what a call cost."""
        with self._lock:
            self._spent[run_id] = self._spent.get(run_id, Decimal(0)) + cost

    def spent(self, run_id: str) -> Decimal:
        """What the run has spent so far."""
        with self._lock:
            return self._spent.get(run_id, Decimal(0))
