"""What a tutor call bound to a Learning project opened with: the project's slug and the call's must_say_today list
(record id and word of each), as the block gave them at call start. Pure: stdlib and domain.

The call review scores only the words this list names (project_channels ENGINEERING § 16). The list is drawn when the
call starts, and the learner sends the call to the project later: by then a word may no longer be due, or another may
have become due, so the review never recomputes the list. `VoiceCallSetupService.prepare` writes the opening on the
call's call-kind record (`OPENING_FIELD`), the end-of-call report hands it to `TutorCallHandoff`, which keeps it with
the call's turns, and it travels on the `CallTextRequest` to `TutorCallService.send_call`, which writes it into the
kept call file. A tutor call without one is not bound to a project.

`from_record` refuses anything but the shape `to_record` writes (None): a stored value is never repaired. The host
carries the opening as its neutral `CallOpening` (`domain/call_opening.py`), which `LessonOpening` implements.

Public interface:
    OPENING_FIELD
    LessonOpening(slug, words)
    LessonOpening.to_record() -> dict
    LessonOpening.from_record(value) -> Optional[LessonOpening]
"""
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

from .tutor_call_block import MustSayWord

_SLUG, _WORDS, _ID, _WORD = "slug", "words", "id", "word"

# The call-kind record's field a tutor call bound to a Learning project carries its opening under (absent: unbound).
OPENING_FIELD = "tutor_opening"


@dataclass(frozen=True)
class LessonOpening:
    slug: str
    words: Tuple[MustSayWord, ...]

    def to_record(self) -> Dict[str, Any]:
        return {_SLUG: self.slug, _WORDS: [{_ID: w.record_id, _WORD: w.word} for w in self.words]}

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
        return LessonOpening(slug, tuple(out))
