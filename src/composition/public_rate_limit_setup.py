"""The limiters behind the limit of the pre-authentication routes (decisions/public_route_rate_limit.md).

Two per process, in memory (the limit is per instance by decision): the per-client buckets, and the all-clients
ceilings, kept apart so a flood of distinct clients can never evict an all-clients bucket. The web layer wraps them
(`src/web/public_rate_limit.install_public_rate_limit`) in the entry modules, which own the web objects.
"""
import time
from typing import Callable

from ..domain.public_route_limits import ALL_CLIENTS_LIMITS, MAX_TRACKED_CLIENTS
from ..domain.token_bucket import TokenBucketLimiter


def build_public_route_limiter(clock: Callable[[], float] = time.monotonic) -> TokenBucketLimiter:
    return TokenBucketLimiter(clock=clock, max_keys=MAX_TRACKED_CLIENTS)


def build_all_clients_route_limiter(clock: Callable[[], float] = time.monotonic) -> TokenBucketLimiter:
    return TokenBucketLimiter(clock=clock, max_keys=len(ALL_CLIENTS_LIMITS))
