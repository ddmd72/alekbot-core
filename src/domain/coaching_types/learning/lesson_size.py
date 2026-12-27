"""How large the last lessons were, beside the length agreed on (COACHING_PLATFORM_RFC
§5.3.4). Pure.

A plan is made before anybody knows how the evening goes, and one that holds too much loses whatever stands last. So the
tutor sees what the last lessons held in fact. The learner's messages are the measure (`SittingRecord.messages`): the chat
is asynchronous, so the hours between two of them are no lesson time and minutes cannot be read from it. These are facts
to plan by: no pace is worked out of them, and nothing is refused or capped by them.

The learner's homework of the evening is the lesson's call with Lelik, so the chat is no longer the whole of it: under the
counts one line says how much of a lesson the chat takes now, and how many new phrases go with it. A lesson that had its
call has been counted with a chat of that size already, so the line parts the two.

| Shown | Of |
|---|---|
| the length agreed on, in the learner's minutes | `learning:lesson_length`; left out while none is on record |
| the learner's messages | the kernel's count; left out for a lesson nobody counted: an old one, one reported afterwards, one that was a call itself |
| that it has a call of its own, and whether that is in | its record; how the call stands is said beside the voice tutor (`strands.voice_tutor`) |
| the parts finished, of those planned | its plan and the state the tutor gave; left out for a lesson with no plan |
| the new phrases, how it ended, homework | its record; the tutor writes a close whoever stopped the lesson, so one that stopped before the line's end says why and not who, unless the record's own words do |

With no lesson open the last `SHOWN` closed lessons stand there, newest first, and not one that code alone opened and
closed, which nobody held. With a lesson open nothing is said here: its plan was made by then, and the state of the plan
says how many messages it has had (`coaching/sitting_state.turns_line`).

Public interface:
    lesson_size(facts) -> str           the section's text, "" when there is nothing to say
"""
from __future__ import annotations

from typing import Final, List, Mapping, Optional, Tuple

from ...code_signal import cut_at_word, signal_value
from ...coaching.api import RAN_FIELD, STOPPED_FIELD, STOPPED_WORDS_FIELD, Facts, PartStands, SittingLine, SittingRecord
from .lesson_ops import homework_set
from .lesson_rule import CALL_FIELD, CUT_SHORT, FOLD, IN, OWED, SHEET, TUTOR
from .practice import last_lessons
from .vocabulary import LESSON_LENGTH, SENT_CALL_ORIGIN

SHOWN: Final[int] = 3
LAST_UNCOUNTED: Final[str] = ("SIZE OF THE LAST LESSONS{agreed} · what an evening held in fact, to weigh by how much the next can "
                              "hold")
LAST: Final[str] = LAST_UNCOUNTED + ("; messages are counted, not minutes, since a pause between two of them is no lesson time")
NONE_YET: Final[str] = ("LESSON LENGTH{agreed} · no lesson held lately to weigh the next by; the lesson's call with Lelik takes its "
                        "part of that length, so the chat has about two thirds of it, and three or four new phrases go with that")
OF_THE_CHAT: Final[str] = ("  the chat is only a part of a lesson, since its call with Lelik takes the rest: it holds about two thirds of {size}. "
                           "Three or four new phrases go with that, for the call is to bring each of them into use")
_COUNTED: Final[str] = "the messages of a lesson above without a call, and as many as one that has its call"
_UNCOUNTED: Final[str] = "an evening, by estimate, since no messages of these lessons were counted"
AGREED: Final[str] = " · agreed length: {minutes} minutes"
_READ: Final[int] = 20                                  # past the ones nobody held
# What the record says of a lesson that ended before its line: the tutor wrote the close, and need not be who stopped it.
_SHORT: Final[str] = "stopped before the line's end"
_STOPPED: Final[Mapping[str, str]] = {"too_much": "the line held more than one evening can", "stuck": "the learner got no further with it",
                                      "outside": "for something that has nothing to do with the line"}
_WORDS_CAP: Final[int] = 60
_CALL: Final[Mapping[str, str]] = {OWED: "has its call, which is still owed", IN: "has its call, which is in"}
_ENDED: Final[Mapping[str, str]] = {TUTOR: "ended by the tutor", SHEET: "ended with the phrase sheet",
                                    FOLD: "not ended in the talk: they fell silent",
                                    "day_end": "left open, closed by code at the day's end",
                                    "pause": "closed by code when a pause began"}


def _lessons(facts: Facts) -> Tuple[SittingRecord, ...]:
    return tuple(s for s in last_lessons(facts, _READ) if not s.by_code_alone)[:SHOWN]


def _messages(lesson: SittingRecord) -> str:
    counted = lesson.messages is not None and lesson.origin != SENT_CALL_ORIGIN
    return f"{lesson.messages} messages of theirs" if counted else ""


def _parts(lesson: SittingRecord) -> str:
    if lesson.plan is None:
        return ""
    planned = {part.id for part in lesson.plan.parts_now}
    finished = {p.id for p in lesson.state.parts if p.stands is PartStands.FINISHED} if lesson.state is not None else set()
    return f"{len(planned & finished)} of {len(planned)} parts finished"


def _stopped(lesson: SittingRecord) -> str:
    """Why it stopped: the reason's own words, or else what the record says in free ones."""
    named, words = str(lesson.record.get(STOPPED_FIELD) or ""), str(lesson.record.get(STOPPED_WORDS_FIELD) or "")
    return _STOPPED.get(named) or signal_value(cut_at_word(words or named, _WORDS_CAP), _WORDS_CAP) if words or named else ""


def _ended(lesson: SittingRecord) -> str:
    why = _stopped(lesson)
    short = bool(why) or lesson.record.get(RAN_FIELD) == CUT_SHORT
    by = _SHORT if short and lesson.closed_by == TUTOR else _ENDED.get(lesson.closed_by or "", f"ended by {lesson.closed_by}")
    return f"{by} ({why})" if why else by


def _told(lesson: SittingRecord) -> str:
    line = f", {lesson.line.line}" if isinstance(lesson.line, SittingLine) else ", a meeting of the intake"
    day = lesson.performed_on
    said = (_messages(lesson), _parts(lesson), f"new phrases: {len(lesson.record.get('words') or ())}", _ended(lesson),
            _CALL.get(str(lesson.record.get(CALL_FIELD) or ""), ""), "homework set" if homework_set(lesson.record) else "no homework on record")
    return f"  {day.strftime('%a')} {day.isoformat()}{line}: {'; '.join(p for p in said if p)}"


def _agreed(facts: Facts) -> str:
    held = facts.value(LESSON_LENGTH)
    minutes: Optional[object] = held.fields.get("minutes") if held is not None else None
    return AGREED.format(minutes=minutes) if minutes else ""


def lesson_size(facts: Facts) -> str:
    if facts.standing is not None and facts.standing.open_sitting is not None:
        return ""
    lessons, agreed = _lessons(facts), _agreed(facts)
    if not lessons:
        return NONE_YET.format(agreed=agreed) if agreed else ""
    counted = any(s.messages is not None and s.origin != SENT_CALL_ORIGIN for s in lessons)
    lines: List[str] = [(LAST if counted else LAST_UNCOUNTED).format(agreed=agreed), *map(_told, lessons),
                        OF_THE_CHAT.format(size=_COUNTED if counted else _UNCOUNTED)]
    return "\n".join(lines)
