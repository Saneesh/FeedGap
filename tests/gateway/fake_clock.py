"""A clock and sleep for rate-limit tests: sleeping moves the clock on instead of waiting.

Safe to share between threads: each read and each sleep holds a lock.
"""

import threading
import time


class FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start
        self.slept: list[float] = []
        self._lock = threading.Lock()

    def __call__(self) -> float:
        with self._lock:
            return self.now

    def sleep(self, seconds: float) -> None:
        with self._lock:
            self.slept.append(seconds)
            self.now += seconds
        # Let other threads run, as a real sleep would; this returns at once.
        time.sleep(0)
