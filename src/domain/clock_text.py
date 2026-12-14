"""Owner-local wall-clock text: `HH:MM` times, lists of them and `HH:MM-HH:MM` ranges (the owner inbox's run times and
quiet hours, VOICE_NOTES_RFC §9.10).

A leaf module on purpose (stdlib only): the setting registry needs these to decide whether a stored value is a setting,
and the module that converts resolved settings imports the resolver, which imports the registry; a parser anywhere else
would make an import cycle.
"""
import re
from datetime import time
from typing import Any, Optional, Tuple

_HHMM = re.compile(r"([0-9]{2}):([0-9]{2})")
_RANGE = re.compile(r"([0-9]{2}:[0-9]{2})-([0-9]{2}:[0-9]{2})")
MAX_TIMES = 4       # a time list holds one to four times


def parse_hhmm(text: Any) -> Optional[time]:
    """`HH:MM` (two digits each, 00:00..23:59) as a time; anything else is None."""
    if not isinstance(text, str):
        return None
    match = _HHMM.fullmatch(text)
    if match is None:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    return time(hour, minute) if hour < 24 and minute < 60 else None


def format_hhmm(at: time) -> str:
    return f"{at.hour:02d}:{at.minute:02d}"


def is_time_list(value: Any) -> bool:
    """A list (not a tuple) of one to four `HH:MM` strings, none twice."""
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_TIMES:
        return False
    return all(parse_hhmm(item) is not None for item in value) and len(set(value)) == len(value)


def parse_time_range(text: Any) -> Optional[Tuple[time, time]]:
    """`HH:MM-HH:MM` as (start, end). A range may cross midnight; start equal to end is valid (no range at all)."""
    if not isinstance(text, str):
        return None
    match = _RANGE.fullmatch(text)
    if match is None:
        return None
    start, end = parse_hhmm(match.group(1)), parse_hhmm(match.group(2))
    return None if start is None or end is None else (start, end)
