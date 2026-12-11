"""When a Learning project's daily round is due (build plan §2.4, the code clock). Pure: stdlib only.

The learner's day is the calendar day of the owner's timezone; the round may be raised once that day has reached the
profile's `window_start` (`HH:MM`). The clock runs hourly, so the first tick at or after the window start raises it,
and the stored `last_round_on` (`ProjectStorePort.claim_clock_round`) keeps it to once that day.

Public interface:
    round_day(now_utc, timezone_name, window_start) -> Optional[date]    the learner's day when its window has started
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .project_template import parse_clock_time


def round_day(now_utc: datetime, timezone_name: str, window_start: str) -> Optional[date]:
    """The learner's local day of `now_utc` when the local time has reached `window_start`; None before the window and
    for a `window_start` that is not `HH:MM`. An unknown timezone counts as UTC."""
    start = parse_clock_time(window_start.strip())
    if start is None:
        return None
    try:
        zone = ZoneInfo(timezone_name or "UTC")
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        zone = ZoneInfo("UTC")
    local = now_utc.astimezone(zone) if now_utc.tzinfo is not None else now_utc.replace(tzinfo=timezone.utc).astimezone(zone)
    return local.date() if (local.hour, local.minute) >= start else None
