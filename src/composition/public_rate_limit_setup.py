"""The limiter behind the per-client limit of the pre-authentication routes (decisions/public_route_rate_limit.md).

One limiter per process, in memory: the limit is per instance by decision. The web layer wraps it
(`src/web/public_rate_limit.PublicRateLimit`) in the entry modules, which own the web objects.
"""
import time
from typing import Callable

from ..domain.public_route_limits import MAX_TRACKED_CLIENTS
from ..domain.token_bucket import TokenBucketLimiter


def build_public_route_limiter(clock: Callable[[], float] = time.monotonic) -> TokenBucketLimiter:
    return TokenBucketLimiter(clock=clock, max_keys=MAX_TRACKED_CLIENTS)
