"""The end of a lesson that nobody ended, and the homework of one whose end left it out, as the fold is asked for them
(COACHING_PLATFORM_RFC §5.7, `docs/04_solution_strategy/decisions/homework_written_at_the_close.md`). Pure.

The tutor ends a lesson in the close it makes when the learner says goodbye. A learner who falls silent says none, so the
tutor is not called again; the fold that comes once they are quiet is the last reader of the evening, and the end is its
to write. A fold that comes in the middle of a talk (its size, a fresh start) is asked for nothing: there the lesson goes on
(`FoldTalk.quiet`).

| The last lesson, held | Asked |
|---|---|
| still open | `lesson_end`: why it stopped, and the homework when some is owed |
| closed, with no homework on its record, none kept to be given, none agreed for good | `lesson_end`: the homework |

**Held** is a lesson with something of the learner's in it: work on record of its day, or a message of theirs in the talk while it was
open. One that code alone opened and closed is none. Only the last lesson is asked about: a text is not given once a later one was held.

Passed over, an open lesson is closed by its day's end as before, and its homework is asked for at the next fold.

The fold writes no word of where the course stands. Code closes the lesson as cut short through the kernel's own close, and
the line follows from the records; the homework goes the way of one written in a close (`kept_text.py`), in the hours of the daily
message, since the learner is away.

Public interface:
    LESSON_END, END_GAP, HOMEWORK_GAP
    Left(lesson, open, owed)                     a lesson the fold is asked to end
    left(talk) -> Left | None
    left_text(talk, found) -> str                what the gap says of it
    End(fields, message)                         what is put on the record at once, and the text to be given ("" for none)
    lesson_end(item) -> Refusal | End | ALREADY
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, Final, Mapping, Optional, Union

from ...code_signal import cut_at_word, signal_value
from ...coaching.api import RAN_FIELD, STOPPED_WORDS_FIELD, FoldItem, FoldTalk, SittingLine, SittingRecord
from .fold_writes import ALREADY, Already, Refusal
from .homework_kept import kept_homework
from .homework_tonight import agreed_none
from .lesson_ops import HOMEWORK_PARAM, MESSAGE_PARAM, names_none, wants_none
from .lesson_rule import CUT_SHORT, FOLD
from .practice import LESSON, last_lessons
from .vocabulary import HOMEWORK_DONE

LESSON_END: Final[str] = "lesson_end"
END_GAP, HOMEWORK_GAP = "end", "homework"
_WHY_CAP: Final[int] = 300
_LINE_CAP: Final[int] = 300

_OPEN: Final[str] = (
    "the lesson of {day} was not ended · {id} · they fell silent in it, so the tutor was not called again and nobody but you ends "
    "it. Answer with `lesson_end`. Its `why` is what stopped the lesson, as far as the talk shows it: the next one is planned by "
    "it. That they left without a word is a true answer; a reason nobody gave is none. Code closes the lesson as cut short, "
    "after the answers you add here, and works out by itself where the course stands")
_CLOSED: Final[str] = (
    "the lesson of {day} is over and has no homework, on record or written · {id} · what is taught fades by the next one when "
    "nothing is done with it. Answer with `lesson_end`")
_MESSAGE: Final[str] = (
    "`homework_message` is its homework, as a message to the learner in the language you two talk in: one small task "
    "out of this evening's work, smaller for one who stopped tired, whole and short, with all it takes, how long it takes and "
    "where the answer goes. {line}Code posts it as it stands, in the hours of the daily message, unless they begin another "
    "lesson first, and only then puts it on record. So it is no errand, and what you write elsewhere says at most that it is on "
    "its way, never that they have it. When they said that they want none: none, a colon and their own words, copied from the "
    "talk; nothing is posted then")
_LINE: Final[str] = "The plan proposed {words}; what the evening showed comes first. "


@dataclass(frozen=True)
class Left:
    lesson: SittingRecord
    open: bool
    owed: bool


@dataclass(frozen=True)
class End:
    fields: Mapping[str, Any]
    message: str = ""


def _held(talk: FoldTalk, lesson: SittingRecord) -> bool:
    if lesson.by_code_alone:
        return False
    if lesson.record.get("words") or lesson.record.get("phrases") or any(
            e.envelope.on == lesson.performed_on and e.evidence_kind != HOMEWORK_DONE for e in talk.evidence):
        return True
    return any(t.words.strip() and t.at > lesson.opened_at and (lesson.closed_at is None or t.at < lesson.closed_at)
               for t in talk.turns)


def left(talk: FoldTalk) -> Optional[Left]:
    if not talk.quiet:
        return None
    standing = talk.facts.standing
    now = standing.open_sitting if standing is not None else None
    if now is not None and now.box != LESSON:
        return None
    lesson = now or next((s for s in last_lessons(talk.facts, len(talk.facts.recent_sittings)) if not s.by_code_alone), None)
    if lesson is None or not _held(talk, lesson):
        return None
    owed = not lesson.record.get(HOMEWORK_PARAM) and kept_homework(lesson) is None and not agreed_none(talk.facts)
    return Left(lesson, now is not None, owed) if owed or now is not None else None


def _day(day: date) -> str:
    return f"{day:%a} {day.isoformat()}"


def left_text(talk: FoldTalk, found: Left) -> str:
    lesson, standing = found.lesson, talk.facts.standing
    said = (_OPEN if found.open else _CLOSED).format(day=_day(lesson.performed_on), id=lesson.envelope.id)
    if not found.owed:
        return said
    fields = standing.fields_of(lesson.line) if standing is not None and isinstance(lesson.line, SittingLine) else None
    named = " ".join(str((fields or {}).get(HOMEWORK_PARAM) or "").split())
    line = _LINE.format(words=signal_value(cut_at_word(named, _LINE_CAP), _LINE_CAP)) if named and not names_none(named) else ""
    return f"{said}. {_MESSAGE.format(line=line)}"


def _plain(text: str) -> str:
    return " ".join(text.casefold().split()).strip(" .,;:!?\"'\u00ab\u00bb\u201c\u201d")


def _said(talk: FoldTalk, message: str) -> bool:
    """Whether the words a message gives for wanting none are the learner's: a refusal nobody spoke costs them the homework."""
    words = _plain(message.partition(":")[2])
    return bool(words) and any(words in _plain(turn.words) for turn in talk.turns)


def lesson_end(item: FoldItem) -> Union[Refusal, End, Already]:
    """What the item writes for the lesson it names; a lesson the first try of this same fold has ended is `ALREADY`."""
    sent, found, named = item.write.fields.get(MESSAGE_PARAM), left(item.talk), item.write.record
    if found is None or found.lesson.envelope.id != named:
        ended = next((s for s in item.talk.facts.recent_sittings if s.envelope.id == named), None)
        return ALREADY if ended is not None and ended.closed_by == FOLD else Refusal.NO_GAP
    fields: Dict[str, Any] = {}
    if found.open:
        fields = {RAN_FIELD: CUT_SHORT, STOPPED_WORDS_FIELD: cut_at_word(item.write.why, _WHY_CAP)}
    message = sent.strip() if isinstance(sent, str) and found.owed else ""
    if found.owed and not message:
        return Refusal.FIELDS                   # the next fold asks again, and an open lesson ends with its day
    if message and wants_none(message):
        return End({**fields, HOMEWORK_PARAM: message}) if _said(item.talk, message) else Refusal.NOT_THEIR_WORD
    return End(fields, message)
