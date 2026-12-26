"""The texts closed sittings keep until code gives them to the client (COACHING_PLATFORM_RFC §5.4.9).

The text, its states and what may follow what: `domain/coaching/kept_text.py`. Whoever writes such a text calls `keep`; the
task that gives it (`KeptTextTask`) moves it on with the other calls. The kernel knows the text and the record field it
fills, never what it is about.

`keep` queues the look first and writes the text after it, so a text never waits for a look nobody will make: when the queue
refuses, nothing is kept and the caller hears it, and when the store fails, the look finds nothing and ends. A look is named
by the sitting and the instant it is due at, so two that come to the same instant are one task. A look that comes a moment early
would queue the next one under its own name, which the queue refuses while it runs, so one due at once is put off by `AGAIN`.

A look may still be lost: a revision that does not know the task answers it for good. So the hourly day tick asks for another
(`look_again`) for a text whose time is past and which code still sees to.

Every move is one transaction on the sitting's key that reads the text as it stands, so of two tasks one takes it, and a
coach who gives it himself stops both.

Public interface:
    KEPT_TEXT_TASK, KEPT_TEXT_DEADLINE_S
    KeptTexts(dispatch, store, clock)
        .keep(user_id, slug, key, field, text, by_day=False) -> bool     False: the sitting takes none now
        .look_at(user_id, slug, key, due)                                raises when the queue refuses
        .look_again(user_id, slug, day)                                  a look for each text of the last days that is overdue
        .move(user_id, slug, key, seen, new) -> bool                     False: it is no longer as it was `seen`
        .given(user_id, slug, key, box, on) -> bool                      it was posted: its field holds it now
"""
import math
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Optional

from ...domain.coaching.extension.boxes import Box
from ...domain.coaching.kept_text import QUIET, KeptState, KeptText
from ...domain.coaching.names import Actor, SittingStatus
from ...domain.coaching.records import Amendment, SittingRecord
from ...domain.coaching.sittings import Act, amended
from ...domain.coaching.store_calls import PointerMark, SittingChange
from ...ports.coaching_store_port import CoachingStorePort
from ...utils.logger import logger
from .day_tick_task import Dispatch

KEPT_TEXT_TASK = "coaching_kept_text"
AGAIN = timedelta(seconds=5)        # longer than a delivery comes early, shorter than any wait
KEPT_TEXT_DEADLINE_S = 120          # a few reads, one post, two writes
LOOK_BACK_DAYS = 7                  # a text is written on the day of its sitting or in the days after it
GIVEN_WHY = "posted by code as it was written"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def look_dedup_key(user_id: str, slug: str, key: str, due: datetime) -> str:
    return f"{KEPT_TEXT_TASK}:{user_id}:{slug}:{key}:{math.ceil(due.timestamp())}"


class KeptTexts:
    def __init__(self, dispatch: Dispatch, store: CoachingStorePort, clock: Callable[[], datetime] = _utc_now) -> None:
        self._dispatch = dispatch
        self._store = store
        self._clock = clock

    async def keep(self, user_id: str, slug: str, key: str, field: str, text: str, by_day: bool = False) -> bool:
        """The closed sitting `key` keeps `text` and a look is queued. `by_day`: it goes out in the programme's hours
        alone, for a text written while the client is away. A text that waits is replaced; none is taken by a sitting that is open,
        whose `field` is filled, or whose text is being posted. A failed queue or store raises, and nothing is kept."""
        at = self._clock()
        await self.look_at(user_id, slug, key, at + QUIET)
        new = KeptText(field, text.strip(), KeptState.WAITING, at, by_day)

        def change(stored: Optional[SittingRecord], pointer: Optional[PointerMark]) -> Optional[SittingChange]:
            if stored is None or stored.record.get(field) or (
                    stored.kept_text is not None and stored.kept_text.state is KeptState.POSTING):
                return None
            return SittingChange(replace(stored, kept_text=new))

        kept = await self._store.sitting_conditional(user_id, slug, key, SittingStatus.CLOSED, change)
        logger.info("[KeptText] %s:%s %s of %s: %s", user_id[:8], slug, field, key,
                    "kept, to be given" if kept is not None else "not kept")
        return kept is not None

    async def look_again(self, user_id: str, slug: str, day: date) -> None:
        now = self._clock()
        for sitting in (await self._store.sittings_since(user_id, slug, day - timedelta(days=LOOK_BACK_DAYS))).records:
            kept = sitting.to_be_given
            if kept is not None and kept.looked_after(day) and now > kept.at + 2 * QUIET:       # the first look has had its time
                await self.look_at(user_id, slug, sitting.envelope.id, now)

    async def look_at(self, user_id: str, slug: str, key: str, due: datetime) -> None:
        due = due if due - self._clock() > AGAIN else due + AGAIN
        delay = max(0, math.ceil((due - self._clock()).total_seconds()))
        name = await self._dispatch.enqueue_worker_task(
            "coaching_kept_text", {"user_id": user_id, "slug": slug, "sitting": key}, delay_seconds=delay,
            deadline_seconds=KEPT_TEXT_DEADLINE_S, dedup_key=look_dedup_key(user_id, slug, key, due))
        logger.info("[KeptText] %s:%s a look at %s in %ds %s", user_id[:8], slug, key, delay,
                    "queued" if name else "is queued already")

    async def move(self, user_id: str, slug: str, key: str, seen: KeptText, new: KeptText) -> bool:
        def change(stored: Optional[SittingRecord], pointer: Optional[PointerMark]) -> Optional[SittingChange]:
            return SittingChange(replace(stored, kept_text=new)) if stored is not None and stored.kept_text == seen else None

        return await self._store.sitting_conditional(user_id, slug, key, SittingStatus.CLOSED, change) is not None

    async def given(self, user_id: str, slug: str, key: str, box: Box, on: date) -> bool:
        """The posted text goes to its field, as an addition of code's that leaves the sitting's outcome alone."""
        at = self._clock()

        def change(stored: Optional[SittingRecord], pointer: Optional[PointerMark]) -> Optional[SittingChange]:
            kept = stored.kept_text if stored is not None else None
            if stored is None or kept is None or kept.state is not KeptState.POSTING:
                return None
            fields = {kept.field: kept.text}
            judged = amended(stored, box, Amendment(on, at, Actor.CODE, fields, GIVEN_WHY), Act(None, at, report=fields))
            if isinstance(judged, tuple):
                raise ValueError(f"{key}: {'; '.join(judged)}")
            return SittingChange(judged.record)

        return await self._store.sitting_conditional(user_id, slug, key, SittingStatus.CLOSED, change) is not None
