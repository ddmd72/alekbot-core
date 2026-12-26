"""What a tutor call bound to a Learning project opened with: the project's slug, the call's must_say_today list
(record id and word of each), in a course the pace its block named, and, where its plan had one, the call's task with its
line, as the block gave them at call start. Pure: stdlib and domain.

The call review scores only the words this list names (project_channels ENGINEERING § 16). The list is drawn when the
call starts, and the learner sends the call to the project later: by then a word may no longer be due, or another may
have become due, so the review never recomputes the list. `VoiceCallSetupService.prepare` writes the opening on the
call's call-kind record (`OPENING_FIELD`), the end-of-call report hands it to `TutorCallHandoff`, which keeps it with
the call's turns, and it travels on the `CallTextRequest` to `TutorCallService.send_call`, which writes it into the
kept call file. A tutor call without one is not bound to a project.

The task is kept for the same reason: a lesson held between the call and its review moves the course on, and the review
judges what this call was given (`kept_call.py`). A call without one is stored as it was before calls had tasks.
A practice (`CallTask.practice`) has a field of its own, since a revision from before practices refuses an opening whose task
it cannot read, and the call could not be sent: it leaves out a field it does not know. So has a task of no plan line that measures nothing, a talk or a situation played
once more.
The sheet of a lesson's call, with the lesson it is of, has a field of its own beside them for the same reason: a revision
from before sheets leaves it out and still sends the call, which is then evidence of no lesson.
The pace is kept because what was reported of the call's pace is told against it; a project that is no course has none.

`told` and `paces` are no part of the opening as it is stored: they are what the call's own record adds when it is sent, what
is to be told of how fast Lelik spoke and the paces themselves (`call_pace.py`), which travel to the type's call file source the one way the opening does.

`from_record` refuses anything but the shape `to_record` writes (None): a stored value is never repaired. The host
carries the opening as its neutral `CallOpening` (`domain/call_opening.py`), which `LessonOpening` implements.

Public interface:
    OPENING_FIELD
    LessonOpening(slug, words, task=None, pace=None, told=None, paces=None, sheet=None)
    LessonOpening.to_record() -> dict
    LessonOpening.from_record(value) -> Optional[LessonOpening]
"""
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

from ...voice_pace import VoicePace
from .call_pace import CallPaces, PaceTold
from .call_talk import pace_of
from .kept_call import CallTask, opened_from, opened_record
from .lesson_sheet import OpenedSheet
from .tutor_call_block import MustSayWord

_SLUG, _WORDS, _ID, _WORD, _TASK, _PACE = "slug", "words", "id", "word", "task", "pace"
_PRACTICE = "practice"
_SHEET = "sheet"
_TALK = "talk"                  # a task of no plan line that measures nothing

# The call-kind record's field a tutor call bound to a Learning project carries its opening under (absent: unbound).
OPENING_FIELD = "tutor_opening"


def _field_of(task: CallTask) -> str:
    return _PRACTICE if task.practice else _TALK if task.line is None and task.measure is None else _TASK


@dataclass(frozen=True)
class LessonOpening:
    slug: str
    words: Tuple[MustSayWord, ...]
    task: Optional[CallTask] = None
    pace: Optional[VoicePace] = None
    told: Optional[PaceTold] = None
    paces: Optional[CallPaces] = None
    sheet: Optional[OpenedSheet] = None

    @property
    def call_paces(self) -> Optional[CallPaces]:
        """The paces the review is given: those reported, else the pace the call was given; None for a call of no course."""
        return self.paces if self.pace is None or self.paces is not None else CallPaces(self.pace)

    def to_record(self) -> Dict[str, Any]:
        return {_SLUG: self.slug, _WORDS: [{_ID: w.record_id, _WORD: w.word} for w in self.words],
                **({_field_of(self.task): self.task.to_record()} if self.task is not None else {}),
                **({_PACE: self.pace.value} if self.pace is not None else {}),
                **({_SHEET: opened_record(self.sheet)} if self.sheet is not None else {})}

    @staticmethod
    def from_record(value: Any) -> Optional["LessonOpening"]:
        if not isinstance(value, dict):
            return None
        slug, words = value.get(_SLUG), value.get(_WORDS)
        if not isinstance(slug, str) or not slug or not isinstance(words, list):
            return None
        out = []
        for item in words:
            if not (isinstance(item, dict) and isinstance(item.get(_ID), str) and isinstance(item.get(_WORD), str)):
                return None
            out.append(MustSayWord(item[_ID], item[_WORD]))
        named = next((name for name in (_TASK, _PRACTICE, _TALK) if name in value), None)
        task = CallTask.from_record(value[named]) if named is not None else None
        if named is not None and (task is None or _field_of(task) != named):
            return None
        pace = pace_of(value.get(_PACE))
        if pace is None and _PACE in value:
            return None
        sheet = opened_from(value.get(_SHEET))
        if sheet is None and _SHEET in value:
            return None
        return LessonOpening(slug, tuple(out), task, pace, sheet=sheet)
