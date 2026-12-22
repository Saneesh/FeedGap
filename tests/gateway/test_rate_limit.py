"""Tests for the shared rate limit: requests and tokens in a sliding 60-second window."""

import threading

import pytest
from fake_clock import FakeClock

from feedgap.gateway.rate_limit import RateLimiter


def test_with_two_requests_a_minute_the_third_call_waits_until_the_first_is_a_minute_old() -> None:
    clock = FakeClock()
    limiter = RateLimiter(rpm=2, tpm=1_000_000, clock=clock, sleep=clock.sleep)

    waits = [limiter.acquire(10).wait_seconds for _ in range(3)]

    assert waits[:2] == [0, 0]
    assert waits[2] == pytest.approx(60)
    assert clock.now == pytest.approx(1060)


def test_with_900_of_1000_tokens_used_the_next_call_waits_for_them_to_age() -> None:
    clock = FakeClock()
    limiter = RateLimiter(rpm=100, tpm=1000, clock=clock, sleep=clock.sleep)
    first = limiter.acquire(500)
    clock.now += 20
    second = limiter.acquire(400)
    clock.now += 10

    third = limiter.acquire(300)

    # 900 tokens are in the window; 300 more fit only once the first call's 500 are a minute old,
    # 60 seconds after it started at 1000, so at 1060: 30 seconds from now.
    assert (first.wait_seconds, second.wait_seconds) == (0, 0)
    assert third.wait_seconds == pytest.approx(30)


def test_reported_tokens_replace_the_estimate() -> None:
    clock = FakeClock()
    limiter = RateLimiter(rpm=100, tpm=1000, clock=clock, sleep=clock.sleep)
    ticket = limiter.acquire(900)

    limiter.settle(ticket, 100)

    # The window now holds 100 tokens, so 800 more fit without a wait.
    assert limiter.acquire(800).wait_seconds == 0


def test_unreported_tokens_keep_the_estimate() -> None:
    clock = FakeClock()
    limiter = RateLimiter(rpm=100, tpm=1000, clock=clock, sleep=clock.sleep)
    limiter.settle(limiter.acquire(900), None)

    assert limiter.acquire(800).wait_seconds == pytest.approx(60)


def test_a_call_bigger_than_the_token_limit_waits_for_an_empty_window_not_forever() -> None:
    clock = FakeClock()
    limiter = RateLimiter(rpm=100, tpm=1000, clock=clock, sleep=clock.sleep)
    limiter.acquire(10)

    assert limiter.acquire(5000).wait_seconds == pytest.approx(60)


def test_four_threads_at_once_never_pass_the_request_limit() -> None:
    clock = FakeClock()
    limiter = RateLimiter(rpm=3, tpm=1_000_000, clock=clock, sleep=clock.sleep)
    granted: list[float] = []
    lock = threading.Lock()

    def calls() -> None:
        for _ in range(5):
            limiter.acquire(1)
            with lock:
                granted.append(clock())

    threads = [threading.Thread(target=calls) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(granted) == 20
    # In every 60-second window starting at a grant, at most 3 grants.
    for start in granted:
        assert sum(start <= moment < start + 60 for moment in granted) <= 3


def test_a_request_that_fits_is_granted_even_when_the_clock_moves_on_between_reads() -> None:
    # A real clock has moved on a little every time it is read. A request that fits must still be
    # granted at once, not wait for an instant that is always just past.
    ticks = iter(range(1_000_000))
    slept: list[float] = []

    def ticking_clock() -> float:
        return next(ticks) * 1e-6

    limiter = RateLimiter(rpm=30, tpm=8000, clock=ticking_clock, sleep=slept.append)

    ticket = limiter.acquire(100)

    assert ticket.wait_seconds == 0
    assert slept == []
