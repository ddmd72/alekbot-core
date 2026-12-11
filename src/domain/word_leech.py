"""The leech threshold of a word: when a word keeps failing and the bot should act on it by the leech card (alek-ops
`designs/learning_language_method.md` P5, build plan §2.4). Pure: stdlib and domain.

A word is a leech when either holds over its results (`word_schedule.HistoryEntry`, one per day):
- three fails after its first pass over a pause of at least a day (the first pass on a day after the word's previous
  result, or after the day it was added). A pass in the exchange it was introduced in proves nothing about memory, so
  the count starts at the first pass that bridged a pause; fails are one a day, so any two of them lie a day apart;
- more than four fails among its last ten results, once it has five or more results.

The signal is raised once per word: the clock records each raise on the project record (`Project.clock`, one fact one
raise). After a raise the bot takes one measure; the word is raised again only when two new fails follow it, counted
from the day of the last raise (the measure is taken in the run the signal starts, that same day).

Public interface:
    FAILS_AFTER_FIRST_PASS, RECENT_WINDOW, RECENT_FAILS_ABOVE, MIN_REPETITIONS, NEW_FAILS_TO_RAISE_AGAIN
    LeechReason, LeechFinding(reason, fails)
    first_spaced_pass(added, history) -> Optional[int]
    leech_finding(added, history, last_raised_on=None) -> Optional[LeechFinding]
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Final, Optional, Sequence

from .word_schedule import HistoryEntry, WordResult

FAILS_AFTER_FIRST_PASS: Final[int] = 3
RECENT_WINDOW: Final[int] = 10
RECENT_FAILS_ABOVE: Final[int] = 4
MIN_REPETITIONS: Final[int] = 5
NEW_FAILS_TO_RAISE_AGAIN: Final[int] = 2


class LeechReason(str, Enum):
    """Which rule a leech crossed."""

    FAILS_AFTER_PASS = "fails_after_pass"      # three fails after the first spaced pass
    RECENT_FAILS = "recent_fails"              # more than four fails in the last ten, five or more results
    FAILED_AGAIN = "failed_again"              # two new fails after the last raise (its measure)


@dataclass(frozen=True)
class LeechFinding:
    """A crossed threshold: the rule and the fails it counted."""

    reason: LeechReason
    fails: int


def first_spaced_pass(added: date, history: Sequence[HistoryEntry]) -> Optional[int]:
    """The index of the first pass recorded on a later day than the word's previous result (the day it was added for
    the first result); None when there is none."""
    previous = added
    for index, entry in enumerate(history):
        if entry.result is WordResult.PASS and entry.day > previous:
            return index
        previous = entry.day
    return None


def _is_fail(entry: HistoryEntry) -> bool:
    return entry.result is WordResult.FAIL


def leech_finding(added: date, history: Sequence[HistoryEntry],
                  last_raised_on: Optional[date] = None) -> Optional[LeechFinding]:
    """The leech threshold the word crosses now, or None. `last_raised_on`: the day the signal was last raised for it
    (None: never); after a raise only two new fails after that day raise it again."""
    if last_raised_on is not None:
        new_fails = sum(1 for entry in history if _is_fail(entry) and entry.day > last_raised_on)
        return LeechFinding(LeechReason.FAILED_AGAIN, new_fails) if new_fails >= NEW_FAILS_TO_RAISE_AGAIN else None
    passed = first_spaced_pass(added, history)
    if passed is not None:
        after = sum(1 for entry in history[passed + 1:] if _is_fail(entry))
        if after >= FAILS_AFTER_FIRST_PASS:
            return LeechFinding(LeechReason.FAILS_AFTER_PASS, after)
    if len(history) >= MIN_REPETITIONS:
        recent = sum(1 for entry in history[-RECENT_WINDOW:] if _is_fail(entry))
        if recent > RECENT_FAILS_ABOVE:
            return LeechFinding(LeechReason.RECENT_FAILS, recent)
    return None
