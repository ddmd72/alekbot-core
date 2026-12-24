"""How fast Lelik spoke in a sent call, against the pace the course asked for (COACHING_PLATFORM_RFC §5.6.2). Pure.

A call of a course begins at the pace its plan line names (`call_talk.py`), since the coach decides it by the learner's
level. In the call it may be changed to what is comfortable, for that call alone. That is worth knowing before the next
pace is chosen, and nobody else would tell, so what the voice side counted travels the way the call does. It is a fact
about the call and never a mark against the learner.

1. `pace_told` puts what was reported into words, once, when the call is sent (`lesson_call.LessonCall.request`), and
   beside them the pace the learner last asked for, by its name (`PaceTold`).
2. `with_pace` keeps them in the call's file, above the call's task; `pace_kept` reads them back when it is reviewed, and
   the review is told what the part is (`PACE_IN_REVIEW`).
3. Once the review came to its end, code writes them as evidence, `learning:call_pace`, whatever else the call brought.
4. The chat's summary tells the coach with the last call reviewed (`call_found.py`), and names the pace asked for as long
   as no other one is (`views.py`). Where the coach names no pace, code goes by it too (`call_course.py`). So a learner who
   is more at ease with another pace says so once and not in every call.

**What the review itself is given** (`CallPaces`) is another thing: the pace the call began at and every pace asked for in it, by
their names, in a part of their own (`with_paces`) above the one of `with_pace`. A learner's "slower" means a pace only
against the one it was said at, and a review that does not know it may write down a pace that is faster. The part stands in every
call of a course, also when there is nothing to tell the coach; where the voice side reported nothing, it has the pace the
call was given (`LessonOpening.pace`). It is text for the review and is never read back.

What the words hold to:
- The pace is measured against the one the call's block named (`LessonOpening.pace`), not against the one the call started
  at: a call dialled again after it was cut off may start at the pace the learner had by then.
- A wish that was not met is told too: it is as much news for the next pace.
- Who wished it is said only where the voice side knows that it was the caller; only then is a pace theirs.
- Nothing reported is nothing told, and never that the pace was kept: an older relay reports nothing.

Public interface:
    ReportedChange, ReportedPace            what is read of the voice side's report, by shape
    PACE_HEADING, PACE_IN_REVIEW, PACES_HEADING, PACES_IN_REVIEW
    CallPaces(began, asked_for)             `asked_for`: a line for each pace asked for, in order
    paces_of(reported, started) -> Optional[CallPaces]      None: the voice side reported none
    with_paces(text, paces) -> str          the file with them, before `with_pace`
    paces_in(text) -> bool
    PaceTold(words, asked_for)              `asked_for`: None when no wish of the learner's own is known
    pace_told(asked, reported, started) -> Optional[PaceTold]   None: nothing to tell; `started`: when the call began
    with_pace(text, told) -> str
    pace_kept(text) -> Optional[PaceTold]   as the kept file `text` has it
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Final, List, Optional, Protocol, Sequence, Tuple

from ...voice_pace import VoicePace
from .call_talk import PACES, pace_of
from .tutor_call_review_texts import MUST_SAY_HEADING, TASK_HEADING


class ReportedChange(Protocol):
    @property
    def at(self) -> datetime: ...
    @property
    def wish(self) -> Enum: ...             # slower, much_slower, faster, full_speed, usual
    @property
    def after(self) -> VoicePace: ...
    @property
    def outcome(self) -> Enum: ...          # now, next_call, not_possible, at_limit
    @property
    def by_caller(self) -> bool: ...        # False: not known whose wish it was


class ReportedPace(Protocol):
    @property
    def started(self) -> VoicePace: ...
    @property
    def changes(self) -> Sequence[ReportedChange]: ...


@dataclass(frozen=True)
class PaceTold:
    words: str
    asked_for: Optional[VoicePace] = None


@dataclass(frozen=True)
class CallPaces:
    began: VoicePace
    asked_for: Tuple[str, ...] = ()


PACES_HEADING: Final[str] = "**The pace the call began at, and those asked for in it**"
PACES_IN_REVIEW: Final[str] = (
    f"The part under {PACES_HEADING} is code's too, and names the paces from the slowest up: "
    f"{', '.join(pace.value for pace in VoicePace)}. What the learner said of the pace is said of the one Lelik spoke at then, "
    "so a wish you record names the pace it means by that name, and is never for a faster one when they asked for slower: below "
    f"{VoicePace.VERY_SLOW.value} there is none, and such a wish asks for more pauses or shorter lines. ")
PACE_HEADING: Final[str] = "**How fast Lelik spoke**"
PACE_IN_REVIEW: Final[str] = (
    f"The part under {PACE_HEADING} is code's own count, of the pace the course asked for and what became of it in the call. "
    "Code keeps it for the coach, so nothing of it is yours to record, and it says nothing of how well the learner did: an "
    "easier pace is no mistake and no help. ")
_RULE = "\n---\n"
_NOW = "now"
_WISHED = {"slower": "a slower pace", "much_slower": "a much slower pace", "faster": "a faster pace",
           "full_speed": "full speed", "usual": "the usual pace"}
_NOT_MET = {"at_limit": "could not be met: he was at the end of his range", "not_possible": "could not be met in the call",
            "next_call": "could not be met in this call, only in a new one"}
_FROM_SLOWEST = tuple(VoicePace)
_ASKED_FOR = "- the learner asked for: "


def _minute(change: ReportedChange, started: datetime) -> int:
    return max(0, int((change.at - started).total_seconds())) // 60 + 1


def _asked_for(reported: ReportedPace) -> Optional[VoicePace]:
    """The pace the learner last asked for, met or not; the fastest a plan may name for one above it. None when the last
    wish is not known to be theirs."""
    last = reported.changes[-1] if reported.changes else None
    if last is None or not last.by_caller:
        return None
    return last.after if last.after in PACES else PACES[-1]


def pace_told(asked: Optional[VoicePace], reported: Optional[ReportedPace], started: datetime) -> Optional[PaceTold]:
    if asked is None or reported is None:
        return None
    made = [c for c in reported.changes if c.outcome.value == _NOW]
    ended = made[-1].after if made else reported.started
    told: List[str] = []
    if ended is not asked:
        way = "slower" if _FROM_SLOWEST.index(ended) < _FROM_SLOWEST.index(asked) else "faster"
        since = f"from minute {_minute(made[-1], started)} on" if made else "from the start"
        whose = "by the learner's wish " if made and made[-1].by_caller else ""
        told.append(f"{whose}Lelik spoke {way} than asked: {ended.value}, not {asked.value}, {since}")
    elif made:
        told.append(f"Lelik's pace was changed on the way and came back to {asked.value}, as asked, in minute "
                    f"{_minute(made[-1], started)}")
    last = reported.changes[-1] if reported.changes else None
    if last is not None and last.outcome.value in _NOT_MET:
        whose = "the learner's wish" if last.by_caller else "a wish"
        told.append(f"{whose} for {_WISHED.get(last.wish.value, 'another pace')} in minute {_minute(last, started)} "
                    f"{_NOT_MET[last.outcome.value]}")
    return PaceTold("; ".join(told), _asked_for(reported)) if told else None


def paces_of(reported: Optional[ReportedPace], started: datetime) -> Optional[CallPaces]:
    if reported is None:
        return None
    return CallPaces(reported.started, tuple(
        f"{c.after.value}, as {_WISHED.get(c.wish.value, 'another pace')}, in minute {_minute(c, started)}"
        f"{', by the learner' if c.by_caller else ''}{'; it ' + _NOT_MET[c.outcome.value] if c.outcome.value in _NOT_MET else ''}"
        for c in reported.changes))


def with_paces(text: str, paces: Optional[CallPaces]) -> str:
    if paces is None:
        return text
    return "\n".join([text.rstrip("\n"), "", "---", "", PACES_HEADING, "", f"- began at: {paces.began.value}",
                      *(f"- asked for: {line}" for line in paces.asked_for)]) + "\n"


def paces_in(text: str) -> bool:
    return f"{_RULE}\n{PACES_HEADING}\n" in text


def with_pace(text: str, told: Optional[PaceTold]) -> str:
    """The call file with the pace's part under it; the file as it is when there is nothing to tell."""
    if told is None:
        return text
    asked_for = [f"{_ASKED_FOR}{told.asked_for.value}"] if told.asked_for is not None else []
    return "\n".join([text.rstrip("\n"), "", "---", "", PACE_HEADING, "", f"- {json.dumps(told.words, ensure_ascii=False)}",
                      *asked_for]) + "\n"


def pace_kept(text: str) -> Optional[PaceTold]:
    """Read only where code writes it: right above the task's part, if there is one, and the last part."""
    before, last, _ = text.rpartition(f"{_RULE}\n{MUST_SAY_HEADING}\n")
    above, task, _ = before.rpartition(f"{_RULE}\n{TASK_HEADING}\n")
    _, heading, part = (above if task else before).rpartition(f"{_RULE}\n{PACE_HEADING}\n")
    lines = part.strip("\n").split("\n")
    asked_for = pace_of(lines[-1].removeprefix(_ASKED_FOR)) if len(lines) == 2 else None
    if not last or not heading or not lines[0].startswith("- ") or len(lines) != (1 if asked_for is None else 2):
        return None
    try:
        words = json.loads(lines[0][2:])
    except ValueError:
        return None
    return PaceTold(words, asked_for) if isinstance(words, str) and words else None
