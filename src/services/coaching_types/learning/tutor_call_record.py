"""What the review task keeps and asks of a sent call in the course's record (COACHING_PLATFORM_RFC §5.6.2): the evidence an
earlier, failed review of the call left, code's mark that the call was not read, and what code counted of its pace.

The mark is evidence of the kind `learning:call_unread`, the pace of the kind `learning:call_pace`, each written by code through
the kernel's own write, dated by the call's day and quoting the line that stands for the call (`kept_call.longest_line`).
The kernel knows a quote of a file it holds, so the same mark sent again writes nothing. A call in which the learner said
nothing has no line to quote and nothing that could be lost: it is not marked, and its pace is not kept.

Public interface:
    TutorCallRecord(evidence_since, write, clock)
        .held(user_id, slug, path, day) -> Tuple[HeldPiece, ...]          the evidence quoted from the call's file
        .mark_unread(user_id, slug, zone, path, lines, day) -> bool       False: nothing to mark. Raises when not written
        .keep_pace(user_id, slug, zone, path, lines, day, told) -> bool   the same, of the pace (`call_pace.py`)
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Awaitable, Callable, Mapping, Optional, Protocol, Tuple

from ....domain.coaching.api import CoachingRun, EvidenceRecord, WriteAnswer
from ....domain.coaching_types.learning.call_evidence import HeldPiece
from ....domain.coaching_types.learning.call_pace import PaceTold
from ....domain.coaching_types.learning.kept_call import longest_line
from ....domain.coaching_types.learning.tutor_call_review_texts import TUTOR_CALL_RUN_ORIGIN
from ....domain.coaching_types.learning.vocabulary import CALL_PACE, CALL_UNREAD, PACKAGE

_BY_CODE, _STEP = "code", "sitting"                # the kernel's actor of what code writes; the step a call's evidence is of
_WHY = "the review of this call failed for good, so what was said in it may not be on record"
_PACE_WHY = "how fast Lelik spoke, as the voice side counted it"


class _Records(Protocol):
    @property
    def records(self) -> Tuple[EvidenceRecord, ...]: ...


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class TutorCallRecord:
    """See the module docstring."""

    def __init__(self, evidence_since: Callable[[str, str, date], Awaitable[_Records]],
                 write: Callable[[CoachingRun, Mapping[str, Any]], Awaitable[WriteAnswer]],
                 clock: Callable[[], datetime] = _utc_now) -> None:
        self._evidence_since = evidence_since
        self._write = write
        self._clock = clock

    async def held(self, user_id: str, slug: str, path: str, day: Optional[date]) -> Tuple[HeldPiece, ...]:
        found = (await self._evidence_since(user_id, slug, day or date.min)).records
        return tuple(HeldPiece(e.evidence_kind, e.fields, e.answer_text) for e in found if e.source.file == path)

    async def mark_unread(self, user_id: str, slug: str, zone: str, path: str, lines: str, day: Optional[date]) -> bool:
        return await self._written(user_id, slug, zone, path, lines, day, {"kind": CALL_UNREAD, "why": _WHY})

    async def keep_pace(self, user_id: str, slug: str, zone: str, path: str, lines: str, day: Optional[date],
                        told: PaceTold) -> bool:
        asked_for = {"value": told.asked_for.value} if told.asked_for is not None else {}
        return await self._written(user_id, slug, zone, path, lines, day,
                                   {"kind": CALL_PACE, "fields": {"text": told.words, **asked_for}, "why": _PACE_WHY})

    async def _written(self, user_id: str, slug: str, zone: str, path: str, lines: str, day: Optional[date],
                       said: Mapping[str, Any]) -> bool:
        line = longest_line(lines).strip()
        if not line:
            return False
        run = CoachingRun(user_id=user_id, slug=slug, package=PACKAGE, zone=zone, now=self._clock(),
                          origin=TUTOR_CALL_RUN_ORIGIN, file_id=path, file_text=lines, actor=_BY_CODE, record_day=day)
        answer = await self._write(run, {"step": _STEP, "records": [
            {"op": "observe", "quote": line, **said}]})
        if answer.failed:
            raise RuntimeError(f"{said['kind']} was not written: {answer.text}")
        return True
