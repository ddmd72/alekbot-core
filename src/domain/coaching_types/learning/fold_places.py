"""Where a course's record may lack something of a folded talk, as code finds it (COACHING_PLATFORM_RFC §5.7). Pure.

The fold may write what the tutor left out (`fold_writes.py`). Reading a whole evening for it, a model finds what struck it
and passes over the rest, so code counts the places first, each with the number of its turn. They are places to look: code
finds exact words alone, and whether anything belongs on record is the fold's to judge. So:

- a phrase is named only where a pass would not be refused, since a phrase the learner had just read there proves
  nothing; one missed, or said in a changed form, code does not see;
- of the messages typed, those of which no evidence rests are given by number alone;
- what the other side says is told by day: how many phrases were added, how many of them to recognise, and which of the
  plan's line are not kept (`to_understand`, a field the line may lack);
- the homework the lesson's line names, when the lesson's record says nothing of any and it has no call of its own, which is
  its homework (`lesson_rule.py`). A line that names none, or a record
  that says none was wanted, lacks nothing (`lesson_ops.names_none`). The learner may never have been told of it,
  so it is no record to write: the fold hands it on. Where the fold is asked to write it itself (`fold_end.py`) it is not named here. It is named however the lesson ended, since a line that is done is
  not shown to the tutor again;
- homework that was written at the close and not given yet: whether code still gives it or the tutor is to.

What the record holds wrong, a mistake without an id among it, stands apart (`fold_gaps.py`).

A talk without a word of the learner's has no such places. The lesson looked at is the open one, else the last closed, and
only when it is of a day the talk holds: of an older one the fold before has told.

Public interface:
    TO_UNDERSTAND, HOMEWORK_FIELD
    fold_places(talk) -> str             "" for none
    phrases_of(value) -> tuple of str    the phrases of a line's field: a list, or one text parted by ";" or line breaks
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any, Final, List, Mapping, Optional, Sequence, Tuple

from ...code_signal import signal_value
from ...coaching.api import FoldTalk, KeptState, SittingLine, SittingRecord
from . import said_words
from .fold_end import left
from .fold_writes import pass_refused
from .homework_kept import goes_by_itself, kept_homework
from .lesson_ops import names_none
from .lesson_rule import CALL_FIELD
from .pages import WORDS_LEDGER
from .practice import LESSON, last_lessons
from .word_schedule import USE_RECOGNISE, clock_from_fields

TO_UNDERSTAND: Final[str] = "to_understand"
HOMEWORK_FIELD: Final[str] = "homework"
_NAMED: Final[int] = 12
_WORD_CAP, _HOMEWORK_CAP = 80, 300
_TITLE: Final[str] = (
    "WHERE THE RECORD MAY LACK SOMETHING OF THIS TALK, counted by code for `type_writes`; the numbers are those of the "
    "turns. Places to look, no orders: code finds only words that stand exactly as they are kept, and what is named here "
    "may well need nothing.")
_NONE: Final[str] = "Code found no such place; what stands in other words it cannot see."
_WORDS: Final[str] = "kept phrases that were due, with no result of that day, and what they wrote may show them known: {}"
_BARE: Final[str] = "typed messages of theirs from which no evidence was taken: {}"
_ADDED: Final[str] = "phrases added on {day}: {count}, of them to recognise: {heard}"
_LINE: Final[str] = "what the other side says on the lesson's line and is not kept: {}"
_HOMEWORK: Final[str] = ("the lesson of {day} has no homework on record, and its line names some, {words}: no record to "
                         "write, since they may not have been told of it")

_GOES: Final[str] = ("the homework of the lesson of {day} is written and not given yet; code gives it to them by itself, so it is "
                     "no errand and nothing to write")
_NOT_GIVEN: Final[str] = ("the homework of the lesson of {day} is written and was never given, and code will not give it: an "
                          "errand for the tutor, who is shown its text")
_UNSURE: Final[str] = ("the homework of the lesson of {day} was being posted when it broke off, so nobody knows whether they have "
                       "it: an errand for the tutor, who is shown its text")


def phrases_of(value: Any) -> Tuple[str, ...]:
    sent = value if isinstance(value, (list, tuple)) else re.split(r"[;\n]", value) if isinstance(value, str) else ()
    return tuple(dict.fromkeys(said for said in (" ".join(str(p).split()) for p in sent) if said))


def _listed(items: Sequence[str]) -> str:
    more = len(items) - _NAMED
    return ", ".join(items[:_NAMED]) + (f" and {more} more" if more > 0 else "")


def _ranges(numbers: Sequence[int]) -> str:
    runs: List[List[int]] = []
    for n in numbers:
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in runs)


def _day(day: date) -> str:
    return f"{day:%a} {day.isoformat()}"


def _unnoted_words(talk: FoldTalk, rows: Sequence[Mapping[str, Any]]) -> List[str]:
    found: List[str] = []
    for row in rows:
        clock = clock_from_fields({k: str(v) for k, v in row.items() if k != "id"})
        if clock is None:
            continue
        for turn in talk.turns:
            day = talk.days[turn.number]
            if not turn.typed or clock.due > day or not clock.in_rounds(day) or any(e.day >= day for e in clock.history):
                continue
            if pass_refused(talk, turn, turn.words, row) is None:
                sign = ", to recognise" if str(row.get("use") or "").lower() == USE_RECOGNISE else ""
                found.append(f"{row['id']} {signal_value(str(row.get('word')), _WORD_CAP)}{sign} (turn {turn.number})")
                break
    return found


def _lesson(talk: FoldTalk) -> Optional[SittingRecord]:
    standing = talk.facts.standing
    held = standing.open_sitting if standing is not None else None
    if held is None or held.box != LESSON:
        held = next(iter(last_lessons(talk.facts, 1)), None)
    return held if held is not None and held.performed_on in talk.days.values() else None


def _line_of(talk: FoldTalk, lesson: Optional[SittingRecord]) -> Mapping[str, Any]:
    if lesson is None or talk.facts.standing is None or not isinstance(lesson.line, SittingLine):
        return {}
    return talk.facts.standing.fields_of(lesson.line) or {}


def fold_places(talk: FoldTalk) -> str:
    if not any(turn.words.strip() for turn in talk.turns):
        return ""
    rows = [r for r in talk.facts.type_facts.ledgers.get(WORDS_LEDGER, ()) if r.get("word")]
    lesson = _lesson(talk)
    line = _line_of(talk, lesson)
    places: List[str] = []

    words = _unnoted_words(talk, rows)
    if words:
        places.append(_WORDS.format(_listed(words)))
    bare = [t.number for t in talk.turns if t.typed and t.words.strip() and not talk.on_record.get(t.number)]
    if bare:
        places.append(_BARE.format(_ranges(bare)))
    for day in sorted(set(talk.days.values())):
        added = [r for r in rows if r.get("added") == day.isoformat()]
        if added or lesson is not None and lesson.performed_on == day:
            heard = sum(1 for r in added if str(r.get("use") or "").lower() == USE_RECOGNISE)
            places.append(_ADDED.format(day=_day(day), count=len(added), heard=heard))
    unkept = [signal_value(p, _WORD_CAP) for p in phrases_of(line.get(TO_UNDERSTAND))
              if not any(said_words.same(str(r["word"]), p) for r in rows)]
    if unkept:
        places.append(_LINE.format(_listed(unkept)))
    kept = kept_homework(lesson) if lesson is not None else None
    if lesson is not None and kept is not None:
        said = _GOES if goes_by_itself(kept, talk.facts) else _UNSURE if kept.state is KeptState.POSTING else _NOT_GIVEN
        places.append(said.format(day=_day(lesson.performed_on)))
    homework = " ".join(str(line.get(HOMEWORK_FIELD) or "").split())
    if (lesson is not None and kept is None and homework and not names_none(homework) and not lesson.record.get(CALL_FIELD)
            and left(talk) is None and not str(lesson.record.get(HOMEWORK_FIELD) or "").strip()):
        places.append(_HOMEWORK.format(day=_day(lesson.performed_on), words=signal_value(homework, _HOMEWORK_CAP)))
    return "\n".join((_TITLE, *(f"- {place}" for place in places)) if places else (_TITLE, _NONE))
