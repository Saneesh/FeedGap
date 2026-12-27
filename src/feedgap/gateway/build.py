"""Build the gateway a command uses from the gateway settings."""

from feedgap.gateway.budget import RunBudget
from feedgap.gateway.cache import ResponseCache
from feedgap.gateway.gateway import Gateway, ReplyHook
from feedgap.gateway.rate_limit import RateLimiter
from feedgap.gateway.retry import RetryPolicy
from feedgap.gateway.settings import GatewaySettings


def build_gateway(settings: GatewaySettings, *, on_reply: ReplyHook | None = None) -> Gateway:
    """A gateway with retries, the shared rate limit, the cache (unless off) and the run cap.
    `on_reply`, if given, is told of every reply with its cache key."""
    return Gateway(
        retry=RetryPolicy(retries=settings.retries, max_wait_seconds=settings.max_wait_seconds),
        limiter=RateLimiter(rpm=settings.rate_rpm, tpm=settings.rate_tpm),
        cache=ResponseCache(settings.cache_path) if settings.cache else None,
        budget=RunBudget(settings.run_budget),
        on_reply=on_reply,
    )
