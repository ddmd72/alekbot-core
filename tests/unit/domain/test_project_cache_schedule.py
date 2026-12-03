"""The one rule behind a project owner turn's keep-alive pings and its idle fold (`project_cache_schedule`;
decisions/project_cache_keepalive.md). Offsets in seconds from the owner turn."""
import pytest

from src.domain.project_cache_schedule import (
    CACHE_WINDOW_S,
    FOLD_MARGIN_S,
    PING_LEAD_S,
    CacheSchedule,
    cache_ttl_s,
    project_cache_schedule,
)

MIN = 60


@pytest.mark.parametrize("ttl, interval, keepalive_on, pings, fold", [
    (60 * MIN, 55 * MIN, True, (55 * MIN,), 105 * MIN),                                  # Claude: warm to 1:55
    (30 * MIN, 25 * MIN, True, (25 * MIN, 50 * MIN, 75 * MIN, 100 * MIN), 120 * MIN),    # OpenAI: warm to 2:10
    (60 * MIN, 55 * MIN, False, (), 50 * MIN),                                           # Claude, keep-alive off
    (30 * MIN, 25 * MIN, False, (), 20 * MIN),                                           # OpenAI, keep-alive off
])
def test_the_schedule_of_each_provider_and_switch(ttl, interval, keepalive_on, pings, fold):
    assert project_cache_schedule(ttl, interval, keepalive_on) == CacheSchedule(ping_offsets_s=pings, fold_offset_s=fold)


def test_the_window_and_the_margin_are_two_hours_and_ten_minutes():
    assert (CACHE_WINDOW_S, FOLD_MARGIN_S, PING_LEAD_S) == (2 * 60 * MIN, 10 * MIN, 5 * MIN)


def test_a_lifetime_that_reaches_the_window_by_itself_gets_no_ping():
    assert project_cache_schedule(110 * MIN, 105 * MIN, True) == CacheSchedule((), 100 * MIN)
    assert project_cache_schedule(110 * MIN - 1, 105 * MIN, True).ping_offsets_s == (105 * MIN,)


def test_the_adapters_intervals_give_back_their_lifetimes():
    from src.adapters.claude_adapter import ClaudeAdapter
    from src.adapters.openai_adapter import OpenAIAdapter
    from src.domain.llm import CacheLifetime
    claude = ClaudeAdapter(api_key="test-key").cache_keepalive_s("claude-opus-5-5", CacheLifetime.LONG)   # 1-hour entry
    openai = OpenAIAdapter(api_key="test-key").cache_keepalive_s("gpt-6.1-sol", CacheLifetime.LONG)      # 30-min retention
    assert claude is not None and openai is not None
    assert (cache_ttl_s(claude), cache_ttl_s(openai)) == (3600, 1800)


@pytest.mark.parametrize("ttl, interval", [(30 * MIN, 30 * MIN), (30 * MIN, 31 * MIN), (30 * MIN, 0)])
def test_an_interval_outside_the_lifetime_is_refused(ttl, interval):
    with pytest.raises(ValueError):
        project_cache_schedule(ttl, interval, True)
