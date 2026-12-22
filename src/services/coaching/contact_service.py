"""Inbound contact (COACHING_PLATFORM_RFC §5.4.5; ruling 8, HR H1): at the start of every run the client's own contact
started (a chat turn in the project, a practice answer, a call review of their call), one `contact_in` record for
that client day and origin, written create-only by its key (`<day>:<origin>`) before the facts are read. A second run
of the same day and origin finds the record there and writes nothing.

A day is **active** when it has any `contact_in`; silence (the ladder) counts the days without one. The record is
code's (actor `code`, step `engine`) and carries the turn it came with, when there is one.

Public interface:
    ContactService(store, clock)
    record(user_id, slug, day, origin, turn_id="") -> bool      whether this call wrote it (False: already there)
"""
from datetime import date, datetime, timezone
from typing import Callable

from ...domain.coaching.envelope import FORM_VERSION, Envelope
from ...domain.coaching.ids import contact_key
from ...domain.coaching.names import ENGINE, Actor, RecordKind
from ...domain.coaching.records import ContactIn
from ...ports.coaching_store_port import CoachingStorePort
from ...utils.logger import logger


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ContactService:
    def __init__(self, store: CoachingStorePort, clock: Callable[[], datetime] = _utc_now) -> None:
        self._store = store
        self._clock = clock

    async def record(self, user_id: str, slug: str, day: date, origin: str, turn_id: str = "") -> bool:
        """The day's inbound contact from `origin`, create-only (module docstring); a store failure raises."""
        key = contact_key(day, origin)
        envelope = Envelope(id=key, kind=RecordKind.CONTACT_IN.value, form_version=FORM_VERSION, on=day,
                            at=self._clock(), by=ENGINE, actor=Actor.CODE.value, why="")
        appended = await self._store.append_code_record(
            user_id, slug, ContactIn(envelope=envelope, day=day, origin=origin, turn_id=turn_id), key=key)
        if appended.created:
            logger.info("[CoachingContact] %s:%s contact_in %s", user_id[:8], slug, key)
        return appended.created
