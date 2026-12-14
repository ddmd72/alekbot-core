"""TokenBucketLimiter: burst, refill, retry time, one log per refusal streak, lossless eviction and the key cap."""
import pytest

from src.domain.token_bucket import BucketRate, TokenBucketLimiter


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


RATE = BucketRate(burst=3, refill_per_s=0.5)   # 3 at once, one more every 2 s, full again after 6 s


def _limiter(max_keys: int = 100):
    clock = Clock()
    return TokenBucketLimiter(clock=clock, max_keys=max_keys), clock


def test_the_burst_passes_and_the_next_call_is_refused_with_the_time_to_one_token():
    limiter, _ = _limiter()
    assert [limiter.take("a", RATE) for _ in range(3)] == [None, None, None]
    refusal = limiter.take("a", RATE)
    assert refusal is not None and refusal.retry_after_s == pytest.approx(2.0)


def test_tokens_refill_at_the_rate_and_never_above_the_burst():
    limiter, clock = _limiter()
    for _ in range(3):
        limiter.take("a", RATE)
    clock.now += 2.0
    assert limiter.take("a", RATE) is None
    assert limiter.take("a", RATE) is not None
    clock.now += 3600
    assert [limiter.take("a", RATE) for _ in range(4)][:3] == [None, None, None]
    assert limiter.take("a", RATE) is not None


def test_a_refused_call_spends_nothing_and_the_retry_time_shrinks():
    limiter, clock = _limiter()
    for _ in range(3):
        limiter.take("a", RATE)
    clock.now += 1.0
    refusal = limiter.take("a", RATE)
    assert refusal is not None and refusal.retry_after_s == pytest.approx(1.0)
    clock.now += 1.0
    assert limiter.take("a", RATE) is None


def test_only_the_first_refusal_of_a_streak_is_marked_first():
    limiter, clock = _limiter()
    for _ in range(3):
        limiter.take("a", RATE)
    firsts = [limiter.take("a", RATE).first for _ in range(3)]
    assert firsts == [True, False, False]
    clock.now += 2.0
    assert limiter.take("a", RATE) is None       # allowed again: the streak ends
    assert limiter.take("a", RATE).first is True


def test_keys_and_rates_keep_separate_buckets():
    limiter, _ = _limiter()
    for _ in range(3):
        limiter.take("a", RATE)
    assert limiter.take("a", RATE) is not None
    assert limiter.take("b", RATE) is None
    assert limiter.take(("other", "a"), RATE) is None


def test_a_bucket_that_has_refilled_is_dropped_and_a_partial_one_is_kept():
    limiter, clock = _limiter()
    limiter.take("idle", RATE)
    clock.now += 5.0
    limiter.take("recent", RATE)
    clock.now += 1.0                            # "idle" untouched for 6 s: full again
    limiter.take("third", RATE)
    assert len(limiter) == 2                    # "recent" (1 s old) and "third"


def test_the_key_cap_drops_the_least_recently_used_bucket():
    limiter, _ = _limiter(max_keys=2)
    for _ in range(3):
        limiter.take("a", RATE)
    limiter.take("b", RATE)
    limiter.take("c", RATE)                     # over the cap: "a", the least recently used, goes
    assert len(limiter) == 2
    assert limiter.take("a", RATE) is None      # forgotten: a fresh burst
    assert len(limiter) == 2


def test_a_flood_of_distinct_keys_never_grows_past_the_cap():
    limiter, _ = _limiter(max_keys=50)
    for n in range(1000):
        limiter.take(f"203.0.113.{n % 256}/{n}", RATE)
    assert len(limiter) == 50


@pytest.mark.parametrize("burst,refill", [(0, 1.0), (1, 0.0), (1, -1.0)])
def test_a_rate_that_never_allows_a_call_is_refused(burst, refill):
    with pytest.raises(ValueError):
        BucketRate(burst=burst, refill_per_s=refill)
