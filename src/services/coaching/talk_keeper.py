"""Who deletes the turns a type kept to read (hook 10; the mark: `domain/coaching/talk_read.py`). The host left them, so
nothing else does: no project is ever deleted, and a turn has no expiry of its own.

| Called by | What goes |
|---|---|
| the reading, at its end (`clean`) | the turns read that have left the session |
| the reading given up (`give_up`) | the same, nothing having been read: the course stands as without a reading |
| the hourly tick (`sweep`), for every programme, closed, unbound or of a locked user too | what a dead task left of the first two; and what has waited as long as a turn may be kept (`talk_read.KEPT_FOR`) |

A turn the session keeps is never deleted here: it stays in `read` until the fold it leaves by.

Public interface:
    TalkKeeper(store, projects, registry, clock)
    clean(user_id, project), give_up(user_id, project, task, why, numbers=None)
                                       `numbers` None: all that waits; a failure raises
    sweep(user_id, project)                                            a failure raises; without a mark: one read
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable, Optional, Tuple

from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching.talk_read import TalkState, cleaned, overdue, settled
from ...domain.project import Project
from ...ports.coaching_store_port import CoachingStorePort
from ...ports.project_store_port import ProjectStorePort
from ...utils.logger import logger


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class TalkKeeper:
    def __init__(self, store: CoachingStorePort, projects: ProjectStorePort, registry: CoachingRegistry,
                 clock: Callable[[], datetime] = _utc_now) -> None:
        self._store = store
        self._projects = projects
        self._registry = registry
        self._clock = clock

    async def clean(self, user_id: str, project: Project) -> None:
        mark = await self._store.talk_read(user_id, project.slug)
        # a turn out of the session never comes back into it, so a project read a while ago can only keep one too long
        gone = sorted(set(mark.read) - set(project.session.current_seqs())) if mark is not None else []
        if not gone:
            return
        hints = self._registry.entry(project.template).descriptor.hints_stay
        await self._projects.delete_turns(user_id, project.slug, gone, hints=hints)
        await self._store.move_talk_read(user_id, project.slug, lambda m: cleaned(m, gone))
        logger.info("[CoachingTalk] %s:%s %d turn(s) deleted", user_id[:8], project.slug, len(gone))

    async def give_up(self, user_id: str, project: Project, task: str, why: str,
                      numbers: Optional[Tuple[int, ...]] = None) -> None:
        mark = await self._store.talk_read(user_id, project.slug)
        given = mark.waiting if mark is not None and numbers is None else numbers
        if given:
            logger.error("[CoachingTalk] %s:%s %d turn(s) are not read: %s", user_id[:8], project.slug, len(given), why)
            await self._store.move_talk_read(user_id, project.slug,
                                             lambda m: settled(m, self._clock(), task, given, TalkState.FAILED))
        await self.clean(user_id, project)

    async def sweep(self, user_id: str, project: Project) -> None:
        mark = await self._store.talk_read(user_id, project.slug)
        if mark is None:
            return
        if overdue(mark, self._clock()):
            await self.give_up(user_id, project, mark.task, "they waited as long as a turn may be kept")
        else:
            await self.clean(user_id, project)
