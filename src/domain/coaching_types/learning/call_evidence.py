"""What a course holds of one call, when the call is read again (COACHING_PLATFORM_RFC §5.6.2). Pure.

A review that failed on the way may have written part of what it found, and the next reading is another run of a model: it
chooses other words of the same moment, or judges them otherwise, so the kernel, which knows a quote of a file by its exact
words and fields, would keep both. Here one judgement of one thing in one call is one piece, and the first stands:

| Evidence | The same thing |
|---|---|
| `learning:check_task`, `learning:can_do_attempt`, `learning:task_step` | the same task, the same can-do on the same prompt, the same step, in the same skill, whatever was quoted: a call holds each once |
| `learning:verdict`, `learning:error`, `learning:sample` | the same item (or mistake) in the same skill, on words that overlap: a second use of a form elsewhere in the call is another piece |

It is asked only against what stood when the run began, so what one reading writes of a call is never measured against
itself.

What a reading of the whole call wrote before its review (`before_review`) shows no review and is none's work: the places not
followed, and the bricks of a call of the intake (`call_talk_read.py`). Whoever asks what a review left, or when one was, passes it by.

Public interface:
    before_review(e) -> bool                        see above; `e`: evidence
    RECORDED_FIELD                                  where a run's file carries what is held (`RunFile.about`)
    HeldPiece(kind, fields, words)                  .to_record() -> dict
    BY_CODE                                         the kernel's actor of what code writes
    held_pieces(value) -> Tuple[HeldPiece, ...]     from the run file's value; what does not read is left out
    already_held(item, held, lines) -> bool         `item`: an observe item, `lines`: the learner's lines of the call
    read_again(held) -> str                         model text for the header of a repeated review
    read_late(held, day) -> str                     the same once the first tries failed: the learner waited (`call_tries.py`)
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, Final, Iterable, Mapping, Optional, Tuple

from ...coaching.api import EvidenceRecord
from .vocabulary import CAN_DO_ATTEMPT, CHECK_TASK, ERROR, NOT_FOLLOWED, SAMPLE, TASK_STEP, VERDICT

RECORDED_FIELD: Final[str] = "recorded"
_ONCE: Final[Dict[str, Tuple[str, ...]]] = {CHECK_TASK: ("task", "skill"), CAN_DO_ATTEMPT: ("can_do", "prompt", "skill"),
                                            TASK_STEP: ("step", "can_do", "skill")}
_BY_WORDS: Final[Dict[str, Tuple[str, ...]]] = {VERDICT: ("item", "skill"), ERROR: ("item", "mistake", "skill"),
                                                SAMPLE: ("skill",)}


BY_CODE: Final[str] = "code"                 # the kernel's actor of what code writes
_SPEAKING: Final[str] = "speaking"


def before_review(e: EvidenceRecord) -> bool:
    return e.evidence_kind == NOT_FOLLOWED or (
        e.evidence_kind == VERDICT and e.fields.get("skill") == _SPEAKING and e.envelope.actor == BY_CODE)


@dataclass(frozen=True)
class HeldPiece:
    kind: str
    fields: Mapping[str, Any]
    words: str = field(default="", repr=False)

    def to_record(self) -> Dict[str, Any]:
        return {"kind": self.kind, "fields": dict(self.fields), "words": self.words}


def held_pieces(value: Any) -> Tuple[HeldPiece, ...]:
    return tuple(HeldPiece(v["kind"], v["fields"], v["words"]) for v in (value if isinstance(value, (list, tuple)) else ())
                 if isinstance(v, Mapping) and isinstance(v.get("kind"), str) and isinstance(v.get("fields"), Mapping)
                 and isinstance(v.get("words"), str))


def _plain(text: Any) -> str:
    return " ".join(re.findall(r"\w+", str(text if text is not None else "").casefold()))


def _place(words: str, lines: str) -> Optional[Tuple[int, int]]:
    start = lines.find(words) if words else -1
    return (start, start + len(words)) if start >= 0 else None


def _overlap(one: str, other: str, lines: str) -> bool:
    a, b = _place(one, lines), _place(other, lines)
    return one == other if a is None or b is None else a[0] < b[1] and b[0] < a[1]


def already_held(item: Any, held: Iterable[HeldPiece], lines: str) -> bool:
    if not isinstance(item, Mapping) or not isinstance(item.get("fields"), Mapping):
        return False
    kind, fields = str(item.get("kind") or ""), item["fields"]
    names = _ONCE.get(kind) or _BY_WORDS.get(kind)
    if names is None:
        return False
    same = [h for h in held if h.kind == kind and all(_plain(h.fields.get(n)) == _plain(fields.get(n)) for n in names)]
    if kind in _ONCE:
        return bool(same)
    words, whole = _plain(item.get("quote")), _plain(lines)
    return any(_overlap(words, _plain(h.words), whole) for h in same)


def read_again(held: Iterable[HeldPiece]) -> str:
    """An earlier reading of this call broke off after it began, so its wishes, words and evidence may be written."""
    return f"The review of this same call was started before and broke off, and the learner got no answer. {_left(held)}"


def read_late(held: Iterable[HeldPiece], day: Optional[date]) -> str:
    """The learner has waited for hours, and lessons may have gone on without the call."""
    of = f" of {day.isoformat()}" if day is not None else ""
    return (f"This review comes late: the call{of} was sent a while ago, no try of its review came through, and the learner got no "
            "answer. So your answer says in a few words that it is late and that this was not their doing, and then answers as "
            "after any call. Do not tell them that the call was read in part before, or that a reading of it broke off. The chat "
            "since then knew of it at most what its text or the learner told, so what stands there against it may be wrong. "
            f"{_left(held, "They")}")


def _left(held: Iterable[HeldPiece], who: str = "It") -> str:
    count = len(tuple(held))
    return (f"{who} left {count or 'no'} piece{'' if count == 1 else 's'} of evidence on record, which stand{'s' if count == 1 else ''} "
            "as judged: code writes no second judgement of the same thing. Words, wishes and requests from the call may be "
            "written too, so look whether they stand before you add one. Review the whole call all the same: what is "
            "missing is written now, and the answer is still owed. ")
