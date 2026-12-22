"""The mode mirror (COACHING_PLATFORM_RFC §5.6.2): for a type that decides its project's mode itself (the template's
`mode_owner: coaching`), the mode is one attribute of the programme, whose values are the host's own mode names, and
the project's record is its mirror. A type asks for it from its `after_write` when a unit plan comes into force, and
`settle` replays that call at every run's start, so it must cost little and write once.

**The value takes effect with a unit, never inside one.** The mirror writes the value in force only when it was
recorded by the time the running attempt of the unit opened; a value recorded later waits for the next one. The
running attempt's opening is its first `unit` record: a new version of the same unit's plan writes another record of
the same attempt and opens nothing.

It writes nothing when the project is gone or closed, when no value or no unit is recorded, when the project is in
that mode already (a replay), when the value waits, and when the project's mode moved since it was read (the next run
mirrors it). A write goes through the project store's `append_mode`, under the mode it read and the project's
generation, and is kept as `coaching_current/_mirror` with the day the unit opened. It raises no event: the "the owner
changed the mode" turn is the command's (`ProjectCommandService`), and nobody changed it here.

Reads: the project and the projection of two attributes; the unit's log only when the mode differs and the value is
not newer than the newest unit record. A failure raises: the after-write dispatch logs it, and the next replay tries again.

Public interface:
    ModeMirror(projects, store, clock)
    mirror(user_id, slug, attribute) -> bool          whether it wrote the mode
"""
from datetime import date, datetime, timezone
from typing import Callable, Optional, Tuple

from ...domain.coaching.names import UNIT
from ...domain.coaching.projection import DocName
from ...domain.coaching.records import ValueRecord
from ...domain.coaching.store_calls import CommitNames, CommitReads, CommitWrites, MirrorMark
from ...domain.project import ModeChange
from ...domain.project_mode import ProjectModeEntry
from ...ports.coaching_store_port import CoachingStorePort
from ...ports.project_store_port import ProjectStorePort
from ...utils.logger import logger


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _moment(value: ValueRecord) -> Tuple[date, datetime]:
    return value.envelope.on, value.envelope.at


class ModeMirror:
    def __init__(self, projects: ProjectStorePort, store: CoachingStorePort,
                 clock: Callable[[], datetime] = _utc_now) -> None:
        self._projects = projects
        self._store = store
        self._clock = clock

    async def mirror(self, user_id: str, slug: str, attribute: str) -> bool:
        """The value in force of `attribute` as the project's mode (module docstring)."""
        project = await self._projects.get_project(user_id, slug)
        if project is None or project.archived is not None:
            return False
        read = await self._store.read_projection(user_id, slug, (attribute, UNIT))
        wanted, unit = read.docs[DocName(attribute)].value(), read.docs[DocName(UNIT)].value()
        if wanted is None or unit is None or _moment(wanted) > _moment(unit):
            return False
        mode = str(wanted.fields.get("value") or "")
        if mode == project.mode:
            return False
        opened = await self._opening(user_id, slug, unit)
        if _moment(wanted) > _moment(opened):
            return False
        generation = project.session.generation
        outcome = await self._projects.append_mode(
            user_id, slug, ProjectModeEntry(mode=mode, since=self._clock(), generation=generation),
            expected_current=project.mode)
        if outcome is not ModeChange.SET:
            logger.info("[CoachingMode] %s:%s mode %s not mirrored: %s", user_id[:8], slug, mode, outcome.value)
            return False
        await self._store.commit(user_id, slug, CommitNames(mirror=True),
                                 _marked(MirrorMark(mode, generation, opened.envelope.on)))
        logger.info("[CoachingMode] %s:%s mode %s mirrored from %s", user_id[:8], slug, mode, wanted.envelope.id)
        return True

    async def _opening(self, user_id: str, slug: str, unit: ValueRecord) -> ValueRecord:
        """The first `unit` record of the running attempt."""
        def attempt(value: ValueRecord) -> Tuple[Optional[object], Optional[object]]:
            return value.fields.get("id"), value.fields.get("attempt")

        records = (await self._store.history(user_id, slug, UNIT)).records
        return min((v for v in records if attempt(v) == attempt(unit)), key=_moment, default=unit)


def _marked(mark: MirrorMark) -> Callable[[CommitReads], CommitWrites]:
    return lambda reads: CommitWrites(mirror=mark)
