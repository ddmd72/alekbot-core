"""What the review task keeps and asks of a sent call in the course's record (COACHING_PLATFORM_RFC §5.6.2): the evidence an
earlier, failed review of the call left, code's marks of how a call stands that was not read, and what code counted of its pace.

A mark is evidence of the kind `learning:call_unread` (what its fields say, and that the newest one counts: `call_unread.py`),
the pace of the kind `learning:call_pace`, each written by code through
the kernel's own write, dated by the call's day and quoting the line that stands for the call (`kept_call.longest_line`).
A place the learner did not follow is evidence of the kind `learning:not_followed` and quotes their line there, named by its
place in the file: the same few words may stand in several. A place of the call that is on record is not written again,
whatever a later reading says of it. These records come before the review of the call, so they are never among what a review
left (`held`, `on_record`).
The kernel knows a quote of a file it holds, so the same mark sent again writes nothing. A call in which the learner said
nothing has no line to quote and nothing that could be lost: it is not marked, and its pace is not kept.

Public interface:
    call_mark(evidence_since, user_id, slug, path) -> Optional[CallMark]  how the call stands; None: it never failed
    course_day(path, cutoff) -> Optional[date]        the course's day of the call's start; None for a file whose name holds none
    TutorCallRecord(evidence_since, write, clock)
        .held(user_id, slug, path, day) -> Tuple[HeldPiece, ...]          the evidence quoted from the call's file
        .on_record(user_id, slug, path, day) -> (the same, the call's newest mark or None), over one read
        .mark(user_id, slug, zone, path, lines, day, line=None, until=None, outcome="", lesson="") -> bool
                                                                          `lesson`: the key of the lesson the call is of.
                                                                          False: nothing to mark. Raises when not written
        .unread(user_id, slug, zone, path, text, day, until, given_up) -> bool     the mark of a call whose file is `text` and
                                                                          that was not read: tried until then, or given up
        .keep_pace(user_id, slug, zone, path, lines, day, told) -> bool   the same, of the pace (`call_pace.py`)
        .not_followed(user_id, slug, zone, path, text, day, marks) -> int     evidence of each answer the marks say was not
                                                                          followed (`call_marks.py`); how many were written
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, Mapping, Optional, Protocol, Sequence, Tuple

from ....domain.call_text_markdown import call_project_file_day, call_project_file_start
from ....domain.code_signal import cut_at_word
from ....domain.coaching.api import CoachingRun, EvidenceRecord, SittingLine, WriteAnswer
from ....domain.coaching_types.learning.call_evidence import HeldPiece
from ....domain.coaching_types.learning.call_marks import ASKED_MAX, Mark, answers_of
from ....domain.coaching_types.learning.call_pace import PaceTold
from ....domain.coaching_types.learning.call_unread import GIVEN_UP, READ, CallMark, newest_mark
from ....domain.coaching_types.learning.kept_call import learner_lines, line_words, longest_line, opened_of, task_of
from ....domain.coaching_types.learning.tutor_call_review_texts import TUTOR_CALL_RUN_ORIGIN
from ....domain.coaching_types.learning.vocabulary import CALL_PACE, CALL_UNREAD, NOT_FOLLOWED, PACKAGE

_BY_CODE, _STEP = "code", "sitting"                # the kernel's actor of what code writes; the step a call's evidence is of
_WHY = "the review of this call failed, so what was said in it may not be on record"
_WHY_READ = "the call was read after all, by a later try of its review"
_NOT_BY_A_REVIEW = (CALL_UNREAD, NOT_FOLLOWED)
_NOT_FOLLOWED_WHY = "a reading of the whole call marked that the learner did not follow here"
_PACE_WHY = "how fast Lelik spoke, as the voice side counted it"


class _Records(Protocol):
    @property
    def records(self) -> Tuple[EvidenceRecord, ...]: ...


EvidenceSince = Callable[[str, str, date], Awaitable[_Records]]


async def call_mark(evidence_since: EvidenceSince, user_id: str, slug: str, path: str) -> Optional[CallMark]:
    """The course's day of a call is the calendar day of its start or the one before, so the log is read from that day on."""
    day = call_project_file_day(path.rsplit("/", 1)[-1])
    since = day - timedelta(days=1) if day is not None else date.min
    return newest_mark((await evidence_since(user_id, slug, since)).records, path)


def course_day(path: str, cutoff: int) -> Optional[date]:
    started = call_project_file_start(path.rsplit("/", 1)[-1])
    return (started - timedelta(hours=cutoff)).date() if started is not None else None


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class TutorCallRecord:
    """See the module docstring."""

    def __init__(self, evidence_since: EvidenceSince,
                 write: Callable[[CoachingRun, Mapping[str, Any]], Awaitable[WriteAnswer]],
                 clock: Callable[[], datetime] = _utc_now) -> None:
        self._evidence_since = evidence_since
        self._write = write
        self._clock = clock

    async def held(self, user_id: str, slug: str, path: str, day: Optional[date]) -> Tuple[HeldPiece, ...]:
        return (await self.on_record(user_id, slug, path, day))[0]

    async def on_record(self, user_id: str, slug: str, path: str,
                        day: Optional[date]) -> Tuple[Tuple[HeldPiece, ...], Optional[CallMark]]:
        found = (await self._evidence_since(user_id, slug, day or date.min)).records
        return (tuple(HeldPiece(e.evidence_kind, e.fields, e.answer_text) for e in found
                      if e.source.file == path and e.evidence_kind not in _NOT_BY_A_REVIEW), newest_mark(found, path))

    async def mark(self, user_id: str, slug: str, zone: str, path: str, lines: str, day: Optional[date],
                   line: Optional[SittingLine] = None, until: Optional[date] = None, outcome: str = "",
                   lesson: str = "") -> bool:
        fields = {**({"line": line_words(line)} if line is not None else {}),
                  **({"until": until.isoformat()} if until is not None else {}), **({"outcome": outcome} if outcome else {})}
        return await self._written(user_id, slug, zone, path, lines, day, {
            "kind": CALL_UNREAD, "fields": fields, **({"about": [lesson]} if lesson else {}), "why": _WHY_READ if outcome == READ else _WHY})

    async def unread(self, user_id: str, slug: str, zone: str, path: str, text: str, day: Optional[date], until: date,
                     given_up: bool) -> bool:
        task, opened = task_of(text), opened_of(text)
        line = opened.line if opened is not None else task.line if task is not None else None
        return await self.mark(user_id, slug, zone, path, learner_lines(text), day, line, until, GIVEN_UP if given_up else "",
                               opened.lesson if opened is not None else "")

    async def keep_pace(self, user_id: str, slug: str, zone: str, path: str, lines: str, day: Optional[date],
                        told: PaceTold) -> bool:
        asked_for = {"value": told.asked_for.value} if told.asked_for is not None else {}
        return await self._written(user_id, slug, zone, path, lines, day,
                                   {"kind": CALL_PACE, "fields": {"text": told.words, **asked_for}, "why": _PACE_WHY})

    async def not_followed(self, user_id: str, slug: str, zone: str, path: str, text: str, day: Optional[date],
                           marks: Sequence[Mark]) -> int:
        missed = {m.number: m for m in marks if m.not_followed}
        if not missed:
            return 0
        found = (await self._evidence_since(user_id, slug, day or date.min)).records
        there = {e.fields.get("answer") for e in found if e.source.file == path and e.evidence_kind == NOT_FOLLOWED}
        places = [a for a in answers_of(text) if a.number in missed and a.number not in there]
        lines = learner_lines(text)
        for place in places:
            fields: Dict[str, Any] = {"answer": place.number, "helped": missed[place.number].helped}
            if asked := cut_at_word(place.asked, ASKED_MAX):
                fields["asked"] = asked
            await self._observed(user_id, slug, zone, path, lines, day, {
                "kind": NOT_FOLLOWED, "span": [place.start, place.end], "fields": fields, "why": _NOT_FOLLOWED_WHY})
        return len(places)

    async def _written(self, user_id: str, slug: str, zone: str, path: str, lines: str, day: Optional[date],
                       said: Mapping[str, Any]) -> bool:
        line = longest_line(lines).strip()
        if not line:
            return False
        await self._observed(user_id, slug, zone, path, lines, day, {"quote": line, **said})
        return True

    async def _observed(self, user_id: str, slug: str, zone: str, path: str, lines: str, day: Optional[date],
                        said: Mapping[str, Any]) -> None:
        run = CoachingRun(user_id=user_id, slug=slug, package=PACKAGE, zone=zone, now=self._clock(),
                          origin=TUTOR_CALL_RUN_ORIGIN, file_id=path, file_text=lines, actor=_BY_CODE, record_day=day)
        answer = await self._write(run, {"step": _STEP, "records": [{"op": "observe", **said}]})
        if answer.failed:
            raise RuntimeError(f"{said['kind']} was not written: {answer.text}")
