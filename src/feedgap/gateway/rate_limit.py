"""The shared rate limit: requests and tokens per minute, across every run in the process.

Groq's free tier limits both requests a minute and tokens a minute, and the token limit is the
tighter one (8000 tokens a minute is about six shopper calls). A sliding window keeps, for each
request of the last 60 seconds, when it started and how many tokens it used. Before a request it
waits until one more request, and its estimated tokens, fit in the window.

The estimate is replaced by the tokens the provider reports once the reply arrives (`settle`). One
lock guards the window, so parallel runs share it safely; the wait happens outside the lock.
"""

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

WINDOW_SECONDS = 60.0


@dataclass
class _Entry:
    """One request in the window. Not frozen: `settle` replaces the estimate with the report."""

    started: float
    tokens: int


@dataclass(frozen=True)
class Ticket:
    """A granted request: how long it waited, and its place in the window for `settle`."""

    wait_seconds: float
    entry: _Entry


class RateLimiter:
    """Keeps requests within `rpm` a minute and tokens within `tpm` a minute.

    `clock` must be monotonic (it never goes back), as `time.monotonic` is. Tests pass a fake clock
    whose `sleep` moves time on, so they never wait.
    """

    def __init__(
        self,
        *,
        rpm: int,
        tpm: int,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._rpm = rpm
        self._tpm = tpm
        self._clock = clock
        self._sleep = sleep
        self._window: list[_Entry] = []
        self._lock = threading.Lock()

    def acquire(self, estimated_tokens: int) -> Ticket:
        """Wait until a request of `estimated_tokens` fits, then count it. Returns the wait."""
        waited = 0.0
        while True:
            with self._lock:
                now = self._clock()
                self._forget_before(now - WINDOW_SECONDS)
                ready_at = self._ready_at(estimated_tokens, now)
                if ready_at <= now:
                    entry = _Entry(started=now, tokens=estimated_tokens)
                    self._window.append(entry)
                    return Ticket(wait_seconds=waited, entry=entry)
            # Sleep outside the lock, so other runs can check the window meanwhile. Another run
            # may take the room first; the loop then checks again.
            self._sleep(ready_at - now)
            waited += ready_at - now

    def settle(self, ticket: Ticket, reported_tokens: int | None) -> None:
        """Replace a request's estimate with the tokens the provider reported, when it did."""
        if reported_tokens is None:
            return
        with self._lock:
            ticket.entry.tokens = reported_tokens

    def _forget_before(self, cutoff: float) -> None:
        self._window = [entry for entry in self._window if entry.started > cutoff]

    def _ready_at(self, estimated_tokens: int, now: float) -> float:
        """The earliest time the request fits, given the window as it is (oldest first).

        `now` is the one clock reading of this check: reading the clock again would give a later
        time, and a request that fits would always look as if it had to wait a moment.
        """
        times = [now]
        extra_requests = len(self._window) + 1 - self._rpm
        if extra_requests > 0:
            times.append(self._window[extra_requests - 1].started + WINDOW_SECONDS)
        used = sum(entry.tokens for entry in self._window)
        # A request bigger than the whole limit can never fit beside others; it waits for an
        # empty window instead of forever.
        too_many = used if estimated_tokens > self._tpm else used + estimated_tokens - self._tpm
        freed = 0
        for entry in self._window:
            if freed >= too_many:
                break
            freed += entry.tokens
            times.append(entry.started + WINDOW_SECONDS)
        return max(times)
