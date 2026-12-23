"""Hook 5's kernel part (COACHING_PLATFORM_RFC §5.7 row 5): the programme's root written when a project of a registered
coaching type is created, and a reopen of one that has no root refused.

**Why at creation, not at the first run.** Everything of a programme is read from its root: the tick lists the project,
and a run without a root is told there is no programme and may write nothing. A root written by the first run would leave
a project that is on the owner's list and is no programme until he writes, would have every run pay for a check that
matters once, and would give two first runs at once the right to write it. At creation there is one writer, and the host
calls it after the project's files and before its record: a crash between leaves a root under no record, which nothing
reads, and the same command repeated completes it. The store's write is create-only, so the repeat keeps the first root
and its day.

`start_on` is the client day of the creation in the owner's own time zone, cut at the type's hour (`client_day`). A
user who cannot be read, or whose zone is unknown, raises, and the project is not created: the day is stored for ever,
so it is never guessed.

A coaching project without a root is one made before its type had a programme. It has no course to go on with, and its
files are the old procedure's, so its reopen is refused; it stays readable as a closed project.

A project of any other type, and every project while no type is registered, costs no read and no write.

Public interface:
    ProgrammeLifecycle(registry, store, users, clock)
    ProgrammeLifecycle.lifecycle(event, project) -> LifecycleRefusal or None      a `LifecycleHook`
"""
from datetime import datetime, timezone
from typing import Callable, Optional

from ...domain.coaching.client_day import client_day
from ...domain.coaching.envelope import FORM_VERSION
from ...domain.coaching.records import ProgrammeRoot
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching_hooks import LifecycleEvent, LifecycleRefusal
from ...domain.project import Project
from ...ports.coaching_store_port import CoachingStorePort
from ...ports.user_repository import UserRepository
from ...utils.logger import logger


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ProgrammeLifecycle:
    def __init__(self, registry: CoachingRegistry, store: CoachingStorePort, users: UserRepository,
                 clock: Callable[[], datetime] = _utc_now) -> None:
        self._registry = registry
        self._store = store
        self._users = users
        self._clock = clock

    async def lifecycle(self, event: LifecycleEvent, project: Project) -> Optional[LifecycleRefusal]:
        """What the project's programme does at `event` (module docstring); a store failure raises."""
        if not self._registry.is_coaching(project.template):
            return None
        if event is LifecycleEvent.CREATED:
            await self._start(project)
        elif event is LifecycleEvent.REOPENED and await self._store.read_root(project.user_id, project.slug) is None:
            logger.info("[CoachingProgramme] reopen of %s:%s refused: no programme", project.user_id[:8], project.slug)
            return LifecycleRefusal(f"it was made before {project.template} projects had a programme, so it has no "
                                    "course to go on with; create a new project instead")
        return None

    async def _start(self, project: Project) -> None:
        user = await self._users.get_user(project.user_id)
        if user is None:
            raise LookupError("the project's owner is not read, so its programme has no first day")
        now = self._clock()
        cutoff = self._registry.entry(project.template).switches.day_cutoff_hour
        root = await self._store.create_root(project.user_id, project.slug, ProgrammeRoot(
            package=project.template, form_version=FORM_VERSION, created_at=now,
            start_on=client_day(now, user.config.timezone, cutoff)))
        logger.info("[CoachingProgramme] %s:%s has a %s programme from %s", project.user_id[:8], project.slug,
                    root.package, root.start_on)
