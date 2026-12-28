"""What a call takes from the course it belongs to (COACHING_PLATFORM_RFC §5.6.2). Pure: stdlib and domain.

The voice partner has nothing of the course but the call's block (`tutor_call_block.py`), and this is what the block is made
of. Drawn once, when the call begins:

| Field | From | Empty when |
|---|---|---|
| `language`, `first_language` | the languages the course records, by their English name; the name given for one no pack covers | none is recorded |
| `how_to_talk` | the learner's open wishes about how they are taught, the newest first, whole ones as far as `COURSE_WISHES_MAX` allows | they have none |
| `sheet`, `task` | the table below; never both | nothing waits, or the course was not read |
| `talk`, `pace` | the `manner` and `pace` of the sheet the call has its situation from. `way` fills each missing one in (`call_talk.py`) | the sheet has none, or the call has nothing of a sheet |
| `own_pace` | what code goes by where the coach named no pace: the one the learner last asked for in a call, else the one their level in listening and speaking starts at | neither is known |
| `next_up`, `next_about` | the phrases the coming line brings, else what it is about (`word_lists.next_up`); what it is about in any case | no line is left |
| `repeat` | whether a call before this one had the same situation; no measure is told so | |
| `named` | what the ids of a sheet stand for that are none of the learner's words: items, can-dos, check tasks | the caller gave none |
| `stage` | how far the learner is, as the course records it (`learning:stage`); `mode` gives the block's word for it | none is recorded |
| `read` | False when the course could not be read: the call then runs without the rest | |

**Which stage a call is told** (`CallCourse.mode`). The project's own mode mirrors the course's stage from the first unit on:
a stage takes effect with a unit, never inside one (`ModeMirror`). So with a unit running the call has the project's mode, as
the lessons' cards have. With none running, in the intake first of all, the project has no mode yet or an old one, and the
call has the stage as soon as it is recorded; so it does when the project has no mode at all. A later intake breaks into a
unit that has no result: what it finds holds at once, and still holds on the way from it to the next unit.

**What a call plays**, the first row that holds. Which sheet waits, and whether it is still its lesson's, is
`lesson_sheet.sheet_waiting`'s to say and nobody else's:

| The course | The call | Opens with |
|---|---|---|
| in the intake, the first or a later one, and not paused | how they speak: the steps the coach wrote last in this intake (`call_steps.py`); with none written, three things to do, others in each call of this intake (`INTAKE_TASKS`), the second with a situation of theirs, the third with what they like, when these are recorded | `task`, a measure `intake` |
| the lesson whose sheet waits owes its call, or a call broken off goes on; in a pause too | its sheet | `sheet` |
| the unit's lines are all run, its result not written yet, and no call is to come but a debt of an earlier lesson | the unit's final task as the course's map words it; without a map, the next rows | `task`, a measure `unit` |
| a sheet, but its call is in, or was sent and is being read | the same situation once more | `task` of no line, `repeat` |
| no lesson has a sheet yet, past the first steps and not paused | a talk of their own: a situation of theirs or, when none is there to be named, what they like | `task` of no line |
| anything else, a course that was not read among it | nothing: the call runs without a task | |

A lesson passed over with its call still owed holds nothing back, the unit's end neither, but the call stays owed: it is played
once the latest lesson's is in.
What a call opens with as a `task` is of no line and of no lesson: evidence of how the learner speaks and no more.

Public interface:
    CourseLine = (SittingLine, its fields)
    SpentUnit = (what the map says of the unit, the lines of its plan)
    CallCourse(language, first_language, how_to_talk, task, sheet, next_up, read, stage, in_unit, talk, pace, own_pace,
               next_about, repeat, named)
        .mode(mirrored) -> the learner's stage for the call; `mirrored`: the project's mode
        .way(mirrored) -> CallTalk, never without words and a pace
    INTAKE_TASKS, INTAKE_TASK                            the tasks of an intake's calls in turn, and the first of them
    CALL_ATTRIBUTES                                      the attributes it reads
    PHRASES_PART                                         the part of the pack copy that holds its phrases
    call_course(facts, active, coming, sittings, calls, *, spent, running, phrase_records, named, versions,
                intake_calls, intake_steps) -> CallCourse
"""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Final, Iterable, Mapping, Optional, Sequence, Tuple

from ...code_signal import cut_at_word
from ...coaching.api import EntryStatus, Facts, PlanRecord, SittingLine, SittingRecord, ValueRecord
from ...voice_language_pair import LANGUAGE_NAMES
from ...voice_pace import VoicePace
from .assessment import assessment_going_on
from .call_measure import Measure
from .call_talk import CallTalk, call_talk, level_pace, pace_of
from .kept_call import TASK_MAX, CallTask
from .lesson_rule import CALL_FIELD, OWED, SHEET_FIELD
from .lesson_sheet import CallStands, HeldCall, OpenedSheet, Waiting, call_of, sheet_waiting
from .pack_records import said
from .tutor_call_block import COURSE_WISHES_MAX
from .vocabulary import CALL_PACE, FIRST_LANGUAGE, LANGUAGE, LEVEL, OTHER, STAGE
from .word_lists import NextUp, next_up

CourseLine = Tuple[SittingLine, Mapping[str, Any]]
SpentUnit = Tuple[Mapping[str, Any], Sequence[Mapping[str, Any]]]
_WISHES: Final[str] = "how_coached"
_BOUND_FOR, _START, _INTAKE, SITUATIONS, INTERESTS = "bound_for", "start", "intake", "situations", "interests"
CALL_ATTRIBUTES: Final[Tuple[str, ...]] = (LANGUAGE, FIRST_LANGUAGE, _WISHES, _BOUND_FOR, SITUATIONS, STAGE, LEVEL, INTERESTS)
_BY_EAR_AND_MOUTH: Final[Tuple[str, ...]] = ("listening", "speaking")
PHRASES_PART: Final[str] = "phrases"
_NONE_NAMED: Final[Mapping[str, str]] = MappingProxyType({})
# The calls of an intake: what stands before every task, and the task of each call in turn, the last one for any after it.
INTAKE_CALL: Final[str] = (
    "a call of a meeting before the course is planned. Three things follow, each in a situation of its own; take "
    "them in this order. As one begins, tell them in a sentence who you are now and what they want from you. Let "
    "them do it as far as they get alone: when it comes easily, ask for more of the same; when little comes, "
    "take it in its simplest form. Then go on to the next, and stop when they have had enough. ")
_FIRST: Final[str] = (
    "1. They say who they are. You are somebody they have just met and want to know whom you are talking to. 2. "
    "They tell what they did on their last free day, in the order it happened. You are a friend who was away. 3. "
    "They settle a time to meet. You are an acquaintance with little time, and the first day they name does not "
    "suit you.")
_SECOND: Final[str] = (
    "1. They explain what is wrong with something they bought. You are the seller, you know nothing of it yet, "
    "and you ask until it is clear to you. {refused} 3. They tell of a day that went otherwise than planned, to "
    "its end. You are yourself, and you listen.")
_REFUSED: Final[str] = (
    "2. They hold to what they need when it is refused. You are the other side of this situation of theirs, and "
    "you object once, with a reason: {situation}")
_REFUSED_BY_A_CLERK: Final[str] = (
    "2. They hold to what they need when it is refused. You are a clerk who wants to send them away until next "
    "week, and you object once, with a reason.")
_THIRD: Final[str] = (
    "1. They stand up for an opinion of theirs. You are a friend who thinks the opposite. {about} 2. They "
    "explain how to do something they know well, step by step. You are new to it and have to do it tomorrow. 3. "
    "They pass on what somebody else told or asked them lately. You are a relative who was not there.")
_LIKED_ONES: Final[str] = "It is about one of these: {liked}."
_ANYTHING: Final[str] = "Let them name the thing."
_FOURTH: Final[str] = (
    "1. They find out what they need to know. You work at the desk of a course they may join, and you answer "
    "only what is asked. 2. They compare two things. You are a friend who has to choose between a flat in the "
    "centre and a cheaper one far out, and you ask what speaks for each. 3. They say what they mean to change in "
    "the coming year. You are yourself, and you ask on.")
INTAKE_TASKS: Final[Tuple[str, ...]] = tuple(INTAKE_CALL + task for task in (_FIRST, _SECOND, _THIRD, _FOURTH))
INTAKE_TASK: Final[str] = INTAKE_TASKS[0]
WAITING_TALK: Final[str] = "a talk of their own; nothing is tested. A personal exchange, then "
_OF_A_SITUATION: Final[str] = "a role play of a situation of theirs. The situation: "
_OF_WHAT_THEY_LIKE: Final[str] = "something they like: they tell, you ask. "
_LIKED: Final[str] = "What they said they like: "
UNIT_TASK: Final[str] = "the final task of their unit, done whole: "


@dataclass(frozen=True)
class CallCourse:
    """See the module docstring."""

    language: str = ""
    first_language: str = ""
    how_to_talk: str = ""
    task: Optional[CallTask] = None
    sheet: Optional[OpenedSheet] = None
    next_up: NextUp = NextUp()
    read: bool = True
    stage: str = ""
    in_unit: bool = False
    talk: str = ""
    pace: Optional[VoicePace] = None
    own_pace: Optional[VoicePace] = None
    next_about: str = ""
    repeat: bool = False
    named: Mapping[str, str] = _NONE_NAMED

    def mode(self, mirrored: str) -> str:
        """The learner's stage for this call (module docstring); `mirrored`: the project's mode."""
        return mirrored if self.in_unit and mirrored else self.stage or mirrored

    def way(self, mirrored: str) -> CallTalk:
        """How to talk in this call: as the coach wrote it, each missing part filled in by code."""
        return call_talk(self.mode(mirrored), self.talk, self.pace, bool(self.how_to_talk), self.own_pace)


def _language(facts: Facts, attribute: str) -> str:
    held = facts.value(attribute)
    if held is None:
        return ""
    code, name = str(held.fields.get("value") or ""), str(held.fields.get("name") or "")
    return name if code == OTHER else LANGUAGE_NAMES.get(code, code)


def course_language(facts: Facts) -> str:
    """The language learned, by its English name ("" while none is set)."""
    return _language(facts, LANGUAGE)


def _own_pace(facts: Facts) -> Optional[VoicePace]:
    """A pace asked for holds until the learner asks for another one, whichever level they reach meanwhile."""
    asked = facts.latest_evidence.get(CALL_PACE)
    return (pace_of(asked.fields.get("value")) if asked is not None else None) or level_pace(
        said(facts, LEVEL, skill) for skill in _BY_EAR_AND_MOUTH)


def _words(value: Any) -> str:
    return " ".join(str(value or "").split())


def _said(entry: ValueRecord) -> str:
    return _words(entry.fields.get("text"))


def _wishes(facts: Facts) -> str:
    """The open wishes, the newest first. One that does not fit is left out whole, since half a wish may ask for the
    opposite; only one that is longer than all the room is cut, at a word."""
    held = [w for w in facts.values.get(_WISHES, ()) if w.status != EntryStatus.ENDED.value]
    out = ""
    for wish in map(_said, sorted(held, key=lambda w: (w.envelope.on, w.envelope.at), reverse=True)):
        longer = "; ".join(part for part in (out, wish) if part)
        if len(longer) <= COURSE_WISHES_MAX:
            out = longer
        elif not out:
            out = cut_at_word(wish, COURSE_WISHES_MAX)
    return out


def _cut(text: str) -> str:
    return cut_at_word(text, TASK_MAX)


def _situation(facts: Facts) -> str:
    """A situation still ahead of them, the soonest one with a day first. One they would rather not name has an outcome."""
    ahead = [s for s in facts.values.get(SITUATIONS, ()) if s.status != EntryStatus.ENDED.value
             and not s.fields.get("outcome") and _words(s.fields.get("text"))]
    ahead.sort(key=lambda s: str(s.fields.get("date") or "9999"))
    return _said(ahead[0]) if ahead else ""


def _liked(facts: Facts) -> Tuple[str, ...]:
    """What they said they like, the newest first."""
    return tuple(w for v in sorted(facts.values.get(INTERESTS, ()), key=lambda v: (v.envelope.on, v.envelope.at), reverse=True)
                 if v.status != EntryStatus.ENDED.value and (w := _said(v)))


def _with_theirs(task: str, slot: str, entries: Sequence[str]) -> str:
    """`task` with the learner's `entries` in its `slot`: as many whole ones as leave the task's own words their room, or
    the first alone, cut at a word."""
    room = TASK_MAX - len(task.replace(slot, ""))
    kept = cut_at_word(entries[0], room)
    for entry in entries[1:]:
        if len(kept) + len("; ") + len(entry) > room:
            break
        kept += "; " + entry
    return task.replace(slot, kept)


def _intake_task(facts: Facts, before: int, steps: str) -> CallTask:
    """`steps`: what the coach wrote for the calls of this intake, played as it is. With none, each call has
    them do other things, so that together they show more than any one could; `before`: the calls of this intake that were read."""
    if steps:
        return CallTask(steps, None, Measure.INTAKE)
    situation, liked = _situation(facts), _liked(facts)
    task = INTAKE_TASKS[min(before, len(INTAKE_TASKS) - 1)]
    task = task.replace("{refused}", _REFUSED if situation else _REFUSED_BY_A_CLERK)
    task = task.replace("{about}", _LIKED_ONES if liked else _ANYTHING)
    if "{situation}" in task:
        task = _with_theirs(task, "{situation}", (situation,))
    elif "{liked}" in task:
        task = _with_theirs(task, "{liked}", liked)
    return CallTask(task, None, Measure.INTAKE)


def _waiting_talk(facts: Facts) -> Optional[CallTask]:
    """The talk of a course no lesson of which has a sheet: only one that is past its first steps, which end with
    `bound_for`."""
    bound = facts.value(_BOUND_FOR)
    if bound is None or bound.fields.get("value") == _START:
        return None
    situation, liked = _situation(facts), _liked(facts)
    about = (_OF_A_SITUATION + situation if situation else
             _OF_WHAT_THEY_LIKE + (_LIKED + "; ".join(liked) if liked else ""))
    return CallTask(_cut(WAITING_TALK + about.strip()), None)


def _unit_task(spent: SpentUnit) -> Optional[CallTask]:
    final = _words(spent[0].get("what"))
    return CallTask(_cut(UNIT_TASK + final), None, Measure.UNIT) if final else None


def _played(call: Optional[HeldCall], next_: OpenedSheet) -> bool:
    """Whether that call had the situation the next one has: the lesson may have a new sheet since, after one
    that was read above all."""
    return call is not None and call.stands not in (CallStands.NOT_UP, CallStands.READ) and call.played in (None, next_.sheet)


def _last_owes(sittings: Sequence[SittingRecord]) -> bool:
    """Whether the latest lesson with a sheet has a call to come still, one that was sent and is being read among them."""
    last = max((s for s in sittings if s.record.get(SHEET_FIELD)), key=lambda s: (s.performed_on, s.seq), default=None)
    return last is not None and last.record.get(CALL_FIELD) == OWED


def _final(waits: Optional[Waiting], sittings: Sequence[SittingRecord], spent: Optional[SpentUnit]) -> Optional[CallTask]:
    """The task of the unit's end, unless a call of a lesson comes before it (module docstring)."""
    if spent is None or _last_owes(sittings) or waits is not None and waits.of_lesson and not waits.late:
        return None
    return _unit_task(spent)


def _task(facts: Facts, active: bool, waits: Optional[Waiting]) -> Optional[CallTask]:
    """What the call plays when it is of no lesson and not the unit's end."""
    if waits is not None:
        return CallTask(waits.opened.sheet.situation, None)
    return _waiting_talk(facts) if active else None


def call_course(facts: Facts, active: bool, coming: Optional[CourseLine], sittings: Sequence[SittingRecord],
                calls: Sequence[HeldCall], *, spent: Optional[SpentUnit] = None, running: bool = False,
                phrase_records: Iterable[Mapping[str, Any]] = (), named: Mapping[str, str] = _NONE_NAMED,
                versions: Sequence[PlanRecord] = (), intake_calls: int = 0,
                intake_steps: str = "") -> CallCourse:
    """The course as a call takes it. `active`: neither paused nor stopped; `coming`: the line whose lesson comes next;
    `sittings`: the lessons of the look-back, in a pause too; `calls`: how the calls stand that no review has brought in;
    `spent`: the unit in progress when none of its lines is left; `running`: whether a unit is in progress; `phrase_records`:
    the phrases of the course's own copy of its pack; `named`: what an id of a sheet stands for; `versions`: the saved plans of the
    lessons' units; `intake_calls`: the calls of the intake under way that were read; `intake_steps`: the task written
    last in it (`steps_in_force`)."""
    stage, sampled = facts.value(STAGE), active and assessment_going_on(facts)
    of_intake = assessment_going_on(facts) or (stage is not None and stage.envelope.by == _INTAKE)
    waits = None if sampled else sheet_waiting(sittings, calls, versions)
    task = _intake_task(facts, intake_calls, intake_steps) if sampled else _final(waits, sittings, spent) if active else None
    sheet = waits.opened if task is None and waits is not None and waits.of_lesson else None
    if task is None and sheet is None:
        task = _task(facts, active, waits)
    # The sheet the call has its situation from: its own, or the one it plays once more.
    played = waits.opened if waits is not None and (task is None or task.measure is None) else None
    fields = coming[1] if coming is not None else {}
    what = str(fields.get("what") or "")
    return CallCourse(
        language=_language(facts, LANGUAGE), first_language=_language(facts, FIRST_LANGUAGE), how_to_talk=_wishes(facts),
        task=task, sheet=sheet,
        next_up=next_up(tuple(fields.get("items") or ()), what, tuple(phrase_records), fields.get("to_say")),
        stage=str(stage.fields.get("value") or "") if stage is not None else "", in_unit=running and not of_intake,
        talk=_words(played.sheet.manner) if played is not None else "", pace=played.sheet.pace if played is not None else None,
        own_pace=_own_pace(facts), next_about=_words(what),
        repeat=played is not None and (sheet is None or sheet.sheet.measure is None and _played(call_of(calls, sheet.lesson), sheet)),
        named=named)
