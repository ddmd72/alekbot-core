"""The client day (COACHING_PLATFORM_RFC §5.4.1; ruling 13): the one function every record's `on` comes from. Pure.

The client day is their local calendar day in their profile's time zone, cut at a fixed small hour, the switch
`day.cutoff_hour` (default 04:00, the same for every type): an instant before the cutoff belongs to the day before (a
lesson at 01:30 is the previous day's). The window start (`availability:window`) only says when the day run fires; it
never moves the boundary. An unknown zone raises: `on` is stored for ever, so it is never guessed.

`window_start(day, window, zone, cutoff)` is the instant a client day's window opens: the day's local date at the
window's time, or the next local date for a window before the cutoff (a 02:00 window of Monday's client day is Tuesday
02:00 local), so the window always falls inside its own client day. A wall time a clock change skips or repeats is read
as the zone's rules read it (`fold=0`).

Public interface:
    client_day(instant, zone, cutoff_hour) -> date
    window_start(day, window, zone, cutoff_hour) -> datetime (UTC)
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from ..local_time import known_zone


def client_day(instant: datetime, zone: str, cutoff_hour: int) -> date:
    if instant.tzinfo is None:
        raise ValueError("an instant without a zone has no client day")
    if not 0 <= cutoff_hour < 24:
        raise ValueError(f"the cutoff is an hour of the day: {cutoff_hour}")
    local = instant.astimezone(known_zone(zone))
    return (local.replace(tzinfo=None) - timedelta(hours=cutoff_hour)).date()


def window_start(day: date, window: time, zone: str, cutoff_hour: int) -> datetime:
    if not 0 <= cutoff_hour < 24:
        raise ValueError(f"the cutoff is an hour of the day: {cutoff_hour}")
    local_date = day + timedelta(days=1) if window.hour < cutoff_hour else day
    local = datetime.combine(local_date, window.replace(tzinfo=None), tzinfo=known_zone(zone))
    return local.astimezone(timezone.utc)
