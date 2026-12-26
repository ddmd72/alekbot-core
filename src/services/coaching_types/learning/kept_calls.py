"""KeptCalls: how the calls of a course's lessons stand, the one place that decides it (COACHING_PLATFORM_RFC §5.6.2;
`lesson_sheet.HeldCall`). A lesson goes on owing its call until that call was read, and what became of it meanwhile is in two
places that know nothing of each other: the learner's inbox, which keeps a call for a week and one that was sent for a day
more (`domain/coaching_types/learning/lesson_call.py`), and the course's evidence, where code marks a call nobody could read
(`call_unread.py`) and a review says how one went.

| The call | Read from | It stands |
|---|---|---|
| lies in the inbox, not sent | the inbox | `unsent`, `until` the day it is dropped |
| was sent, and its file has neither a word of its review nor a mark | the inbox | `sent` |
| was not read, and is tried again by itself | the newest mark of its file | `unread`, `until` the day of the last try |
| was not read, and no try is left | the same | `given_up` |
| was sent, and its review could not even be queued (`TutorCallService`) | the same | `given_up` |
| was read, and what it was for did not come up | `learning:call_task` of its file | `not_up` |
| was read, and it came up, or its review never said | the same, or the mark that it was read | `read`: its lesson has it, or was not judged by it |

A mark that a call was not read outweighs what a review left of it before it failed, and the evidence outweighs the inbox. A call
that a redial would still go on with (`lesson_call.resumes`) says so (`HeldCall.again`), unless it was read: then nothing of it is to come. Only a call that opened with a lesson's sheet is told of, and in the inbox only one in which the
learner said something. A sent call is known to the evidence by its file, whose name is worked out here as it was when the file
was kept: from the call's start in the learner's zone and from its words.

A failed read of one of the two is logged, and what the other gave is the answer.

Public interface:
    KeptCalls(items, marks, *, zone_of=None, clock=...)
        items: None where there is no inbox; marks: the course's evidence from a day on; zone_of(user_id): the learner's zone
        .of(user_id, slug) -> Tuple[HeldCall, ...]        a `CallsOf`: the oldest first; never raises
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone
from typing import Awaitable, Callable, Dict, Iterable, List, Optional, Tuple

from ....domain.call_text_markdown import call_project_file_start, call_project_filename
from ....domain.coaching.api import RECENT_DAYS, EvidenceRecord
from ....domain.coaching_types.learning.call_unread import CallMark, lesson_in, mark_of
from ....domain.coaching_types.learning.lesson_call import LESSON_CALL_KEEP, LESSON_CALL_TYPE_ID, LessonCall, resumes
from ....domain.coaching_types.learning.lesson_sheet import CallStands, HeldCall
from ....domain.coaching_types.learning.tutor_call_review_texts import call_file_path
from ....domain.coaching_types.learning.vocabulary import CALL_TASK, CALL_UNREAD, TASK_DONE
from ....domain.local_time import local_date, local_moment
from ....domain.owner_inbox import OPEN_STATES, OwnerInboxItem, OwnerInboxState
from ....ports.owner_inbox_repository import OwnerInboxRepository
from ....utils.logger import logger
from .tutor_call_record import EvidenceSince

ZoneOf = Callable[[str], Awaitable[Optional[str]]]
_UTC = "UTC"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


_READ = (CallStands.NOT_UP, CallStands.READ)


def _marked(mark: CallMark, today: date) -> HeldCall:
    if mark.is_read:
        return HeldCall(mark.lesson, CallStands.READ, mark.on)
    if mark.tried_on(today):
        return HeldCall(mark.lesson, CallStands.UNREAD, mark.on, mark.until)
    return HeldCall(mark.lesson, CallStands.GIVEN_UP, mark.on)


def _in_evidence(evidence: Iterable[EvidenceRecord], today: date) -> Dict[str, HeldCall]:
    """The calls the evidence speaks of, by their files; one that names no lesson among them."""
    found: Dict[str, HeldCall] = {}
    said: Dict[str, HeldCall] = {}
    for e in sorted(evidence, key=lambda e: e.envelope.at):
        if e.evidence_kind == CALL_UNREAD:
            found[e.source.file or ""] = _marked(mark_of(e), today)
        elif e.evidence_kind == CALL_TASK:
            stands = CallStands.READ if e.fields.get("outcome") == TASK_DONE else CallStands.NOT_UP
            said[e.source.file or ""] = HeldCall(lesson_in(e.about), stands, e.envelope.on)
    return {**found, **{file: call for file, call in said.items() if file not in found or found[file].stands is CallStands.READ}}


def _began(file: str, on: date) -> datetime:
    """When the call of `file` began, on the learner's clock: by it the calls are in order."""
    return call_project_file_start(file.rsplit("/", 1)[-1]) or datetime.combine(on, time.min)


class KeptCalls:
    """See the module docstring."""

    def __init__(self, items: Optional[OwnerInboxRepository], marks: EvidenceSince, *, zone_of: Optional[ZoneOf] = None,
                 clock: Callable[[], datetime] = _utc_now) -> None:
        self._items = items
        self._marks = marks
        self._zone_of = zone_of
        self._clock = clock

    async def of(self, user_id: str, slug: str) -> Tuple[HeldCall, ...]:
        zone, now = await self._zone(user_id), self._clock()
        today = local_date(now, zone)
        found = _in_evidence(await self._evidence(user_id, slug, today), today)
        for item in await self._kept(user_id):
            kept = self._in_inbox(item, slug, zone, now)
            if kept is not None:
                file, held = kept
                found[file] = held if file not in found else found[file] if found[file].stands in _READ else (
                    replace(found[file], again=held.again, played=held.played))
        return tuple(call for file, call in sorted(found.items(), key=lambda f: _began(f[0], f[1].on)) if call.lesson)

    @staticmethod
    def _in_inbox(item: OwnerInboxItem, slug: str, zone: str, now: datetime) -> Optional[Tuple[str, HeldCall]]:
        """The call of `item` as the inbox alone tells of it, with its file."""
        try:
            call = LessonCall.from_payload(item.payload)
        except ValueError:
            logger.warning("[KeptCalls] a kept call %s does not read; how it stands is not known", item.label)
            return None
        sheet, entries = call.opening.sheet, call.request().entries
        if call.opening.slug != slug or sheet is None or not any(entry.source.strip() for entry in entries):
            return None
        started = local_moment(call.started, zone)
        file, again = call_file_path(slug, call_project_filename(started, entries)), sheet if resumes(call, now) else None
        if item.state is OwnerInboxState.DONE:
            return file, HeldCall(sheet.lesson, CallStands.SENT, started.date(), None, again, sheet.sheet)
        return file, HeldCall(sheet.lesson, CallStands.UNSENT, started.date(),
                              local_date(item.occurred_at + LESSON_CALL_KEEP, zone), again, sheet.sheet)

    async def _evidence(self, user_id: str, slug: str, today: date) -> Tuple[EvidenceRecord, ...]:
        try:
            return (await self._marks(user_id, slug, today - timedelta(days=RECENT_DAYS))).records
        except Exception:
            logger.error("[KeptCalls] %s/%s: the marks of the sent calls could not be read", user_id[:8], slug, exc_info=True)
            return ()

    async def _kept(self, user_id: str) -> List[OwnerInboxItem]:
        if self._items is None:
            return []
        try:
            return await self._items.list_items(user_id, {*OPEN_STATES, OwnerInboxState.DONE}, LESSON_CALL_TYPE_ID)
        except Exception:
            logger.error("[KeptCalls] %s: the calls in the inbox could not be read", user_id[:8], exc_info=True)
            return []

    async def _zone(self, user_id: str) -> str:
        try:
            return (await self._zone_of(user_id) if self._zone_of is not None else None) or _UTC
        except Exception:
            logger.error("[KeptCalls] %s: the learner's zone could not be read; UTC is taken", user_id[:8], exc_info=True)
            return _UTC
