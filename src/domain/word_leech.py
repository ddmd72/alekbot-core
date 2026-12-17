"""The leech threshold of a word: when a word keeps failing and the bot should act on it by the leech card (alek-ops
`designs/learning_language_method.md` P5, build plan §2.4). Pure: stdlib and domain.

A word is a leech when either holds over its results (`word_schedule.HistoryEntry`, one per day):
- three fails after its first pass over a pause of at least a day (the first pass on a day after the word's previous
  result, or after the day it was added). A pass in the exchange it was introduced in proves nothing about memory, so
  the count starts at the first pass that bridged a pause; fails are one a day, so any two of them lie a day apart;
- more than four fails among its last ten results, once it has five or more results.

The fact closes when the word is handled, as the learner's words file shows: the bot records every measure on the
word's `measure` field, and code dates each entry (`learner_record_write`), so the day of the last measure is in the
file. After a measure the word is a leech again only when two new fails follow it, counted from the day of that
measure (a fail on the measure's own day is the one that called for it). A parked or dropped word is out of the rounds
and is found by no rule (`learning_signal_finders`). A measure recorded before the word ever crossed a threshold counts
the same way: the word then needs two fails after it.

Public interface:
    FAILS_AFTER_FIRST_PASS, RECENT_WINDOW, RECENT_FAILS_ABOVE, MIN_REPETITIONS, NEW_FAILS_TO_RAISE_AGAIN
    LeechReason, LeechFinding(reason, fails)
    first_spaced_pass(added, history) -> Optional[int]
    leech_finding(added, history, last_measure_on=None) -> Optional[LeechFinding]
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
    FAILED_AGAIN = "failed_again"              # two new fails after the last measure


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
                  last_measure_on: Optional[date] = None) -> Optional[LeechFinding]:
    """The leech threshold the word crosses now, or None. `last_measure_on`: the day of the last measure recorded on
    the word (None: never); after a measure only two new fails after that day find it again."""
    if last_measure_on is not None:
        new_fails = sum(1 for entry in history if _is_fail(entry) and entry.day > last_measure_on)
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
