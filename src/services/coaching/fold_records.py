"""Hook 8, what a coaching programme gives the fold of its project's conversation (COACHING_PLATFORM_RFC §5.7): what its
record holds at that moment and how the Handoff section is stored (`domain/coaching/fold_view.py` holds both, and why).

It only reads: the root, then the chat's own read of the programme (`ProgrammeReader.read` with the longer read, so the
fold sees what the coach would see under a message now), and the type's card kinds, of every kind of run, counted on it.
Nothing is settled or closed here; the next run does that. The day is the client's day of the fold.

A read that fails, or a record that does not render, is logged, and the fold is told that the record was not read: the
section still gets its day, and a status that stands there is kept, since nobody knows whether a sitting was held. A fact
that could not be counted is named, so that the list never passes for whole. A project of no registered coaching
type, or with no programme, gets nothing, and the first costs no read.

A type that writes its records at the fold (`extension/fold.py`) is also asked for the places to look in the talk, when a
message of the client's lies in it; a failure there leaves them out and nothing else. How many gaps of the record it is shown
is logged here, since a fold that answers none of them hands nothing to hook 9.

Public interface:
    FoldRecordsReader(store, registry, read, folds={})
        .records(user_id, project, moment) -> FoldRecords         the hook (`FoldRecordsHook`)
"""
from dataclasses import replace
from typing import Mapping, Optional

from ...domain.coaching.client_day import client_day
from ...domain.coaching.extension.fold import TypeFold
from ...domain.coaching.extension.services import ProgrammeRef
from ...domain.coaching.facts import Facts
from ...domain.coaching.fold_view import fold_text, handoff, held_since, sitting_word, unread_text
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching_hooks import FoldMoment, FoldRecords
from ...domain.project import Project
from ...ports.coaching_store_port import CoachingStorePort
from ...utils.logger import logger
from .card_count import CARD_SECONDS, count_cards
from .fold_writes import by_kind, gaps_of, read_talk
from .programme_reader import ReadProgramme


class FoldRecordsReader:
    def __init__(self, store: CoachingStorePort, registry: CoachingRegistry, read: ReadProgramme,
                 folds: Optional[Mapping[str, TypeFold]] = None) -> None:
        self._store = store
        self._registry = registry
        self._read = read
        self._folds = folds if folds is not None else {}

    async def records(self, user_id: str, project: Project, moment: FoldMoment) -> FoldRecords:
        package = project.template
        if not self._registry.is_coaching(package):
            return FoldRecords()
        entry = self._registry.entry(package)
        word = sitting_word(entry.descriptor)
        day = client_day(moment.now, moment.zone, entry.switches.day_cutoff_hour)
        try:
            root = await self._store.read_root(user_id, project.slug)
            if root is None:
                return FoldRecords()
            read = await self._read(user_id, project.slug, package, day, root.start_on, state=True)
            found, failed = await count_cards(entry.descriptor.dues.cards, read.facts, user_id, CARD_SECONDS)
            held = held_since(read, moment.since)
            places = await self._places(ProgrammeRef(user_id, project.slug), package, read.facts, moment)
            text = fold_text(replace(read, zone=moment.zone), day, held, found, word, failed, places)
        except Exception as e:      # the fold goes on: the talk and the files are there without the record
            logger.error("[CoachingFold] %s:%s records not read: %s: %s", user_id[:8], project.slug, type(e).__name__, e,
                         exc_info=True)
            return FoldRecords(unread_text(day, word), handoff(day, None, word))
        return FoldRecords(text, handoff(day, held, word))

    async def _places(self, programme: ProgrammeRef, package: str, facts: Facts, moment: FoldMoment) -> str:
        half = self._folds.get(package)
        if half is None or not any(turn.words for turn in moment.turns):
            return ""
        try:
            talk = await read_talk(self._store, programme, facts, moment,
                                   self._registry.entry(package).switches.day_cutoff_hour)
            gaps = await gaps_of(half, talk)
            if gaps:
                logger.info("[CoachingFold] %s:%s gaps shown to the fold: %s", programme.user_id[:8], programme.slug,
                            by_kind(gaps))
            return await half.places(talk)
        except Exception as e:
            logger.error("[CoachingFold] %s:%s the places to look not found out: %s: %s", programme.user_id[:8],
                         programme.slug, type(e).__name__, e, exc_info=True)
            return ""
