"""The run context: which slice of a comparison a run belongs to.

It goes into the run's record, on its run span and on every log line, so runs can be grouped and
filtered by persona, runner, batch and merchant. The gateway's call context (stage 5, group 4) is
this plus the run's ID.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class RunContext:
    """`runner` is `agent` or `workflow`. `persona_id` is None without a persona; `batch_id` and
    `repeat` are None outside a swarm batch."""

    runner: str
    persona_id: str | None
    batch_id: str | None
    repeat: int | None
    merchant_id: str

    def fields(self) -> dict[str, str | int]:
        """The values the run has, by name, for span metadata and log lines. A value the run
        doesn't have is left out rather than sent as null."""
        values = {
            "persona_id": self.persona_id,
            "runner": self.runner,
            "batch_id": self.batch_id,
            "repeat": self.repeat,
            "merchant_id": self.merchant_id,
        }
        return {name: value for name, value in values.items() if value is not None}
