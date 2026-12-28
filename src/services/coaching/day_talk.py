"""What the client and the coach had written in the chat on one day before a moment of it, for a type that reads something of
that day beside the chat and has to know what had stood there (COACHING_PLATFORM_RFC §5.6.2).

The day may have been folded since, more than once, so its turns are looked for in the session and in the archives
(`talk_archive.earlier_words`). A day whose beginning is found in neither is no day to judge by: `DayNotSeen`, and the caller
asks again later, since a store that did not answer looks the same.

Public interface:
    DayNotSeen
    DayTalk(projects, store, registry, read, archive, clock)
        .before(user_id, slug, zone, at) -> FoldTalk      the turns sent on the client day of `at` before it, beside the records
        .records(user_id, slug, zone) -> FoldTalk         the records as they stand now, with no turn
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable, Tuple

from ...domain.coaching.client_day import client_day
from ...domain.coaching.extension.fold import FoldTalk, FoldTurn
from ...domain.coaching.extension.services import ProgrammeRef
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching_hooks import FoldMoment
from ...domain.project_fold_inputs import fold_turns
from ...ports.coaching_store_port import CoachingStorePort
from ...ports.project_store_port import ProjectStorePort
from .fold_writes import read_talk
from .programme_reader import ReadProgramme
from .talk_archive import ArchiveText, earlier_words

_FOLDS_BACK = 40            # of a few a day: something of last week may still be read


class DayNotSeen(Exception):
    """The chat of the day is not at hand from its beginning."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class DayTalk:
    def __init__(self, projects: ProjectStorePort, store: CoachingStorePort, registry: CoachingRegistry, read: ReadProgramme,
                 archive: ArchiveText, clock: Callable[[], datetime] = _utc_now) -> None:
        self._projects = projects
        self._store = store
        self._registry = registry
        self._read = read
        self._archive = archive
        self._clock = clock

    async def before(self, user_id: str, slug: str, zone: str, at: datetime) -> FoldTalk:
        session = await self._projects.load_session(user_id, slug)
        if session is None:
            raise LookupError("no such project")
        state, cutoff = session.project.session, self._cutoff(session.project.template)
        day, here = client_day(at, zone, cutoff), fold_turns(session.turns)
        earlier, since = await earlier_words(
            self._archive, user_id, slug, state.generation - 1, here, {turn.seq for turn in session.turns} or {state.next_seq},
            at, zone, cutoff, self._clock(), folds_back=_FOLDS_BACK)
        if since is not None and client_day(since, zone, cutoff) >= day:
            raise DayNotSeen(f"the chat of {day.isoformat()} is not seen from its beginning")
        turns = tuple(sorted((t for t in (*earlier, *here) if t.at < at and client_day(t.at, zone, cutoff) == day),
                             key=lambda t: t.number))
        return await self._beside(user_id, slug, zone, session.project.template, turns)

    async def records(self, user_id: str, slug: str, zone: str) -> FoldTalk:
        project = await self._projects.get_project(user_id, slug)
        if project is None:
            raise LookupError("no such project")
        return await self._beside(user_id, slug, zone, project.template, ())

    def _cutoff(self, package: str) -> int:
        return self._registry.entry(package).switches.day_cutoff_hour

    async def _beside(self, user_id: str, slug: str, zone: str, package: str, turns: Tuple[FoldTurn, ...]) -> FoldTalk:
        cutoff, now = self._cutoff(package), self._clock()
        root = await self._store.read_root(user_id, slug)
        if root is None:
            raise LookupError("no such programme")
        facts = (await self._read(user_id, slug, package, client_day(now, zone, cutoff), root.start_on)).facts
        return await read_talk(self._store, ProgrammeRef(user_id, slug), facts, FoldMoment(now, None, zone, turns), cutoff)
