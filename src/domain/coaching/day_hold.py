"""When the day's message waits (COACHING_PLATFORM_RFC §5.4.1): it speaks to a client who is not there, so it does not go
into a talk that is going on. Pure.

| What is going on | Until when it holds the message |
|---|---|
| a sitting of the client day is open | it is closed, or that client day ends: the day's end is what the kernel takes a sitting left in silence as broken off by (`settle`, `sittings.py`), so one of an earlier day, not settled yet, holds nothing; nor does one that code opened and nobody planned (`SittingRecord.by_code_alone`) |
| the client wrote a short while ago | `day.quiet_minutes` have gone by since their last message in the programme's channel |

A held day is left unspent, and the next tick of the same client day looks again. A client day that ends while it is
held had no message.

Public interface:
    holds(day, now, last_message, sittings, quiet_minutes) -> HeldBy | None
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from enum import Enum
from typing import Iterable, Optional

from .names import SittingStatus
from .records import SittingRecord


class HeldBy(str, Enum):
    OPEN_SITTING = "a sitting is open"
    TALK = "the client is in the talk"


def holds(day: date, now: datetime, last_message: Optional[datetime], sittings: Iterable[SittingRecord],
          quiet_minutes: int) -> Optional[HeldBy]:
    """What holds `day`'s message at `now`, or None (module docstring)."""
    if any(s.performed_on == day and s.status is SittingStatus.OPEN and not s.by_code_alone for s in sittings):
        return HeldBy.OPEN_SITTING
    if last_message is not None and now - last_message < timedelta(minutes=quiet_minutes):
        return HeldBy.TALK
    return None
