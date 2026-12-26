"""One rule for a project owner turn's prompt cache: when the keep-alive pings it and when the idle fold runs
(docs/04_solution_strategy/decisions/project_cache_keepalive.md). Pure: stdlib and domain only.

Why one rule. The keep-alive pings keep the turn's cached prefix warm so the next owner turn, and the idle fold that
resends the same stored frame, read it instead of writing it again. The ping chain and the fold delay were two numbers
set apart (a two-hour chain, a fold at a fixed 2 h 05 min), and they drifted: on Claude the second ping kept the cache
to 2 h 50 while the fold had already run at 2 h 05, a ping paid for nothing; on OpenAI the fold had five minutes before
the cache cooled. Here both come from the provider's cache lifetime, so they cannot drift apart again.

Which runs it holds for. A write that is kept long costs more, so a project's prompt is kept only for a talk that may go
on (`project_cache_lifetime`): the owner's turn, and a run that posts something they may answer (the day's message). A
run no talk follows (a plan run, a call's review, the fold) writes to the short cache and still reads what a kept run
wrote. The plan checker writes to it too; its prompt is its own, so it reads nothing of theirs.

Public interface:
    project_cache_lifetime(talk_follows) -> CacheLifetime
    CACHE_WINDOW_S, FOLD_MARGIN_S, PING_LEAD_S
    CacheSchedule(ping_offsets_s, fold_offset_s)                 # a NamedTuple
    project_cache_schedule(ttl_s, interval_s, keepalive_on) -> CacheSchedule
    cache_ttl_s(interval_s) -> int                               # the lifetime an adapter's keep-alive interval implies
"""
from typing import Final, NamedTuple, Tuple

from .llm import CacheLifetime

# W: how long after a turn the talk may go on from the project's cache is worth keeping warm (owner decision 2026-12-03: "2 hours of
# pause covers 99 percent of the cases"). The chain never pings to keep the cache past it.
CACHE_WINDOW_S: Final[int] = 2 * 60 * 60
# M: how long before the last read's cache cools the idle fold runs, so it reads the prefix warm with room for the
# fold task's queue delay.
FOLD_MARGIN_S: Final[int] = 10 * 60
# How much earlier than the cache's lifetime a ping is sent: the ping task's queue delay and the read's own time. Every
# adapter's keep-alive interval is its lifetime less this lead (`LLMPort.cache_keepalive_s`), so the lifetime is the
# interval plus the lead (`cache_ttl_s`).
PING_LEAD_S: Final[int] = 5 * 60


def project_cache_lifetime(talk_follows: bool) -> CacheLifetime:
    """The lifetime class of a project run's cache writes: `LONG` when the talk may go on from the run, else `STANDARD`."""
    return CacheLifetime.LONG if talk_follows else CacheLifetime.STANDARD


class CacheSchedule(NamedTuple):
    """Offsets in seconds from the turn that schedules the work: each ping's, in order, and the idle fold's."""
    ping_offsets_s: Tuple[int, ...]
    fold_offset_s: int


def project_cache_schedule(ttl_s: int, interval_s: int, keepalive_on: bool) -> CacheSchedule:
    """The pings and the idle fold of one owner turn, for a provider whose cache lives `ttl_s` after its last read and
    is pinged `interval_s` after that read.

    The owner turn's own request is the first read (at 0), so the cache cools at e = `ttl_s`. While e falls before the
    window less the margin (W - M), one more ping is worth sending: it goes `interval_s` after the last read, and being
    a read itself it moves e to its own time plus `ttl_s`. Once e reaches W - M the chain stops: a further ping would
    keep the cache past the window for a fold that runs before it. The idle fold runs at e - M, the margin before the
    cache the last read kept warm cools. With the keep-alive off nothing is pinged and the fold runs at `ttl_s` - M.

    Claude (one hour, pinged at 55 minutes): one ping at 0:55, warm to 1:55, fold at 1:45. OpenAI (30 minutes, pinged
    at 25): pings at 0:25, 0:50, 1:15 and 1:40, warm to 2:10, fold at 2:00. Off: the fold at 0:50 and 0:20.

    Raises ValueError unless 0 < `interval_s` < `ttl_s`: a ping at or after the lifetime finds the cache gone."""
    if not 0 < interval_s < ttl_s:
        raise ValueError(f"a keep-alive interval must be inside the cache lifetime: interval {interval_s}, ttl {ttl_s}")
    pings = []
    last_read, cools_at = 0, ttl_s
    while keepalive_on and cools_at < CACHE_WINDOW_S - FOLD_MARGIN_S:
        last_read += interval_s
        pings.append(last_read)
        cools_at = last_read + ttl_s
    return CacheSchedule(ping_offsets_s=tuple(pings), fold_offset_s=cools_at - FOLD_MARGIN_S)


def cache_ttl_s(interval_s: int) -> int:
    """The cache lifetime behind an adapter's keep-alive interval (the interval plus `PING_LEAD_S`)."""
    return interval_s + PING_LEAD_S
