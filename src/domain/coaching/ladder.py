"""The silence ladder (COACHING_PLATFORM_RFC §5.4.5; ruling 9, PP-12; `day.ladder`), moved from Learning's PoC
(`learning_silence`) and neutralised. Pure: stdlib and domain.

A client who goes quiet is neither buried in messages nor forgotten: the daily message gets smaller once the silence
passes the ladder's first step, one comeback line comes on its second, then nothing until they are back. The type
composes "smaller" from its provider's `smaller` items.

Silence counts client days with no inbound contact (any `contact_in`), from the latest of their last active day and
the last span's first active day (`resumes_on` or `ended_on`), so a pause's days are never silent days; after a dated
pause the ladder restarts from the welcome, ladder day 0. With no known contact and no ended span there is no silence
and no ladder, as in the PoC (the RFC is silent on it). A contact before the programme's first day is not counted.

Timing, the PoC's (`day.ladder` (2, 7)): smaller after two full silent days (on the third day after the last active
day; after the welcome, which is itself silent, on day 2), the comeback line on day 7 counted from the anchor day,
quiet past it.

Public interface:
    LadderStep                                       FULL | SMALLER | COMEBACK | QUIET
    Silence(days, since_welcome)                     days since the anchor, and whether the anchor is a welcome
    silence(day, contact_days, spans, start_on)      the silence of `day`, None with nothing to count from
    ladder_step(silence, ladder)                     the step for that day under `day.ladder` (FULL for None)
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Iterable, Optional, Tuple

from .breaks import PauseSpan, span_end


class LadderStep(str, Enum):
    FULL = "full"
    SMALLER = "smaller"
    COMEBACK = "comeback"
    QUIET = "quiet"


@dataclass(frozen=True)
class Silence:
    days: int
    since_welcome: bool = False


def silence(day: date, contact_days: Iterable[date], spans: Iterable[PauseSpan],
            start_on: date) -> Optional[Silence]:
    """Days from the anchor (the latest active day, or a span's end on or before `day`) to `day`; on one day an
    active day outranks the welcome. None with neither."""
    active = max((d for d in contact_days if start_on <= d <= day), default=None)
    welcome = max((e for e in (span_end(s) for s in spans) if e is not None and e <= day), default=None)
    if welcome is not None and (active is None or welcome > active):
        return Silence((day - welcome).days, since_welcome=True)
    if active is None:
        # Open question for the owner: no inbound contact yet means no ladder, as in the PoC (§5.4.5 is silent).
        return None
    return Silence((day - active).days)


def ladder_step(quiet: Optional[Silence], ladder: Tuple[int, int]) -> LadderStep:
    if quiet is None:
        return LadderStep.FULL
    smaller_after, comeback_on = ladder
    # Open question for the owner: the RFC says both "smaller after two silent days" and, from the welcome, "smaller on
    # day 2" (§5.4.5); until he rules, the PoC's timing holds: the anchor's own day is silent only when it is a welcome.
    silent_days = quiet.days if quiet.since_welcome else quiet.days - 1
    if quiet.days > comeback_on:
        return LadderStep.QUIET
    if quiet.days == comeback_on:
        return LadderStep.COMEBACK
    if silent_days >= smaller_after:
        return LadderStep.SMALLER
    return LadderStep.FULL
