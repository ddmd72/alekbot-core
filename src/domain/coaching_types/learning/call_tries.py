"""When the review of a course's sent call is tried, and tried again (COACHING_PLATFORM_RFC §5.6.2). Pure.

Three tries within a quarter of an hour, since what fails a run seldom passes within seconds. When none of them came to
its end the call is marked unread (`call_unread.py`), and the bot tries again by itself: at the next of `LATE_HOURS` on the
learner's clock that is an hour away or more, `MAX_LATE_TRIES` times, so for about a day. The hours are of the learner's
waking day, since a review that comes through answers them in the channel, and in most weeks one of them lies before the next
lesson and before the day's message, whatever hour the call failed at. Each try is the task it was from the start, queued
by the failed one with its number and a schedule time.

| Number of the try | When |
|---|---|
| 1 | when the call is sent |
| 2, 3 | `RETRY_DELAYS_S` after the one before failed |
| 4 to `LAST_TRY` | the late ones |

A call the learner sends again while it is unread gets try `MAX_REVIEW_TRIES` at once: its failure is followed by the late
tries, unless those of the first sending are still to come.

Public interface:
    RETRY_DELAYS_S, MAX_REVIEW_TRIES, LATE_HOURS, MAX_LATE_TRIES, LAST_TRY
    REVIEW_EXECUTION                                            what try 1 runs on in place of the project's setting
    late_tries(now, zone, count) -> Tuple[datetime, ...]        the next `count` of them, each in the learner's zone
    next_try_in(attempt, now, zone) -> int                      the seconds from now to the try after `attempt`; `zone` None:
                                                                not known, and a late try waits a day, for an hour
                                                                at which the learner was awake
    tried_until(attempt, now, zone) -> date                     the learner's day of the last try after `attempt`
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Final, List, Optional, Tuple

from ...local_time import local_moment
from ...project import ProjectExecutionSetting
from ...user import PerformanceTier

RETRY_DELAYS_S: Final[Tuple[int, ...]] = (120, 780)         # after the first failure, after the second
MAX_REVIEW_TRIES: Final[int] = len(RETRY_DELAYS_S) + 1
LATE_HOURS: Final[Tuple[int, ...]] = (8, 13, 18)
MAX_LATE_TRIES: Final[int] = 3
LAST_TRY: Final[int] = MAX_REVIEW_TRIES + MAX_LATE_TRIES
# Try 1 alone: a call comes at any hour, so its review cannot count on the project's warm cache, and a cold start
# is cheaper here (decisions/course_call_review_on_openai.md). A later try runs on the project's own setting.
REVIEW_EXECUTION: Final[ProjectExecutionSetting] = ProjectExecutionSetting(
    provider="openai", tier=PerformanceTier.PERFORMANCE, thinking_effort="high")
_APART: Final[timedelta] = timedelta(hours=1)
_A_DAY_S: Final[int] = 24 * 60 * 60


def late_tries(now: datetime, zone: str, count: int) -> Tuple[datetime, ...]:
    local = local_moment(now, zone)
    found: List[datetime] = []
    day = local.date()
    while len(found) < count:
        for hour in LATE_HOURS:
            at = datetime.combine(day, time(hour), tzinfo=local.tzinfo)
            if at.astimezone(timezone.utc) >= now + _APART and len(found) < count:
                found.append(at)
        day += timedelta(days=1)
    return tuple(found)


def next_try_in(attempt: int, now: datetime, zone: Optional[str]) -> int:
    if attempt < MAX_REVIEW_TRIES:
        return RETRY_DELAYS_S[attempt - 1]
    if zone is None:
        return _A_DAY_S
    return int((late_tries(now, zone, 1)[0].astimezone(timezone.utc) - now).total_seconds())


def tried_until(attempt: int, now: datetime, zone: str) -> date:
    return late_tries(now, zone, LAST_TRY - max(attempt, MAX_REVIEW_TRIES))[-1].date()
