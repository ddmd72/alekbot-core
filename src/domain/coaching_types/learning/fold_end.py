"""The end of a lesson that nobody ended, and what the end of another left out, as the fold is asked for them
(COACHING_PLATFORM_RFC §5.7, `docs/04_solution_strategy/decisions/homework_written_at_the_close.md`). Pure.

The tutor ends a lesson in the close it makes when the learner says goodbye. A learner who falls silent says none, so the
tutor is not called again; the fold that comes once they are quiet is the last reader of the evening, and the end is its
to write. A fold that comes in the middle of a talk (its size, a fresh start) is asked for nothing: there the lesson goes on
(`FoldTalk.quiet`).

| The last lesson, held | Asked |
|---|---|
| still open | `lesson_end`: why it stopped, and what of the next two rows it lacks |
| it owes its call (`lesson_rule.py`), and has no sheet written since the evening, or no task on record nor kept to be given | `lesson_end`: the sheet of the call, the task as a message, or both |
| its call is in, before it ended or after | nothing but the end of an open one: the call was its homework |
| it has no call, and no homework on its record nor kept to be given | `lesson_end`: the homework |

**A sheet written since the evening** is one that came after the close: the tutor's stands as an addition to the lesson
(`lesson_desk.py`), as the fold's own does, or came with the fold's close. The one the lesson was opened with leaves no such
trace, and Lelik would play what was never reached. The message goes out only with a sheet that holds: a learner who rings
must find the scene they were told of. One that does not hold is refused with the whole item, and the next fold asks again.

**What the task may promise.** Code posts the message as it stands, so the fold is told beforehand whether the lesson counts
with its call or lacks more, by the judge of its close (`Standing.ended`, `owes_alone`); its own answers may only add to that.

**Held** is a lesson with something of the learner's in it: work on record of its day, or a message of theirs in the talk while it was
open. One that code alone opened and closed is none. Only the last lesson is asked about: a text is not given once a later one was held.

Passed over, an open lesson is closed by its day's end as before, and its homework is asked for at the next fold.

The fold writes no word of where the course stands. Code closes the lesson as cut short through the kernel's own close, and
the line follows from the records; the homework goes the way of one written in a close (`kept_text.py`), in the hours of the daily
message, since the learner is away.

Public interface:
    LESSON_END, END_GAP, HOMEWORK_GAP
    Left(lesson, open, owed, sheet=False)        a lesson the fold is asked to end; `owed`: its homework, or the task of its
                                                 call; `sheet`: the call's sheet
    left(talk) -> Left | None
    left_text(talk, found) -> str                what the gap says of it
    End(fields, message)                         what is put on the record at once, and the text to be given ("" for none)
    lesson_end(item, known=()) -> Refusal | End | ALREADY       `known`: the ids a sheet may look for
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Collection, Dict, Final, List, Mapping, Optional, Union

from ...code_signal import cut_at_word, signal_value
from ...coaching.api import RAN_FIELD, STOPPED_WORDS_FIELD, FoldItem, FoldTalk, SittingLine, SittingRecord, missing_things, owes_alone
from .boxes import LESSON_BOX
from .call_evidence import before_review
from .call_task_texts import CALL_TASK_SAYS
from .fold_writes import ALREADY, Already, Refusal
from .homework_kept import homework_is_in, kept_homework, owes_its_call
from .lesson_ops import HOMEWORK_PARAM, MESSAGE_PARAM, SHEET_PARAM, homework_set, names_none, wants_none
from .lesson_rule import CUT_SHORT, FOLD, SHEET_FIELD
from .lesson_sheet import parse_sheet, sheet_schema, sheet_text
from .practice import LESSON, last_lessons
from .vocabulary import HOMEWORK_DONE

LESSON_END: Final[str] = "lesson_end"
END_GAP, HOMEWORK_GAP = "end", "homework"
_WHY_CAP: Final[int] = 300
_LINE_CAP: Final[int] = 300
_TASK_CAP: Final[int] = 1500                # of the task as it was given: the sheet has to agree with all of it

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
_CALL_OPEN: Final[str] = "Its homework is its call with Lelik, without which the lesson does not count"
_CALL_CLOSED: Final[str] = (
    "the lesson of {day} is over, and its homework, its call with Lelik, was not prepared to the end; the lesson does not count "
    "without that call \u00b7 {id} \u00b7 answer with `lesson_end`")
_SHEET: Final[str] = (
    "`call_sheet` is what Lelik plays from and what the call is judged by. {stands}Write it from what was really met in this "
    "talk, whole, since nothing of an older one is kept. It is an object. {fields} A sheet that breaks a limit, or names an "
    "id that is none, is not taken, and the lesson is asked about again at the next fold")
_STANDS: Final[str] = ("The one on record is from before the lesson ended, with things in it that may never have been reached, and he plays that "
                       "until yours is there. ")
_NO_SHEET: Final[str] = "None is on record, so he knows nothing of this lesson. "
_TASK_GIVEN: Final[str] = ("The learner was given this task for it, and what the sheet says of the scene agrees with it in every fact: "
                           "{task}")
_TASK_MESSAGE: Final[str] = (
    "`homework_message` is the task of that call, as a message to the learner in the language you two talk in. "
    + CALL_TASK_SAYS + ". {counts}It agrees with the sheet{on_record} in every fact. Code posts it as it stands, in the hours of the daily message, unless "
    "they begin another lesson first, and only then puts it on record. So it is no errand, and what you write elsewhere says at "
    "most that it is on its way, never that they have it")
_COUNTS: Final[str] = "The call is all that the lesson still lacks, so the message may promise that the lesson counts with it. "
_COUNTS_NOT: Final[str] = (
    "The call alone does not make this lesson count{lacks}, so the message does not promise it: it says what the call brings "
    "them, and that the rest follows in the next lesson. ")
_LACKS: Final[str] = ", since {ids} of its line {have} no answer yet"
_LINE: Final[str] = "The plan proposed {words}; what the evening showed comes first. "


@dataclass(frozen=True)
class Left:
    lesson: SittingRecord
    open: bool
    owed: bool
    sheet: bool = False


@dataclass(frozen=True)
class End:
    fields: Mapping[str, Any]
    message: str = ""


def _held(talk: FoldTalk, lesson: SittingRecord) -> bool:
    if lesson.by_code_alone:
        return False
    if lesson.record.get("words") or lesson.record.get("phrases") or any(
            e.envelope.on == lesson.performed_on and e.evidence_kind != HOMEWORK_DONE and not before_review(e)
            for e in talk.evidence):
        return True
    return any(t.words.strip() and t.at > lesson.opened_at and (lesson.closed_at is None or t.at < lesson.closed_at)
               for t in talk.turns)


def _sheet_since(lesson: SittingRecord) -> bool:
    """Whether its call has a sheet written since the evening (module docstring)."""
    return any(SHEET_FIELD in a.record for a in lesson.amendments) or (
        lesson.closed_by == FOLD and bool(lesson.record.get(SHEET_FIELD)))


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
    if owes_its_call(lesson):
        owed, sheet = not homework_set(lesson.record) and kept_homework(lesson) is None, not _sheet_since(lesson)
    else:
        owed, sheet = not (homework_is_in(lesson.record) or lesson.record.get(HOMEWORK_PARAM) or kept_homework(lesson)), False
    return Left(lesson, now is not None, owed, sheet) if owed or sheet or now is not None else None


def _day(day: date) -> str:
    return f"{day:%a} {day.isoformat()}"


def _fields() -> str:
    """The parts of a sheet as its tool declares them: the fold has no tool, and the two must not part."""
    schema = sheet_schema()

    def said(name: str, piece: Mapping[str, Any], needed: bool) -> str:
        items = piece.get("items", {}).get("properties", {})
        inner = "".join(f" `{key}`: {part['description']}" for key, part in items.items())
        values = f" One of {', '.join(piece['enum'])}." if "enum" in piece else ""
        kind = ", a list of objects" if items else ""
        return f"`{name}`{kind}{'' if needed else ', may be left out'}: {piece['description']}{values}{inner}"

    return " ".join(said(name, piece, name in schema["required"]) for name, piece in schema["properties"].items())


def _counts(talk: FoldTalk, lesson: SittingRecord) -> str:
    """Whether the lesson counts with its call, told by what judges its close: an open one as the fold would leave it now."""
    standing = talk.facts.standing
    if standing is None:
        return _COUNTS_NOT.format(lacks="")
    record, view = standing.ended(lesson, LESSON_BOX, FOLD, talk.evidence)
    if owes_alone(LESSON_BOX, record):
        return _COUNTS
    missing = missing_things(LESSON_BOX, view)
    return _COUNTS_NOT.format(lacks=_LACKS.format(ids=", ".join(missing), have="have" if len(missing) > 1 else "has") if missing else "")


def _of_the_call(talk: FoldTalk, found: Left) -> str:
    """What is asked for the call the lesson owes."""
    record = found.lesson.record
    said: List[str] = []
    if found.sheet:
        said.append(_SHEET.format(stands=_STANDS if record.get(SHEET_FIELD) else _NO_SHEET, fields=_fields()))
    if found.owed:
        said.append(_TASK_MESSAGE.format(counts=_counts(talk, found.lesson), on_record="" if found.sheet else " on record"))
    elif found.sheet:
        kept = kept_homework(found.lesson)
        task = homework_set(record) or (kept.text if kept is not None else "")
        said.append(_TASK_GIVEN.format(task=signal_value(cut_at_word(task, _TASK_CAP), _TASK_CAP)))
    return ". ".join(said)


def left_text(talk: FoldTalk, found: Left) -> str:
    lesson, standing = found.lesson, talk.facts.standing
    owes = owes_its_call(lesson)
    said = (_OPEN if found.open else _CALL_CLOSED if owes else _CLOSED).format(day=_day(lesson.performed_on), id=lesson.envelope.id)
    if owes:
        asked = _of_the_call(talk, found)
        return ". ".join(part for part in (said, _CALL_OPEN if found.open and asked else "", asked) if part)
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


def _of_call(item: FoldItem, found: Left, fields: Dict[str, Any], message: str, known: Collection[str]) -> Union[Refusal, End]:
    """The end of a lesson that owes its call: the message goes out with a sheet that holds, or nothing is written."""
    if found.owed and (not message or names_none(message)):
        return Refusal.FIELDS
    if found.sheet:
        sheet = parse_sheet(item.write.fields.get(SHEET_PARAM), known)
        if isinstance(sheet, str):
            return Refusal.FIELDS
        fields = {**fields, SHEET_FIELD: sheet_text(sheet)}
    if found.owed and found.lesson.record.get(HOMEWORK_PARAM):
        fields = {**fields, HOMEWORK_PARAM: None}       # a "none" on record says nothing of a call, and would hold the text back
    return End(fields, message)


def lesson_end(item: FoldItem, known: Collection[str] = ()) -> Union[Refusal, End, Already]:
    """What the item writes for the lesson it names; a lesson the first try of this same fold has ended is `ALREADY`."""
    sent, found, named = item.write.fields.get(MESSAGE_PARAM), left(item.talk), item.write.record
    if found is None or found.lesson.envelope.id != named:
        ended = next((s for s in item.talk.facts.recent_sittings if s.envelope.id == named), None)
        return ALREADY if ended is not None and ended.closed_by == FOLD else Refusal.NO_GAP
    fields: Dict[str, Any] = {}
    if found.open:
        fields = {RAN_FIELD: CUT_SHORT, STOPPED_WORDS_FIELD: cut_at_word(item.write.why, _WHY_CAP)}
    message = sent.strip() if isinstance(sent, str) and found.owed else ""
    if owes_its_call(found.lesson):
        return _of_call(item, found, fields, message, known)
    if found.owed and not message:
        return Refusal.FIELDS                   # the next fold asks again, and an open lesson ends with its day
    if message and wants_none(message):
        return End({**fields, HOMEWORK_PARAM: message}) if _said(item.talk, message) else Refusal.NOT_THEIR_WORD
    return End(fields, message)
