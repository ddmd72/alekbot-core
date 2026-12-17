"""The word clock of a Learning project (alek-ops `designs/learning_language_method.md` P4, § 6 row "word intervals";
build plan §2.4). Pure: stdlib only.

Code keeps the schedule, the bot observes and records: when the record tool writes a word's result, code computes the
word's next state here at once, so "due today" is true between folds and the fold only validates these fields, never
recomputes them (`project_registry`). The model never sets a code field.

The rule:
- the steps are `STEP_DAYS` (1, 4, 10, 25, 60, 150 days); `step` is the step the word is on: 0 before its first pass,
  then 1..6, the interval its current `due` was set by;
- a pass on a word that is due moves it one step up (from 0 to the first step); at the last step it stays there, every
  150 days: nothing leaves review. A pass on a word not yet due is recorded and changes nothing (the schedule is kept:
  an early recall does not stretch the next pause);
- a fail sets `recheck` (and `due`) to tomorrow and lowers the step two below the failed one, never below the first
  (a fail at 60 days continues from 10); a word not yet passed stays at 0. The recheck passed, the word continues from
  that step (due after its interval); the recheck failed, it is checked again the next day, the step unchanged;
- `lapses` counts the fails; `history` holds every result, one per day: "one first answer per contact" is code's (the
  record tool refuses a second result of the same word on the same day, `answered_on`).

- the measures of a problem word (method P5) are code's too, asked for through the record tool: `park` takes the word
  out of rounds until a day the model names (`parked_until`; the word's `due` is that day, so it comes back on it),
  `drop` takes it out for good (`dropped`: the day; the line stays), `reset` puts it back on the first step, due
  tomorrow, with its history kept. A result recorded for a parked word ends its parking;

`due_today` is the round code composes at the moment it is asked: the words due on or before the day and not yet
answered that day, neither parked until a later day nor dropped, the most overdue first, at most `ROUND_CAP`; the rest
stay due and come up on a later day. Each word carries the direction it is asked in (`direction_for`, review rule of § 2): from the word
to its meaning; a word the learner must say is asked from its meaning (or a situation) to the word from the first ask,
because recognising a word is not yet being able to say it; a word the learner only recognises stays from the word to its
meaning.

The module holds a result word, a history entry and the clock state on purpose (one concept), waiving the
one-public-class rule.

Public interface:
    STEP_DAYS, NEW_STEP, LAST_STEP, ROUND_CAP, WORD_CODE_FIELDS, ORIGIN, ORIGIN_LESSON, ORIGIN_CALL
    WordResult, HistoryEntry, WordClock, Direction
    parse_history(text) -> Optional[tuple[HistoryEntry, ...]], render_history(entries) -> str
    new_word(today) -> WordClock
    apply_result(clock, result, day) -> WordClock       raises ValueError on a second result the same day
    park(clock, until, today), drop(clock, today), reset(clock, today) -> WordClock     raise ValueError when refused
    direction_for(clock, use, independent=False) -> Direction
    out_of_rounds(clock, today) -> bool                  parked until after `today`, or dropped
    clock_from_fields(fields) -> Optional[WordClock], clock_problem(fields) -> Optional[str]
    DueWord, due_today(words, today, cap=ROUND_CAP) -> (today, later)
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta
from enum import Enum
from typing import Dict, Final, List, Mapping, Optional, Sequence, Tuple

STEP_DAYS: Final[Tuple[int, ...]] = (1, 4, 10, 25, 60, 150)
NEW_STEP: Final[int] = 0
FIRST_STEP: Final[int] = 1
LAST_STEP: Final[int] = len(STEP_DAYS)
STEPS_DOWN_ON_FAIL: Final[int] = 2
ROUND_CAP: Final[int] = 20

# The fields of a word record code owns, by name (the record tool writes them; the fold never does). `origin` is not
# the schedule's: the record tool sets it once, on the add, from the run that added the word (`ORIGIN_LESSON` for a
# chat turn, `ORIGIN_CALL` for the voice tutor's call review); a line without it reads as a lesson's.
ADDED, STEP, DUE, RECHECK, LAPSES, HISTORY = "added", "step", "due", "recheck", "lapses", "history"
PARKED_UNTIL, DROPPED, ORIGIN = "parked_until", "dropped", "origin"
ORIGIN_LESSON, ORIGIN_CALL = "lesson", "call"
WORD_CODE_FIELDS: Final[Tuple[str, ...]] = (ADDED, STEP, DUE, RECHECK, LAPSES, HISTORY, PARKED_UNTIL, DROPPED, ORIGIN)
USE_SAY: Final[str] = "say"

_ENTRY_JOIN: Final[str] = ", "


class Direction(str, Enum):
    """Which way a word is asked: from the word to its meaning (recognition), or from its meaning (or a situation) to
    the word, which the learner produces (production)."""

    WORD_TO_MEANING = "word to meaning"
    MEANING_TO_WORD = "meaning to word"


class WordResult(str, Enum):
    """The learner's first answer on a word in one contact."""

    PASS = "pass"
    FAIL = "fail"


@dataclass(frozen=True)
class HistoryEntry:
    """One recorded result: the day and the result (`YYYY-MM-DD pass`)."""

    day: date
    result: WordResult

    def text(self) -> str:
        return f"{self.day.isoformat()} {self.result.value}"


def parse_history(text: str) -> Optional[Tuple[HistoryEntry, ...]]:
    """The entries of a `history` field ("" -> none), oldest first; None when an entry does not parse or two entries
    are not in strictly increasing days (one result per day)."""
    if not text.strip():
        return ()
    entries: List[HistoryEntry] = []
    for part in text.split(_ENTRY_JOIN.strip()):
        day_text, _, result_text = part.strip().partition(" ")
        try:
            entry = HistoryEntry(date.fromisoformat(day_text), WordResult(result_text.strip()))
        except ValueError:
            return None
        if len(day_text) != 10 or (entries and entry.day <= entries[-1].day):
            return None
        entries.append(entry)
    return tuple(entries)


def render_history(entries: Sequence[HistoryEntry]) -> str:
    return _ENTRY_JOIN.join(entry.text() for entry in entries)


def step_days(step: int) -> int:
    """The pause of a step (1..6) in days."""
    return STEP_DAYS[step - 1]


@dataclass(frozen=True)
class WordClock:
    """A word's schedule: the day it was added, its step, the day it is due, the pending recheck day (None when none),
    its fails and its results; the day it is parked until (None: not parked) and the day it was dropped (None: still
    in review)."""

    added: date
    step: int
    due: date
    recheck: Optional[date]
    lapses: int
    history: Tuple[HistoryEntry, ...]
    parked_until: Optional[date] = None
    dropped: Optional[date] = None

    def answered_on(self, day: date) -> bool:
        """Whether a result of `day` is already recorded."""
        return bool(self.history) and self.history[-1].day == day

    def fields(self) -> Dict[str, str]:
        """The code fields as the registry line holds them (an empty recheck is "")."""
        return {ADDED: self.added.isoformat(), STEP: str(self.step), DUE: self.due.isoformat(),
                RECHECK: self.recheck.isoformat() if self.recheck else "", LAPSES: str(self.lapses),
                HISTORY: render_history(self.history),
                PARKED_UNTIL: self.parked_until.isoformat() if self.parked_until else "",
                DROPPED: self.dropped.isoformat() if self.dropped else ""}

    def in_rounds(self, today: date) -> bool:
        """Whether the word may come into a round on `today`: not dropped, not parked until a later day."""
        return not out_of_rounds(self, today)


def new_word(today: date) -> WordClock:
    """A word just added: not yet passed, due today (its first recall may come in the same exchange)."""
    return WordClock(added=today, step=NEW_STEP, due=today, recheck=None, lapses=0, history=())


def apply_result(clock: WordClock, result: WordResult, day: date) -> WordClock:
    """The clock after the learner's first answer of `day` (module docstring). Raises ValueError when a result of that
    day is already recorded, or `day` is before the last one recorded, or the word is dropped."""
    if clock.dropped is not None:
        raise ValueError("a dropped word takes no result")
    if clock.history and day <= clock.history[-1].day:
        raise ValueError(f"a result of {day.isoformat()} or later is already recorded")
    recorded = replace(clock, history=(*clock.history, HistoryEntry(day, result)), parked_until=None)
    tomorrow = day + timedelta(days=1)
    if result is WordResult.FAIL:
        step = clock.step if clock.recheck is not None or clock.step == NEW_STEP else max(
            clock.step - STEPS_DOWN_ON_FAIL, FIRST_STEP)
        return replace(recorded, step=step, due=tomorrow, recheck=tomorrow, lapses=clock.lapses + 1)
    if clock.recheck is not None:
        step = max(clock.step, FIRST_STEP)
        return replace(recorded, step=step, due=day + timedelta(days=step_days(step)), recheck=None)
    if clock.due > day:
        return recorded
    step = min(clock.step + 1, LAST_STEP)
    return replace(recorded, step=step, due=day + timedelta(days=step_days(step)))


def park(clock: WordClock, until: date, today: date) -> WordClock:
    """The word out of rounds until `until`, a day after `today`: it is due that day (a pending recheck moves with it).
    Raises ValueError for a dropped word or a day that is not after today."""
    if clock.dropped is not None:
        raise ValueError("a dropped word cannot be parked")
    if until <= today:
        raise ValueError("a word is parked until a day after today")
    return replace(clock, parked_until=until, due=until, recheck=until if clock.recheck is not None else None)


def drop(clock: WordClock, today: date) -> WordClock:
    """The word out of review for good; its line stays, marked with the day. Raises ValueError when already dropped."""
    if clock.dropped is not None:
        raise ValueError("the word is already dropped")
    return replace(clock, dropped=today, parked_until=None)


def reset(clock: WordClock, today: date) -> WordClock:
    """The word back on the first step, due tomorrow, no recheck pending and no parking; its history and fails stay.
    Raises ValueError for a dropped word."""
    if clock.dropped is not None:
        raise ValueError("a dropped word cannot be reset")
    return replace(clock, step=FIRST_STEP, due=today + timedelta(days=step_days(FIRST_STEP)), recheck=None,
                   parked_until=None)


def out_of_rounds(clock: WordClock, today: date) -> bool:
    """Whether the word is out of every round and signal on `today`: parked until a later day, or dropped."""
    return clock.dropped is not None or (clock.parked_until is not None and clock.parked_until > today)


def direction_for(clock: WordClock, use: str, independent: bool = False) -> Direction:
    """The way the word is asked (review rule, method § 2). A word the learner must say (`use` = say) is always asked
    from its meaning to the word, because producing a word is the skill it trains and a round that shows the word
    trains only recognising it; every other word - to recognise, or with no use given - is asked from the word to its
    meaning. `clock` and `independent` do not change the direction; they stay in the signature for the callers."""
    return Direction.MEANING_TO_WORD if use.strip().lower() == USE_SAY else Direction.WORD_TO_MEANING


def _date(text: str) -> Optional[date]:
    if len(text) != 10:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def clock_problem(fields: Mapping[str, str]) -> Optional[str]:
    """What makes a word record's code fields no clock state (None when they are one): `added` and `due` dates, `step`
    0..6, `recheck` empty or the due day, `history` one result per day after `added`, `lapses` its count of fails. The
    fold validates with this and never recomputes."""
    added, due = _date(fields.get(ADDED, "")), _date(fields.get(DUE, ""))
    if added is None or due is None:
        return "added and due are dates"
    step_text, lapses_text = fields.get(STEP, ""), fields.get(LAPSES, "")
    if not step_text.isdigit() or not NEW_STEP <= int(step_text) <= LAST_STEP:
        return f"step is a whole number from {NEW_STEP} to {LAST_STEP}"
    recheck_text = fields.get(RECHECK, "")
    if recheck_text and _date(recheck_text) != due:
        return "recheck is empty or the due day"
    for name in (PARKED_UNTIL, DROPPED):
        if fields.get(name, "") and _date(fields[name]) is None:
            return f"{name} is empty or a date"
    history = parse_history(fields.get(HISTORY, ""))
    if history is None:
        return "history is one result per day, oldest first"
    if history and history[0].day < added:
        return "history starts on or after the day the word was added"
    fails = sum(1 for entry in history if entry.result is WordResult.FAIL)
    if not lapses_text.isdigit() or int(lapses_text) != fails:
        return "lapses counts the fails of history"
    return None


def clock_from_fields(fields: Mapping[str, str]) -> Optional[WordClock]:
    """The clock a word record's code fields hold, or None when they are no clock state (`clock_problem`)."""
    if clock_problem(fields) is not None:
        return None
    recheck, parked, dropped = fields.get(RECHECK, ""), fields.get(PARKED_UNTIL, ""), fields.get(DROPPED, "")
    return WordClock(added=date.fromisoformat(fields[ADDED]), step=int(fields[STEP]),
                     due=date.fromisoformat(fields[DUE]), recheck=date.fromisoformat(recheck) if recheck else None,
                     lapses=int(fields[LAPSES]), history=parse_history(fields.get(HISTORY, "")) or (),
                     parked_until=date.fromisoformat(parked) if parked else None,
                     dropped=date.fromisoformat(dropped) if dropped else None)


@dataclass(frozen=True)
class DueWord:
    """A word of the round: its record id, its text, its clock and the direction it is asked in."""

    record_id: str
    word: str
    clock: WordClock
    direction: Direction = Direction.WORD_TO_MEANING


def _id_number(record_id: str) -> int:
    digits = "".join(c for c in record_id if c.isdigit())
    return int(digits) if digits else 0


def due_today(words: Sequence[DueWord], today: date, cap: int = ROUND_CAP
              ) -> Tuple[Tuple[DueWord, ...], Tuple[DueWord, ...]]:
    """Today's round, computed now: the words due on or before `today` and not answered today, the most overdue first
    (then by id), at most `cap`; and the rest of the due ones, which stay due for a later day. A word parked until a later day
    or dropped is no one's due."""
    due = sorted((w for w in words if w.clock.in_rounds(today) and w.clock.due <= today
                  and not w.clock.answered_on(today)),
                 key=lambda w: (w.clock.due, _id_number(w.record_id)))
    return tuple(due[:cap]), tuple(due[cap:])
