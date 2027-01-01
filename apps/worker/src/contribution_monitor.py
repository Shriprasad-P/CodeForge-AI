"""Opt-in background read-only contribution monitoring within the worker."""
import asyncio

from app.core.logging import get_logger
from app.db.redis import get_redis
from app.services.contribution_monitor import poll_one
from app.services.github_client import GitHubClient

logger = get_logger(__name__)
THROTTLE_KEY = "agentdock:contribution-monitor:read-budget"
COOLDOWN_KEY = "agentdock:contribution-monitor:cooldown"


async def monitor_loop() -> None:
    while True:
        try:
            redis = get_redis()
            # Shared budget across worker replicas, leaving room for interactive
            # unauthenticated GitHub reads. A rate-limit response pauses all polls.
            if not await redis.get(COOLDOWN_KEY) and await redis.set(THROTTLE_KEY, "1", nx=True, ex=120):
                result = await poll_one(GitHubClient())
                if result == "rate_limited":
                    await redis.set(COOLDOWN_KEY, "1", ex=3600)
        except Exception:
            logger.warning("contribution.monitor_unavailable", retryable=True)
        await asyncio.sleep(30)
