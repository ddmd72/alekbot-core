"""The client day (COACHING_PLATFORM_RFC §5.4.1; ruling 13): the one function every record's `on` comes from. Pure.

The client day is their local calendar day in their profile's time zone, cut at a fixed small hour, the switch
`day.cutoff_hour` (default 04:00, the same for every type): an instant before the cutoff belongs to the day before (a
lesson at 01:30 is the previous day's). The window start (`availability:window`) only says when the day run fires; it
never moves the boundary. An unknown zone raises: `on` is stored for ever, so it is never guessed.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from ..local_time import known_zone


def client_day(instant: datetime, zone: str, cutoff_hour: int) -> date:
    if instant.tzinfo is None:
        raise ValueError("an instant without a zone has no client day")
    if not 0 <= cutoff_hour < 24:
        raise ValueError(f"the cutoff is an hour of the day: {cutoff_hour}")
    local = instant.astimezone(known_zone(zone))
    return (local.replace(tzinfo=None) - timedelta(hours=cutoff_hour)).date()
