"""A message of the coach's that a closed sitting keeps until code gives it to the client (COACHING_PLATFORM_RFC §5.4.9). Pure.

The coach writes it in the call that ends a sitting, while the evening is still before them; the client is to get it as
a message of its own a little later, when the goodbye has been said. So the sitting keeps the text, written and not
given, and a task gives it (`services/coaching/kept_text_task.py`), with no model in between: what is posted and what
goes on the record are one text. The kernel knows a text, and the record field of the box it fills once it is given. What
the message is about is the type's.

| State | What is true | Next |
|---|---|---|
| `waiting` | written, not given; a task of the queue will look | `posting`, `left` |
| `posting` | the task took it and has not said that it arrived. Only a moment, unless the process died or the send broke off: then nobody knows whether the client has it, and it is never sent again | given, or `waiting` or `left` when it surely was not sent |
| `left` | written, not given, and code will not give it: a sitting began, the programme is on a break or has no channel | the coach gives it, or it is let go |

Given, it is no longer kept: its field on the sitting's record holds it. The same is true when anybody writes that field
first, so a coach who gives the text in the talk, or records that none is wanted, stops the task by it.

Public interface:
    KeptState, KeptText(field, text, state, at, by_day) with .looked_after(day)
    QUIET                                    how long the client has been silent when it goes out
    kept_problem(old, new, closed, record)   why a sitting may not keep `new`, or None: the store's invariant
    quiet_from(kept, last_word) -> datetime  from when on it may go out, as far as the talk goes
    in_hours(now, zone, window, latest_hour, cutoff) -> datetime     the first instant of the day's hours from `now` on
    kept_text_frame(word, day) -> str        the stored user side of the turn that gave it
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from enum import Enum
from typing import Any, Final, Mapping, Optional

from .client_day import client_day, message_until, window_start

QUIET: Final[timedelta] = timedelta(minutes=5)
_LASTS: Final[int] = 2
_LASTS_BY_DAY: Final[int] = 3


class KeptState(str, Enum):
    WAITING = "waiting"
    POSTING = "posting"
    LEFT = "left"


@dataclass(frozen=True)
class KeptText:
    """`field`: the record field of the sitting's box that the text fills when it is given; `at`: when it was written or
    last moved; `by_day`: it goes out within the programme's hours alone, since the client is not at the keyboard now."""

    field: str
    text: str
    state: KeptState
    at: datetime
    by_day: bool = False

    def looked_after(self, day: date) -> bool:
        """Whether code still sees to it on `day` that it goes out. After these days it is the coach's, who is told so, and
        a look must not post it any more. One kept for the day may wait a night."""
        return self.state is KeptState.WAITING and (day - self.at.date()).days < (_LASTS_BY_DAY if self.by_day else _LASTS)


def kept_problem(old: Optional[KeptText], new: Optional[KeptText], closed: bool,
                 record: Mapping[str, Any]) -> Optional[str]:
    if new is None or new == old:
        return None
    if not closed:
        return "only a closed sitting keeps a text to be given"
    if not new.field or not new.text.strip():
        return "a kept text names its field and says something"
    if record.get(new.field):
        return f"{new.field} is on the sitting's record already"
    if new.state is KeptState.POSTING and (
            old is None or replace(old, state=new.state, at=new.at) != new or old.state is not KeptState.WAITING):
        return "a kept text is taken for posting as it waits"
    if old is not None and old.state is KeptState.POSTING and replace(old, state=new.state, at=new.at) != new:
        return "a text that is being posted is not replaced"
    return None


def quiet_from(kept: KeptText, last_word: Optional[datetime]) -> datetime:
    return max(kept.at, last_word or kept.at) + QUIET


def in_hours(now: datetime, zone: str, window: time, latest_hour: int, cutoff: int) -> datetime:
    """`now` when it lies in the hours of its client day, from the window's start to the hour the day's message ends at;
    before them their start, and after them that of the next day's."""
    day = client_day(now, zone, cutoff)
    starts = window_start(day, window, zone, cutoff)
    if now < starts:
        return starts
    if now < message_until(day, window, zone, latest_hour, cutoff):
        return now
    return window_start(day + timedelta(days=1), window, zone, cutoff)


def kept_text_frame(word: str, day: date) -> str:
    """Why first: the next run reads the pair as its own history, and would else look for the client's words it answers."""
    return (f"[System: the client wrote nothing here. Your message below was written when the {word} of {day.isoformat()} "
            "was closed, and code posted it by itself once they had been quiet for a while, so the client has it.]")
