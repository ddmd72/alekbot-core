"""What a call takes from the course it belongs to (COACHING_PLATFORM_RFC §5.6.2). Pure: stdlib and domain.

A call of a Learning project that is no course has only the project's own files; a course knows more, and the call is
given the part a voice partner can use. Drawn once, when the call begins:

| Field | From | Empty when |
|---|---|---|
| `language`, `first_language` | the languages the course records, by their English name; the name given for one no pack covers | none is recorded |
| `how_to_talk` | the learner's open wishes about how they are taught, the newest first, whole ones as far as `COURSE_WISHES_MAX` allows | they have none |
| `task` | the `call` part of the line of today's lesson, open or closed; on a day with no lesson, of the line that comes next | the line has no such part, no line is left, or the course is paused or stopped: a call in a pause is practice |
| `next_up` | the phrases the coming line names, else what it is about (`word_lists.next_up`) | no line is left |
| `read` | False when the course could not be read: the call then runs without the rest | |

Public interface:
    CourseLine = (SittingLine, its fields)
    CallCourse(language, first_language, how_to_talk, task, next_up, read)
    CALL_ATTRIBUTES                                      the attributes it reads
    PHRASES_PART                                         the part of the pack copy that holds its phrases
    call_course(facts, active, today, coming, had_today, phrase_records) -> CallCourse
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final, Iterable, Mapping, Optional, Tuple

from ...coaching.api import EntryStatus, Facts, SittingLine, ValueRecord
from ...voice_language_pair import LANGUAGE_NAMES
from .kept_call import TASK_MAX, CallTask
from .tutor_call_block import COURSE_WISHES_MAX
from .vocabulary import FIRST_LANGUAGE, LANGUAGE, OTHER
from .word_lists import NextUp, next_up

CourseLine = Tuple[SittingLine, Mapping[str, Any]]
_WISHES: Final[str] = "how_coached"
CALL_ATTRIBUTES: Final[Tuple[str, ...]] = (LANGUAGE, FIRST_LANGUAGE, _WISHES)
PHRASES_PART: Final[str] = "phrases"


@dataclass(frozen=True)
class CallCourse:
    """See the module docstring."""

    language: str = ""
    first_language: str = ""
    how_to_talk: str = ""
    task: Optional[CallTask] = None
    next_up: NextUp = NextUp()
    read: bool = True


def _language(facts: Facts, attribute: str) -> str:
    held = facts.value(attribute)
    if held is None:
        return ""
    code, name = str(held.fields.get("value") or ""), str(held.fields.get("name") or "")
    return name if code == OTHER else LANGUAGE_NAMES.get(code, code)


def _said(entry: ValueRecord) -> str:
    return " ".join(str(entry.fields.get("text") or "").split())


def _wishes(facts: Facts) -> str:
    """The open wishes, the newest first. One that does not fit is left out whole, since half a wish may ask for the
    opposite; only one that is longer than all the room is cut, at a word."""
    held = [w for w in facts.values.get(_WISHES, ()) if w.status != EntryStatus.ENDED.value]
    out = ""
    for said in map(_said, sorted(held, key=lambda w: (w.envelope.on, w.envelope.at), reverse=True)):
        longer = "; ".join(part for part in (out, said) if part)
        if len(longer) <= COURSE_WISHES_MAX:
            out = longer
        elif not out:
            out = said[:COURSE_WISHES_MAX + 1].rsplit(" ", 1)[0][:COURSE_WISHES_MAX]
    return out


def _task(line: Optional[CourseLine]) -> Optional[CallTask]:
    text = " ".join(str(line[1].get("call") or "").split())[:TASK_MAX].rstrip() if line is not None else ""
    return CallTask(text, line[0]) if line is not None and text else None


def call_course(facts: Facts, active: bool, today: Optional[CourseLine], coming: Optional[CourseLine],
                had_today: bool, phrase_records: Iterable[Mapping[str, Any]] = ()) -> CallCourse:
    """The course as a call takes it. `today`: the line of today's lesson (None for one that runs no plan's
    line, `had_today` then says that there was a lesson); `coming`: the line that comes next; `phrase_records`: the
    phrases of the course's own copy of its pack."""
    fields = coming[1] if coming is not None else {}
    return CallCourse(
        language=_language(facts, LANGUAGE), first_language=_language(facts, FIRST_LANGUAGE),
        how_to_talk=_wishes(facts),
        task=_task(today if had_today else coming) if active else None,
        next_up=next_up(tuple(fields.get("items") or ()), str(fields.get("what") or ""), phrase_records))
