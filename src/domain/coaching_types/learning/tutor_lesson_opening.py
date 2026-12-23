"""What a tutor call bound to a Learning project opened with: the project's slug, the call's must_say_today list
(record id and word of each) and, in a course whose plan had one, the call's task with its line, as the block gave them
at call start. Pure: stdlib and domain.

The call review scores only the words this list names (project_channels ENGINEERING § 16). The list is drawn when the
call starts, and the learner sends the call to the project later: by then a word may no longer be due, or another may
have become due, so the review never recomputes the list. `VoiceCallSetupService.prepare` writes the opening on the
call's call-kind record (`OPENING_FIELD`), the end-of-call report hands it to `TutorCallHandoff`, which keeps it with
the call's turns, and it travels on the `CallTextRequest` to `TutorCallService.send_call`, which writes it into the
kept call file. A tutor call without one is not bound to a project.

The task is kept for the same reason: a lesson held between the call and its review moves the course on, and the review
judges what this call was given (`kept_call.py`). A call without one is stored as it was before calls had tasks.

`from_record` refuses anything but the shape `to_record` writes (None): a stored value is never repaired. The host
carries the opening as its neutral `CallOpening` (`domain/call_opening.py`), which `LessonOpening` implements.

Public interface:
    OPENING_FIELD
    LessonOpening(slug, words, task=None)
    LessonOpening.to_record() -> dict
    LessonOpening.from_record(value) -> Optional[LessonOpening]
"""
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

from .kept_call import CallTask
from .tutor_call_block import MustSayWord

_SLUG, _WORDS, _ID, _WORD, _TASK = "slug", "words", "id", "word", "task"

# The call-kind record's field a tutor call bound to a Learning project carries its opening under (absent: unbound).
OPENING_FIELD = "tutor_opening"


@dataclass(frozen=True)
class LessonOpening:
    slug: str
    words: Tuple[MustSayWord, ...]
    task: Optional[CallTask] = None

    def to_record(self) -> Dict[str, Any]:
        return {_SLUG: self.slug, _WORDS: [{_ID: w.record_id, _WORD: w.word} for w in self.words],
                **({_TASK: self.task.to_record()} if self.task is not None else {})}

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
        task = CallTask.from_record(value[_TASK]) if _TASK in value else None
        if task is None and _TASK in value:
            return None
        return LessonOpening(slug, tuple(out), task)
