"""When an open Learning lesson lapses (owner 2026-12-17). Pure: stdlib only.

A lesson works only in its rhythm, so after a break it starts again. It lapses on the learner's turn when, since their
previous owner turn, either
- the pause reached the idle fold's delay: the turn started that delay or more ago, the delay the fold scheduler gave
  that turn (`ProjectFoldScheduler.idle_delay_s` over the turn's stored request frame), so the lesson lapses with the
  same pause that folds the session; or
- the owner cut the session: `$new`, or `$project off` before a new binding (`ProjectSessionState
  .restarted_since_owner_turn`).
A cut by the prompt's size never lapses it. Nothing about the lesson is stored: the facts come from the project's
session record each turn.

Public interface:
    LessonPause(previous_owner_turn_at=None, idle_delay=None, restarted=False, unread=False)
    lesson_lapsed(pause, now) -> bool
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional


@dataclass(frozen=True)
class LessonPause:
    """What the session record says since the previous owner turn: its start mark (None: none stored), the idle fold's
    delay after it (None: not known), whether the owner cut the session since it, and `unread`: the pause could not be
    read this run (a failed or missing read), which the Learning state says instead of staying silent about the lapse."""
    previous_owner_turn_at: Optional[datetime] = None
    idle_delay: Optional[timedelta] = None
    restarted: bool = False
    unread: bool = False


def lesson_lapsed(pause: LessonPause, now: datetime) -> bool:
    """Whether an open lesson lapsed on the turn starting at `now` (module docstring). An unknown delay or start mark
    lapses nothing by the pause."""
    if pause.restarted:
        return True
    if pause.previous_owner_turn_at is None or pause.idle_delay is None:
        return False
    return _utc(now) - _utc(pause.previous_owner_turn_at) >= pause.idle_delay


def _utc(at: datetime) -> datetime:
    """A naive instant read as UTC (a stored mark is UTC), so an aware and a naive one compare."""
    return at.replace(tzinfo=timezone.utc) if at.tzinfo is None else at
