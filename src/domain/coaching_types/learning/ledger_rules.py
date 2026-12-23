"""Learning's ledger rules (COACHING_PLATFORM_RFC §6.2 row 11): the format of a line of its words ledger, on the type's
side. Pure: stdlib and `project_template` only (COACHING_PLATFORM_RFC §7.1 wall rule 7).

Why here. The fold, the record tool and every reader of `words.md` read a word's line through the host's registry code
(`project_registry`), which must not know Learning's format. So the host keeps one generic protocol
(`project_template.LedgerRules`) and a ledger carries its rules (`LedgerFile.rules`); Learning's `template.yaml` names
these (`code: learning` at its top, `rules: words` on the words ledger) and the template loader resolves them, so every
template the loader builds holds the check, whoever reads it.

What the words line holds: the word, then the fields of its clock, which only code writes (`added`, `step`, `due`,
`recheck`, `lapses`, `history`, `parked_until`, `dropped`, `origin`, set once on the add, then `corrected` and
`said_in_call`, the two days the hold of `item_clock` reads). A line written before a field existed reads it as empty.
A new line starts as a word just added: added and due on the day, step 0, no lapses, no history. A line whose clock fields hold no clock state
(`clock_problem`) is no record: the fold validates the clock and never recomputes it. The clock itself (its steps and
their pauses, a result's effect, the round) is `word_schedule`'s, which reads the format from here.

The module holds a result word, a history entry and the words rules on purpose (one concept: the words line's
format), waiving the one-public-class rule.

Public interface:
    ADDED, STEP, DUE, RECHECK, LAPSES, HISTORY, PARKED_UNTIL, DROPPED, ORIGIN, CORRECTED, SAID_IN_CALL,
    WORD_CODE_FIELDS, NEW_STEP, MAX_STEP
    WordResult, HistoryEntry, parse_history(text), render_history(entries), clock_problem(fields)
    WordsRules, LEDGER_RULES
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum
from functools import lru_cache
from typing import Final, List, Mapping, Optional, Sequence, Tuple

from ...project_template import FieldKind, LedgerRules

# The fields of a word record code owns, by name (the record tool writes them; the fold never does). `origin` is not
# the schedule's: the record tool sets it once, on the add, from the run that added the word.
ADDED, STEP, DUE, RECHECK, LAPSES, HISTORY = "added", "step", "due", "recheck", "lapses", "history"
PARKED_UNTIL, DROPPED, ORIGIN = "parked_until", "dropped", "origin"
# The day the phrase was last a correction of the learner's own words, and the day it was last said right in a call.
CORRECTED, SAID_IN_CALL = "corrected", "said_in_call"
WORD_CODE_FIELDS: Final[Tuple[str, ...]] = (ADDED, STEP, DUE, RECHECK, LAPSES, HISTORY, PARKED_UNTIL, DROPPED, ORIGIN,
                                            CORRECTED, SAID_IN_CALL)
NEW_STEP: Final[int] = 0      # a word before its first pass
MAX_STEP: Final[int] = 6      # the last step of the clock (`word_schedule.STEP_DAYS` holds one pause per step)
WORD_FIELD: Final[str] = "word"

_ENTRY_JOIN: Final[str] = ", "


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


@lru_cache(maxsize=4096)        # a turn asks for one word's history several times, and it changes once a day at most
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


def _date(text: str) -> Optional[date]:
    if len(text) != 10:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def clock_problem(fields: Mapping[str, str]) -> Optional[str]:
    """What makes a word record's code fields no clock state (None when they are one): `added` and `due` dates, `step`
    0..6, `recheck` empty or the due day, the other days empty or dates, `history` one result per day after `added`,
    `lapses` its count of fails. The fold validates with this and never recomputes."""
    added, due = _date(fields.get(ADDED, "")), _date(fields.get(DUE, ""))
    if added is None or due is None:
        return "added and due are dates"
    step_text, lapses_text = fields.get(STEP, ""), fields.get(LAPSES, "")
    if not step_text.isdigit() or not NEW_STEP <= int(step_text) <= MAX_STEP:
        return f"step is a whole number from {NEW_STEP} to {MAX_STEP}"
    recheck_text = fields.get(RECHECK, "")
    if recheck_text and _date(recheck_text) != due:
        return "recheck is empty or the due day"
    for name in (PARKED_UNTIL, DROPPED, CORRECTED, SAID_IN_CALL):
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


@dataclass(frozen=True)
class WordsRules:
    """The words ledger's rules (`project_template.LedgerRules`): the fields a words ledger declares with their kinds,
    the fields only code writes, a new word's clock, and the clock check."""

    fields: Tuple[Tuple[str, FieldKind], ...] = (
        (WORD_FIELD, FieldKind.TEXT), (ADDED, FieldKind.DATE), (STEP, FieldKind.INT), (DUE, FieldKind.DATE),
        (RECHECK, FieldKind.DATE), (LAPSES, FieldKind.INT), (HISTORY, FieldKind.TEXT))
    code_fields: Tuple[str, ...] = WORD_CODE_FIELDS

    def initial(self, name: str, today: date) -> str:
        """A word just added: added and due `today`, step 0, no lapses; every other code field empty (`origin` is set
        by the record tool after the add)."""
        return {ADDED: today.isoformat(), STEP: str(NEW_STEP), DUE: today.isoformat(), LAPSES: "0"}.get(name, "")

    def problem(self, fields: Mapping[str, str]) -> Optional[str]:
        """The clock check (`clock_problem`)."""
        return clock_problem(fields)


# The rules a Learning ledger names by `rules:` in `template.yaml`, by name.
LEDGER_RULES: Final[Mapping[str, LedgerRules]] = {"words": WordsRules()}
