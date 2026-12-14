"""TokenBucketLimiter: per-key token buckets in bounded memory (decisions/public_route_rate_limit.md).

Public interface:
    BucketRate(burst, refill_per_s)                 one bucket's shape: `burst` calls at once, then `refill_per_s`
    Refusal(retry_after_s, first)                   a refused call: seconds until one call fits; `first` is True for
                                                    the first refusal since the key was last allowed (one log line
                                                    per streak, not one per refused call)
    TokenBucketLimiter(*, clock, max_keys)
        .take(key, rate) -> Optional[Refusal]       one call under `key`: None = allowed (a token spent)
        len(limiter)                                keys tracked now

Memory stays bounded two ways. A bucket idle long enough to have refilled is identical to a fresh one, so dropping it
loses nothing: the least recently used buckets are dropped while they are full again. And above `max_keys` the least
recently used bucket is dropped whatever its state, so a flood of distinct clients cannot grow memory without bound;
a dropped bucket only means its client starts again from a full burst.

`clock` returns monotonic seconds (a test passes a fake). Pure and synchronous: no I/O, no await inside `take`.
The module holds the limiter and its two value objects on purpose: they are one interface.
"""
from collections import OrderedDict
from dataclasses import dataclass
from typing import Callable, Hashable, List, Optional


@dataclass(frozen=True)
class BucketRate:
    burst: int
    refill_per_s: float

    def __post_init__(self) -> None:
        if self.burst < 1 or self.refill_per_s <= 0:
            raise ValueError("a bucket needs burst >= 1 and refill_per_s > 0")

    @property
    def full_after_s(self) -> float:
        """Seconds an empty bucket takes to refill completely."""
        return self.burst / self.refill_per_s


@dataclass(frozen=True)
class Refusal:
    retry_after_s: float
    first: bool


class _Bucket:
    __slots__ = ("tokens", "at", "full_after_s", "refused")

    def __init__(self, tokens: float, at: float, full_after_s: float) -> None:
        self.tokens = tokens
        self.at = at
        self.full_after_s = full_after_s
        self.refused = False


class TokenBucketLimiter:
    def __init__(self, *, clock: Callable[[], float], max_keys: int) -> None:
        if max_keys < 1:
            raise ValueError("max_keys must be >= 1")
        self._clock = clock
        self._max_keys = max_keys
        self._buckets: "OrderedDict[Hashable, _Bucket]" = OrderedDict()   # least recently used first

    def __len__(self) -> int:
        return len(self._buckets)

    def take(self, key: Hashable, rate: BucketRate) -> Optional[Refusal]:
        now = self._clock()
        self._drop_refilled(now)
        bucket = self._buckets.get(key)
        if bucket is None:
            while len(self._buckets) >= self._max_keys:
                self._buckets.popitem(last=False)
            bucket = _Bucket(float(rate.burst), now, rate.full_after_s)
            self._buckets[key] = bucket
        else:
            self._buckets.move_to_end(key)
            elapsed = max(0.0, now - bucket.at)
            bucket.tokens = min(float(rate.burst), bucket.tokens + elapsed * rate.refill_per_s)
            bucket.at = now
            bucket.full_after_s = rate.full_after_s
        if bucket.tokens >= 1.0:
            bucket.tokens -= 1.0
            bucket.refused = False
            return None
        first = not bucket.refused
        bucket.refused = True
        return Refusal(retry_after_s=(1.0 - bucket.tokens) / rate.refill_per_s, first=first)

    def _drop_refilled(self, now: float) -> None:
        """Drop the least recently used buckets while each has refilled since its last call (lossless)."""
        stale: List[Hashable] = []
        for key, bucket in self._buckets.items():
            if now - bucket.at < bucket.full_after_s:
                break
            stale.append(key)
        for key in stale:
            del self._buckets[key]
