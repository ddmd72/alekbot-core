"""What a call takes from the course it belongs to (COACHING_PLATFORM_RFC §5.6.2). Pure: stdlib and domain.

A call of a Learning project that is no course has only the project's own files; a course knows more, and the call is
given the part a voice partner can use. Drawn once, when the call begins:

| Field | From | Empty when |
|---|---|---|
| `language`, `first_language` | the languages the course records, by their English name; the name given for one no pack covers | none is recorded |
| `how_to_talk` | the learner's open wishes about how they are taught, the newest first, whole ones as far as `COURSE_WISHES_MAX` allows | they have none |
| `task` | the table below | the course is paused or stopped: a call in a pause is practice |
| `talk`, `pace` | how to talk in the call: the words and the pace the plan's line has beside the `call` the task is of; after the unit's last line, its last line with a `call`. `way` fills each missing one in (`call_talk.py`) | the line has none, or the call is of no line |
| `own_pace` | what code goes by where the coach named no pace: the one the learner last asked for in a call, else the one their level in listening and speaking starts at | neither is known |
| `next_up`, `next_about` | the phrases the coming line brings, else what it is about (`word_lists.next_up`); what it is about in any case. A call that plays the coming line's own `call` is that line, so the one after it comes next | no line is left |
| `scene` | what names the phrases that belong to the task of a plan line (`call_scene.scene_of`) | the call is of no line |
| `called_before`, `last_call` | whether a call of the course is on record: a call is told that none is; the day of the last one, by which the call's list knows what a call passed over (`call_word_lists.py`) | `last_call`: none is, or the scene has no phrase of its own to go first |
| `agreed`, `real_talk` | the agreement on this call in the records' words, a length among them; the dated talk in the learner's life the unit prepares, once it is near (`call_scene.py`) | none is on record, or the course is paused or stopped; with no task, no `real_talk` |
| `repeat` | whether a call before this one opened with the same scene, as far as the records hold (`call_scene.played`); no measure is told so | |
| `stage` | how far the learner is, as the course records it (`learning:stage`); `mode` gives the block's word for it | none is recorded |
| `read` | False when the course could not be read: the call then runs without the rest | |

**Which stage a call is told** (`CallCourse.mode`). The project's own mode mirrors the course's stage from the first unit on:
a stage takes effect with a unit, never inside one (`ModeMirror`). So with a unit running the call has the project's mode, as
the lessons' cards have. With none running, in the intake first of all, the project has no mode yet or an old one, and the
call has the stage as soon as it is recorded; so it does when the project has no mode at all. A later intake breaks into a
unit that has no result: what it finds holds at once, and still holds on the way from it to the next unit.

Which task a call gets, the first row that holds. A voice partner with no task makes one up, so each stretch of a course
in which a call can say something of the learner gives it one:

| The course stands | The task | A measure (`call_measure.py`) |
|---|---|---|
| in the intake, the first or a later one | how they speak: the samples `coach-intake` asks a call for, with a situation of theirs when one is recorded | yes, `intake` |
| at a lesson that is a call: today's, one agreed for a day, one due and not held (`call_scene.waiting`) | the line's `call` | when the line names check tasks: `check`, with their ids |
| after the unit's last line, its result not written yet | the unit's final task as the course's map words it; without a map, the last `call` its plan had | yes, `unit`: its end is judged by what they do in it alone |
| anywhere else, the days between two units too | the scene of the lesson held last, for the learner's own practice (`call_scene.last_lessons`) | |
| with no lesson to practise: none was held yet, or a check alone | the coming line's scene; its `call` is a lesson, as in the second row | as the second row |
| with no line at all: the intake is over and no unit is planned yet | a talk of their own: a situation of theirs, or, when none is there to be named, what they like; a practice, since nothing is sampled any more | |
| its row has no words, a plan from before `practice`, or the course is not begun | none: practice of the lists | |

A task that is no line's names no line, so a call of it is on record as evidence and never as a lesson of a line. A practice
is such a task (`CallTask.practice`), though its scene is a line's.

Public interface:
    SpentUnit = (what the map says of the unit, the lines of its plan)
    CallCourse(language, first_language, how_to_talk, task, next_up, read, stage, in_unit, talk, pace,
               own_pace, scene, next_about, called_before, agreed, real_talk, repeat, last_call)
        .mode(mirrored) -> the learner's stage for the call; `mirrored`: the project's mode
        .way(mirrored) -> CallTalk, never without words and a pace
        .known -> what the block tells of the call beside its task, by the block's names; only what is known
    CALL_ATTRIBUTES                                      the attributes it reads
    PHRASES_PART                                         the part of the pack copy that holds its phrases
    call_course(facts, active, today, coming, had_today, phrase_records, spent, running, unit, kept) -> CallCourse
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from typing import Any, Dict, Final, Iterable, Mapping, Optional, Sequence, Tuple

from ...code_signal import cut_at_word
from ...coaching.api import EntryStatus, Facts, ValueRecord
from ...voice_language_pair import LANGUAGE_NAMES
from ...voice_pace import VoicePace
from .call_measure import Measure
from .call_scene import (EVENTS, SITUATIONS, CourseLine, Scene, UnitPlan, Waiting, agreed_call, agreed_line, agreed_words,
                         first_call, last_call, last_lessons, played, real_talk, scene_of, scene_text, waiting)
from .call_talk import CallTalk, call_talk, level_pace, pace_of
from .call_unread import unread_lines
from .kept_call import TASK_MAX, CallTask
from .tutor_call_block import AGREED, COURSE_WISHES_MAX, FIRST_CALL, PRACTICE, REAL_TALK, REPEAT
from .pack_records import said
from .vocabulary import CALL_PACE, FIRST_LANGUAGE, LANGUAGE, LEVEL, OTHER, STAGE
from .word_lists import NextUp, next_up

SpentUnit = Tuple[Mapping[str, Any], Sequence[Mapping[str, Any]]]
_WISHES: Final[str] = "how_coached"
_BOUND_FOR, _START, _INTAKE, INTERESTS = "bound_for", "start", "intake", "interests"
# `availability` and `agreed_dates` say which days are lesson days (`agreed_days`).
CALL_ATTRIBUTES: Final[Tuple[str, ...]] = (LANGUAGE, FIRST_LANGUAGE, _WISHES, _BOUND_FOR, SITUATIONS, STAGE, LEVEL, EVENTS,
                                           "availability", "agreed_dates", INTERESTS)
_BY_EAR_AND_MOUTH: Final[Tuple[str, ...]] = ("listening", "speaking")
PHRASES_PART: Final[str] = "phrases"
INTAKE_TASK: Final[str] = (
    "a first sample, before the course is planned. A personal exchange, a role play of a situation of theirs, then a minute "
    "or two of talk of their own, with two questions a level above what they manage.")
WAITING_TALK: Final[str] = "a talk of their own while their course is being planned; nothing is tested. A personal exchange, then "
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
    next_up: NextUp = NextUp()
    read: bool = True
    stage: str = ""
    in_unit: bool = False
    talk: str = ""
    pace: Optional[VoicePace] = None
    own_pace: Optional[VoicePace] = None
    scene: Scene = Scene()
    next_about: str = ""
    called_before: bool = False
    agreed: str = ""
    real_talk: str = ""
    repeat: bool = False
    last_call: Optional[date] = None

    @property
    def known(self) -> Mapping[str, str]:
        """What the block tells of the call beside its task; a course that was not read tells nothing."""
        practice = self.task is not None and self.task.practice
        told: Dict[str, str] = {FIRST_CALL: "yes" if self.read and not self.called_before else "", AGREED: self.agreed,
                                REAL_TALK: self.real_talk, PRACTICE: "yes" if practice else "",
                                REPEAT: "yes" if self.repeat else ""}
        return {name: value for name, value in told.items() if value}

    def mode(self, mirrored: str) -> str:
        """The learner's stage for this call (module docstring); `mirrored`: the project's mode."""
        return mirrored if self.in_unit and mirrored else self.stage or mirrored

    def way(self, mirrored: str) -> CallTalk:
        """How to talk in this call: as the plan's line has it, each missing part filled in by code."""
        return call_talk(self.mode(mirrored), self.talk, self.pace, bool(self.how_to_talk), self.own_pace)


def _language(facts: Facts, attribute: str) -> str:
    held = facts.value(attribute)
    if held is None:
        return ""
    code, name = str(held.fields.get("value") or ""), str(held.fields.get("name") or "")
    return name if code == OTHER else LANGUAGE_NAMES.get(code, code)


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


def _scene_task(scene: Waiting) -> CallTask:
    if scene.practice:
        return CallTask(_cut(scene.text), None, practice=True)
    checks = tuple(str(c) for c in scene.line[1].get("check_tasks") or ())
    return CallTask(_cut(scene.text), scene.line[0], Measure.CHECK if checks else None, checks)


def _situation(facts: Facts) -> str:
    """A situation still ahead of them, the soonest one with a day first. One they would rather not name has an outcome."""
    ahead = [s for s in facts.values.get(SITUATIONS, ()) if s.status != EntryStatus.ENDED.value
             and not s.fields.get("outcome") and _words(s.fields.get("text"))]
    ahead.sort(key=lambda s: str(s.fields.get("date") or "9999"))
    return _said(ahead[0]) if ahead else ""


def _intake_task(facts: Facts) -> CallTask:
    situation = _situation(facts)
    return CallTask(_cut(INTAKE_TASK + (f" The situation: {situation}" if situation else "")), None, Measure.INTAKE)


def _waiting_talk(facts: Facts) -> Optional[CallTask]:
    """The talk of a course that has no line to play: only one that is past its first steps, which end with `bound_for`."""
    bound = facts.value(_BOUND_FOR)
    if bound is None or bound.fields.get("value") == _START:
        return None
    situation = _situation(facts)
    liked = [w for v in sorted(facts.values.get(INTERESTS, ()), key=lambda v: (v.envelope.on, v.envelope.at), reverse=True)
             if v.status != EntryStatus.ENDED.value and (w := _said(v))]
    about = (_OF_A_SITUATION + situation if situation else
             _OF_WHAT_THEY_LIKE + (_LIKED + "; ".join(liked) if liked else ""))
    return CallTask(_cut(WAITING_TALK + about.strip()), None, practice=True)


def _unit_task(spent: SpentUnit) -> Optional[CallTask]:
    mapped, lines = spent
    final = _words(mapped.get("what"))
    calls = [said for said in (_words(line.get("call")) for line in lines) if said]
    text = UNIT_TASK + final if final else calls[-1] if calls else ""
    return CallTask(_cut(text), None, Measure.UNIT) if text else None


def _in_intake(facts: Facts) -> bool:
    bound = facts.value(_BOUND_FOR)
    return bound is not None and bound.fields.get("value") == _INTAKE


def _task(facts: Facts, today: Optional[CourseLine], coming: Optional[CourseLine], had_today: bool, agreed: Optional[CourseLine],
          spent: Optional[SpentUnit], unit: UnitPlan) -> Tuple[Optional[CallTask], Optional[Waiting], Mapping[str, Any]]:
    """The call's task, the scene it is when it is a line's, and the fields of the line whose way of talking goes with it;
    empty for none."""
    if _in_intake(facts):
        return _intake_task(facts), None, {}
    held = today if had_today else None
    scene = waiting(facts, unit, held, had_today, coming, agreed)
    if scene is None and spent is not None:
        final = _unit_task(spent)
        if final is not None:
            called = [of for of in spent[1] if _words(of.get("call"))] or [of for of in spent[1] if scene_text(of)]
            return final, None, called[-1] if called else {}
    scene = scene or last_lessons(unit, held, coming)
    if scene is None:
        return _waiting_talk(facts) if coming is None and held is None else None, None, {}
    return _scene_task(scene), scene, scene.line[1]


def call_course(facts: Facts, active: bool, today: Optional[CourseLine], coming: Optional[CourseLine],
                had_today: bool, phrase_records: Iterable[Mapping[str, Any]] = (),
                spent: Optional[SpentUnit] = None, running: bool = False, unit: UnitPlan = UnitPlan(),
                kept: Iterable[str] = ()) -> CallCourse:
    """The course as a call takes it. `today`: the line of today's lesson (None for one that runs no plan's
    line, `had_today` then says that there was a lesson); `coming`: the line that comes next; `phrase_records`: the
    phrases of the course's own copy of its pack; `spent`: the unit in progress when none of its lines is left;
    `running`: whether a unit is in progress; `unit`: its plan in force, with the lessons held; `kept`: the scenes that calls not
    sent, and kept for now, opened with."""
    stage, records, unsent = facts.value(STAGE), tuple(phrase_records), tuple(kept)
    of_intake = _in_intake(facts) or (stage is not None and stage.envelope.by == _INTAKE)
    unit = replace(unit, unread=unread_lines(facts))
    agreed = agreed_call(facts, unit) if active else None
    task, played_scene, briefed = _task(facts, today, coming, had_today, agreed_line(facts, unit, coming, agreed), spent,
                                        unit) if active else (None, None, {})
    line = played_scene.line if played_scene is not None else None
    lesson = played_scene is not None and not played_scene.practice
    scene = scene_of(line, unit, records) if line is not None else Scene()
    after = unit.after(coming) if lesson and line is not None and coming is not None and line[0] == coming[0] else coming
    fields = after[1] if after is not None else {}
    what = str(fields.get("what") or "")
    return CallCourse(
        language=_language(facts, LANGUAGE), first_language=_language(facts, FIRST_LANGUAGE),
        how_to_talk=_wishes(facts),
        task=task,
        next_up=next_up(tuple(fields.get("items") or ()), what, records, fields.get("to_say")),
        stage=str(stage.fields.get("value") or "") if stage is not None else "",
        in_unit=running and not of_intake, talk=_words(briefed.get("talk")), pace=pace_of(briefed.get("pace")),
        own_pace=_own_pace(facts), scene=scene,
        next_about=_words(what), called_before=not first_call(facts, unit) or bool(unsent), agreed=agreed_words(agreed),
        real_talk=real_talk(facts, unit, agreed) if task is not None and task.measure is not Measure.INTAKE else "",
        repeat=(task is not None and task.measure is None
                and (played(facts, unsent, played_scene.text if played_scene is not None else task.text)
                     or line is not None and unit.was_played(line[0]))),
        last_call=last_call(facts, unit) if scene != Scene() else None)
