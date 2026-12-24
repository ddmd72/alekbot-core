"""Hook 5's kernel part (COACHING_PLATFORM_RFC §5.7 row 5): the programme's root written when a project of a registered
coaching type is created, a reopen or a new channel of one that has no root refused, and at a reopen the days of the
close and of the opening kept in the programme's own record (`domain/coaching/project_closing.py`).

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
files are the old procedure's, so its reopen is refused; it stays readable as a closed project. An open one that lost
its channel, or is moved to another, is refused the new channel by the same words: there it would answer as a course.

A close does nothing here. An opening is told before the host's write, while the project's record still holds its close,
so a failure raises and leaves the project closed, as the root's read does; the same press repeated completes it.

A project of any other type, and every project while no type is registered, costs no read and no write.

Public interface:
    ProgrammeLifecycle(registry, store, users, clock)
    ProgrammeLifecycle.lifecycle(event, project) -> LifecycleRefusal or None      a `LifecycleHook`
"""
from datetime import date, datetime, timezone
from typing import Callable, Optional

from ...domain.coaching.client_day import client_day
from ...domain.coaching.envelope import FORM_VERSION
from ...domain.coaching.project_closing import OPENING_NAMES, opening_writes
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
            return None
        if event not in (LifecycleEvent.REOPENED, LifecycleEvent.BOUND):
            return None
        if await self._store.read_root(project.user_id, project.slug) is None:
            logger.info("[CoachingProgramme] %s:%s refused to be %s: no programme", project.user_id[:8], project.slug,
                        event.value)
            return LifecycleRefusal(f"it was made before {project.template} projects had a programme, so it has no "
                                    "course to go on with; create a new project instead")
        if event is LifecycleEvent.REOPENED:
            await self._opened(project)
        return None

    async def _opened(self, project: Project) -> None:
        """The days of the close and of this opening put into the programme's record."""
        if project.archived is None:
            return
        now, day_of = self._clock(), await self._client_days(project)
        today, closed_on, outcome = day_of(now), day_of(project.archived.archived_at), project.archived.outcome
        done = await self._store.commit(project.user_id, project.slug, OPENING_NAMES, lambda reads: opening_writes(
            reads, now, closed_on, outcome, today))
        logger.info("[CoachingProgramme] %s:%s closed on %s, opened again on %s: %s", project.user_id[:8], project.slug,
                    closed_on, today, "recorded" if done.written else "on record already")

    async def _client_days(self, project: Project) -> Callable[[datetime], date]:
        user = await self._users.get_user(project.user_id)
        if user is None:
            raise LookupError("the project's owner is not read, so no day of its programme is known")
        zone, cutoff = user.config.timezone, self._registry.entry(project.template).switches.day_cutoff_hour
        return lambda at: client_day(at, zone, cutoff)

    async def _start(self, project: Project) -> None:
        now, day_of = self._clock(), await self._client_days(project)
        root = await self._store.create_root(project.user_id, project.slug, ProgrammeRoot(
            package=project.template, form_version=FORM_VERSION, created_at=now,
            start_on=day_of(now)))
        logger.info("[CoachingProgramme] %s:%s has a %s programme from %s", project.user_id[:8], project.slug,
                    root.package, root.start_on)
