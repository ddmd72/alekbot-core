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
| `next_up` | the phrases the coming line brings, else what it is about (`word_lists.next_up`) | no line is left |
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
| at a lesson: today's, open or closed; on a day with none, the line that comes next | the line's own `call` part | when the line names check tasks: `check`, with their ids |
| after the unit's last line, its result not written yet | the unit's final task as the course's map words it; without a map, the last `call` its plan had | yes, `unit`: its end is judged by what they do in it alone |
| anywhere else, or its row has no words | none: practice | |

A task that is no line's names no line, so a call of it is on record as evidence and never as a lesson of a line.

Public interface:
    CourseLine = (SittingLine, its fields)
    SpentUnit = (what the map says of the unit, the lines of its plan)
    CallCourse(language, first_language, how_to_talk, task, next_up, read, stage, in_unit, talk, pace,
               own_pace)
        .mode(mirrored) -> the learner's stage for the call; `mirrored`: the project's mode
        .way(mirrored) -> CallTalk, never without words and a pace
    CALL_ATTRIBUTES                                      the attributes it reads
    PHRASES_PART                                         the part of the pack copy that holds its phrases
    call_course(facts, active, today, coming, had_today, phrase_records, spent, running) -> CallCourse
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final, Iterable, Mapping, Optional, Sequence, Tuple

from ...code_signal import cut_at_word
from ...coaching.api import EntryStatus, Facts, SittingLine, ValueRecord
from ...voice_language_pair import LANGUAGE_NAMES
from ...voice_pace import VoicePace
from .call_measure import Measure
from .call_talk import CallTalk, call_talk, level_pace, pace_of
from .kept_call import TASK_MAX, CallTask
from .tutor_call_block import COURSE_WISHES_MAX
from .pack_records import said
from .vocabulary import CALL_PACE, FIRST_LANGUAGE, LANGUAGE, LEVEL, OTHER, STAGE
from .word_lists import NextUp, next_up

CourseLine = Tuple[SittingLine, Mapping[str, Any]]
SpentUnit = Tuple[Mapping[str, Any], Sequence[Mapping[str, Any]]]
_WISHES: Final[str] = "how_coached"
_BOUND_FOR, _SITUATIONS, _INTAKE = "bound_for", "situations", "intake"
CALL_ATTRIBUTES: Final[Tuple[str, ...]] = (LANGUAGE, FIRST_LANGUAGE, _WISHES, _BOUND_FOR, _SITUATIONS, STAGE, LEVEL)
_BY_EAR_AND_MOUTH: Final[Tuple[str, ...]] = ("listening", "speaking")
PHRASES_PART: Final[str] = "phrases"
INTAKE_TASK: Final[str] = (
    "a first sample, before the course is planned. A personal exchange, a role play of a situation of theirs, then a minute "
    "or two of talk of their own, with two questions a level above what they manage.")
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


def _line_task(line: Optional[CourseLine]) -> Optional[CallTask]:
    if line is None or not _words(line[1].get("call")):
        return None
    checks = tuple(str(c) for c in line[1].get("check_tasks") or ())
    return CallTask(_cut(_words(line[1].get("call"))), line[0], Measure.CHECK if checks else None, checks)


def _intake_task(facts: Facts) -> CallTask:
    """A situation still ahead of them, the soonest one with a day first."""
    ahead = [s for s in facts.values.get(_SITUATIONS, ()) if s.status != EntryStatus.ENDED.value
             and not s.fields.get("outcome") and _words(s.fields.get("text"))]
    ahead.sort(key=lambda s: str(s.fields.get("date") or "9999"))
    named = f" The situation: {_words(ahead[0].fields.get('text'))}" if ahead else ""
    return CallTask(_cut(INTAKE_TASK + named), None, Measure.INTAKE)


def _unit_task(spent: SpentUnit) -> Optional[CallTask]:
    mapped, lines = spent
    final = _words(mapped.get("what"))
    calls = [said for said in (_words(line.get("call")) for line in lines) if said]
    text = UNIT_TASK + final if final else calls[-1] if calls else ""
    return CallTask(_cut(text), None, Measure.UNIT) if text else None


def _in_intake(facts: Facts) -> bool:
    bound = facts.value(_BOUND_FOR)
    return bound is not None and bound.fields.get("value") == _INTAKE


def _task(facts: Facts, today: Optional[CourseLine], coming: Optional[CourseLine], had_today: bool,
          spent: Optional[SpentUnit]) -> Tuple[Optional[CallTask], Mapping[str, Any]]:
    """The call's task and the fields of the plan's line whose way of talking goes with it; empty for none."""
    if _in_intake(facts):
        return _intake_task(facts), {}
    line = today if had_today else coming
    of_line = _line_task(line)
    if of_line is not None and line is not None:
        return of_line, line[1]
    if spent is None:
        return None, {}
    return _unit_task(spent), next((of for of in reversed(spent[1]) if _words(of.get("call"))), {})


def call_course(facts: Facts, active: bool, today: Optional[CourseLine], coming: Optional[CourseLine],
                had_today: bool, phrase_records: Iterable[Mapping[str, Any]] = (),
                spent: Optional[SpentUnit] = None, running: bool = False) -> CallCourse:
    """The course as a call takes it. `today`: the line of today's lesson (None for one that runs no plan's
    line, `had_today` then says that there was a lesson); `coming`: the line that comes next; `phrase_records`: the
    phrases of the course's own copy of its pack; `spent`: the unit in progress when none of its lines is left;
    `running`: whether a unit is in progress."""
    stage = facts.value(STAGE)
    of_intake = _in_intake(facts) or (stage is not None and stage.envelope.by == _INTAKE)
    fields = coming[1] if coming is not None else {}
    task, briefed = _task(facts, today, coming, had_today, spent) if active else (None, {})
    return CallCourse(
        language=_language(facts, LANGUAGE), first_language=_language(facts, FIRST_LANGUAGE),
        how_to_talk=_wishes(facts),
        task=task,
        next_up=next_up(tuple(fields.get("items") or ()), str(fields.get("what") or ""), phrase_records),
        stage=str(stage.fields.get("value") or "") if stage is not None else "",
        in_unit=running and not of_intake, talk=_words(briefed.get("talk")), pace=pace_of(briefed.get("pace")),
        own_pace=_own_pace(facts))
