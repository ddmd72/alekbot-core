"""KeptCalls: how the calls of a course's lessons stand while they are not in yet (COACHING_PLATFORM_RFC §5.6.2;
`lesson_sheet.HeldCall`). A lesson goes on owing its call until that call was read, and what became of it meanwhile is in two
places that know nothing of each other: the learner's inbox, which keeps a call for a week and one that was sent for a day
more (`domain/coaching_types/learning/lesson_call.py`), and the course's evidence, where code marks a call nobody could read
(`call_unread.py`).

| The call | Read from | It stands |
|---|---|---|
| lies in the inbox, not sent | the inbox | `unsent`, `until` the day it is dropped |
| was sent, and its file has neither a word of its review nor a mark | the inbox | `sent` |
| was not read, and is tried again by itself | the newest mark of its file | `unread`, `until` the day of the last try |
| was not read, and no try is left | the same | `given_up` |
| was read: its review said how it went, or a mark says that it was read | the evidence | nothing: its lesson's record says the rest |

A mark outweighs the inbox. Only a call that opened with a lesson's sheet is told of, and in the inbox only one in which the
learner said something. A sent call is known to the evidence by its file, whose name is worked out here as it was when the file
was kept: from the call's start in the learner's zone and from its words.

A failed read of one of the two is logged, and what the other gave is the answer.

Public interface:
    KeptCalls(items, marks, *, zone_of=None, clock=...)
        items: None where there is no inbox; marks: the course's evidence from a day on; zone_of(user_id): the learner's zone
        .of(user_id, slug) -> Tuple[HeldCall, ...]        a `CallsOf`: the oldest first; never raises
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Awaitable, Callable, Dict, List, Optional, Set, Tuple

from ....domain.call_text_markdown import call_project_filename
from ....domain.coaching.api import RECENT_DAYS, EvidenceRecord
from ....domain.coaching_types.learning.call_unread import CallMark, mark_of
from ....domain.coaching_types.learning.lesson_call import LESSON_CALL_KEEP, LESSON_CALL_TYPE_ID, LessonCall
from ....domain.coaching_types.learning.lesson_sheet import CallStands, HeldCall
from ....domain.coaching_types.learning.tutor_call_review_texts import call_file_path
from ....domain.coaching_types.learning.vocabulary import CALL_TASK, CALL_UNREAD
from ....domain.local_time import local_date, local_moment
from ....domain.owner_inbox import OPEN_STATES, OwnerInboxItem, OwnerInboxState
from ....ports.owner_inbox_repository import OwnerInboxRepository
from ....utils.logger import logger
from .tutor_call_record import EvidenceSince

ZoneOf = Callable[[str], Awaitable[Optional[str]]]
_UTC = "UTC"
_Placed = Tuple[datetime, HeldCall]             # with the instant that orders it


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _marked(mark: CallMark, today: date) -> Optional[HeldCall]:
    if mark.is_read or not mark.lesson:
        return None
    if mark.tried_on(today):
        return HeldCall(mark.lesson, CallStands.UNREAD, mark.on, mark.until)
    return HeldCall(mark.lesson, CallStands.GIVEN_UP, mark.on)


class KeptCalls:
    """See the module docstring."""

    def __init__(self, items: Optional[OwnerInboxRepository], marks: EvidenceSince, *, zone_of: Optional[ZoneOf] = None,
                 clock: Callable[[], datetime] = _utc_now) -> None:
        self._items = items
        self._marks = marks
        self._zone_of = zone_of
        self._clock = clock

    async def of(self, user_id: str, slug: str) -> Tuple[HeldCall, ...]:
        zone = await self._zone(user_id)
        today = local_date(self._clock(), zone)
        evidence = await self._evidence(user_id, slug, today)
        newest: Dict[str, CallMark] = {}
        for mark in sorted((mark_of(e) for e in evidence if e.evidence_kind == CALL_UNREAD), key=lambda m: m.at):
            newest[mark.file] = mark
        found: List[_Placed] = [(mark.at, held) for mark in newest.values() if (held := _marked(mark, today)) is not None]
        known = {*newest, *(e.source.file or "" for e in evidence if e.evidence_kind == CALL_TASK)}
        for item in await self._kept(user_id):
            placed = self._in_inbox(item, slug, zone, known)
            if placed is not None:
                found.append(placed)
        return tuple(held for _, held in sorted(found, key=lambda placed: (placed[1].on, placed[0])))

    @staticmethod
    def _in_inbox(item: OwnerInboxItem, slug: str, zone: str, known: Set[str]) -> Optional[_Placed]:
        """`known`: the files of the calls the evidence speaks of."""
        try:
            call = LessonCall.from_payload(item.payload)
        except ValueError:
            logger.warning("[KeptCalls] a kept call %s does not read; how it stands is not known", item.label)
            return None
        sheet, entries = call.opening.sheet, call.request().entries
        if call.opening.slug != slug or sheet is None or not any(entry.source.strip() for entry in entries):
            return None
        started = local_moment(call.started, zone)
        if call_file_path(slug, call_project_filename(started, entries)) in known:
            return None
        if item.state is OwnerInboxState.DONE:
            return call.started, HeldCall(sheet.lesson, CallStands.SENT, started.date())
        return call.started, HeldCall(sheet.lesson, CallStands.UNSENT, started.date(),
                                      local_date(item.occurred_at + LESSON_CALL_KEEP, zone))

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
