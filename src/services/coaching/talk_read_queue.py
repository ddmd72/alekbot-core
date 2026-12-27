"""Hook 10, the folded talk offered before the fold's cut (COACHING_PLATFORM_RFC §5.7): whether the project's type has
something of it to read (`domain/coaching/extension/fold.py` `ReadsTalk`), the mark of what is to be read
(`domain/coaching/talk_read.py`) and the one task that reads it (`talk_read_task.py`).

A talk is taken when a turn nobody has read belongs to a sitting the type reads, or when a turn that leaves waits for an
earlier reading still. All of it is taken, the turns the session keeps among it: they are read now, with the rest of their
talk, and not at the fold they leave by.

The mark is written first and the task queued after it, so no task finds nothing to do. Whatever fails answers False, and
the host deletes the turns as it does for every other project; the numbers are taken back then. So they are when the host
stops waiting and cancels the hook, which stays cancelled. The same fold may ask
again, having died before its cut: the numbers are a set, and the task's name is the fold's (`talk_read.task_key`).

Public interface:
    TALK_READ_TASK, TALK_READ_DEADLINE_S, talk_dedup_key(user_id, slug, key, look)
    TalkLook(user_id, slug, generation, key, look, tries, since)      one task's payload; .next(tries)
    TalkReadQueue(dispatch, store, registry, folds, on, clock)
    talk_leaves(user_id, project, moment, numbers) -> bool      the hook (`TalkLeavesHook`)
    look(TalkLook, delay_seconds)                               raises when the queue refuses
    unread(user_id, slug, package, generation, day, begins) -> bool     whether a sitting the plan waits for is still to be read
                                                                (`talk_read.unread`, `plan_awaits`); a failed read raises
    read_sittings(store, half, programme, turns, zone, cutoff) -> (sittings, numbers)
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from typing import Callable, FrozenSet, List, Mapping, Optional, Sequence, Set, Tuple

from ...domain.coaching.client_day import client_day
from ...domain.coaching.extension.fold import ReadsTalk, TypeFold, plan_awaits
from ...domain.coaching.extension.services import ProgrammeRef
from ...domain.coaching.records import SittingRecord
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching.talk_read import AWAITED_FOR, offered, sitting_numbers, task_key, unread, withdrawn
from ...domain.coaching_hooks import FoldMoment, FoldTurn
from ...domain.project import Project
from ...ports.coaching_store_port import CoachingStorePort
from ...utils.logger import logger
from .day_tick_task import Dispatch

TALK_READ_TASK = "coaching_talk_read"
TALK_READ_DEADLINE_S = 1800         # the Cloud Tasks maximum and the main service's Cloud Run `--timeout`, as the fold's
_TAKE_BACK_S = 5.0                  # the fold stands still meanwhile; what is not taken back by then is the hourly tick's


def talk_dedup_key(user_id: str, slug: str, key: str, look: int = 1) -> str:
    return f"{TALK_READ_TASK}:{user_id}:{slug}:{key}" + (f":{look}" if look > 1 else "")


@dataclass(frozen=True)
class TalkLook:
    """`generation`: the one the fold cuts; `key`: the fold's name in the mark and the queue; `look`: which look of that fold this
    is, for the task's name; `tries`: how many times the model has been asked for it already;
    `since`: `FoldMoment.since` of that fold, ISO ("" when it was the first), from when on the archives before it are looked for."""

    user_id: str
    slug: str
    generation: int
    key: str
    look: int = 1
    tries: int = 0
    since: str = ""

    def next(self, tries: int) -> "TalkLook":
        return replace(self, look=self.look + 1, tries=tries)


async def read_sittings(store: CoachingStorePort, half: ReadsTalk, programme: ProgrammeRef, turns: Sequence[FoldTurn],
                        zone: str, cutoff: int) -> Tuple[Tuple[SittingRecord, ...], FrozenSet[int]]:
    """The sittings of `turns` the type reads, the oldest first, and the turns that are theirs."""
    if not turns:
        return (), frozenset()
    since = client_day(min(turn.at for turn in turns), zone, cutoff) - timedelta(days=1)   # one that ran past midnight
    held: List[SittingRecord] = []
    numbers: Set[int] = set()
    for sitting in (await store.sittings_since(programme.user_id, programme.slug, since)).records:
        own = sitting_numbers(sitting, turns) if half.reads_sitting(sitting) else frozenset()
        if own:
            held.append(sitting)
            numbers |= own
    return tuple(held), frozenset(numbers)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class TalkReadQueue:
    """`on`: the switch `COACHING_TALK_READ`, asked at each fold; off, no talk is taken and nothing is read."""

    def __init__(self, dispatch: Dispatch, store: CoachingStorePort, registry: CoachingRegistry,
                 folds: Mapping[str, TypeFold], on: Callable[[], bool],
                 clock: Callable[[], datetime] = _utc_now) -> None:
        self._dispatch = dispatch
        self._store = store
        self._registry = registry
        self._folds = folds
        self._on = on
        self._clock = clock

    async def talk_leaves(self, user_id: str, project: Project, moment: FoldMoment, numbers: Tuple[int, ...]) -> bool:
        half = self._folds.get(project.template)
        if not isinstance(half, ReadsTalk) or not self._on():
            return False
        slug, generation, who = project.slug, project.session.generation, f"{user_id[:8]}:{project.slug}"
        taken: Set[int] = {turn.number for turn in moment.turns} | set(numbers)
        key: Optional[str] = None
        try:
            mark = await self._store.talk_read(user_id, slug)
            read = set(mark.read) if mark is not None else set()
            cutoff = self._registry.entry(project.template).switches.day_cutoff_hour
            _, held = await read_sittings(self._store, half, ProgrammeRef(user_id, slug), moment.turns, moment.zone, cutoff)
            if not held - read and not (mark is not None and set(mark.waiting) & set(numbers)):
                return False
            key = task_key(mark, generation, self._clock())
            name = key
            await self._store.move_talk_read(user_id, slug, lambda m: offered(m, self._clock(), name, taken))
            await self.look(TalkLook(user_id, slug, generation, key,
                                     since=moment.since.isoformat() if moment.since is not None else ""))
            return True
        except asyncio.CancelledError:      # late: the host lets the turns go
            logger.error("[CoachingTalk] %s: the talk is not kept to be read: the hook was cancelled", who)
            if key is not None:
                await self._take_back(user_id, slug, key, taken)
            raise
        except Exception as e:
            logger.error("[CoachingTalk] %s: the talk is not kept to be read: %s: %s", who, type(e).__name__, e, exc_info=True)
            if key is not None:
                await self._take_back(user_id, slug, key, taken)
            return False

    async def unread(self, user_id: str, slug: str, package: str, generation: int, day: date, begins: int = 0) -> bool:
        """Asked by whoever makes a plan that rests on what a reading finds. Switched off, nothing is read, so nothing is waited for."""
        half = self._folds.get(package)
        if not isinstance(half, ReadsTalk) or not self._on():
            return False
        mark, page = await asyncio.gather(self._store.talk_read(user_id, slug),
                                          self._store.sittings_since(user_id, slug, day - AWAITED_FOR))
        return unread((s for s in page.records if plan_awaits(half, s)), mark, generation, day, begins)

    async def look(self, look: TalkLook, delay_seconds: int = 0) -> None:
        """A name the queue holds already is this very look, queued by a delivery before this one."""
        name = await self._dispatch.enqueue_worker_task(
            "coaching_talk_read",
            {"user_id": look.user_id, "slug": look.slug, "generation": look.generation, "key": look.key, "look": look.look,
             "tries": look.tries, "since": look.since},
            delay_seconds=delay_seconds, deadline_seconds=TALK_READ_DEADLINE_S,
            dedup_key=talk_dedup_key(look.user_id, look.slug, look.key, look.look))
        logger.info("[CoachingTalk] %s:%s fold %s look %d %s", look.user_id[:8], look.slug, look.key, look.look,
                    "queued" if name else "already queued")

    async def _take_back(self, user_id: str, slug: str, key: str, numbers: Set[int]) -> None:
        try:
            await asyncio.wait_for(self._store.move_talk_read(
                user_id, slug, lambda m: withdrawn(m, self._clock(), key, numbers)), _TAKE_BACK_S)
        except Exception as e:          # the hourly tick clears it
            logger.error("[CoachingTalk] %s:%s the numbers are not taken back: %s: %s", user_id[:8], slug,
                         type(e).__name__, e)
