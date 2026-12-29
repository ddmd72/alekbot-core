"""The pass of a project fold that goes over the finished sittings of a programme (COACHING_PLATFORM_RFC §5.7; the protocol:
`domain/project_fold_pass.py`), for every type whose half of the fold reads its talks (`extension/fold.py` `ReadsTalk`).

**What is read.** The sittings the type names that turns of the folded talk belong to. A turn the fold before kept in the session was
folded, and read, with it: it stands in the talk to be understood by and carries no quote again. The day's words an earlier fold took
away come from the archive (`talk_archive.py`), for the code that asks what the client had been shown.

**What is written.** What the answers come to goes to the fold's own writer (`fold_writes.py`), which checks and stores it: the
items that rest on a turn first, then, over the talk read anew, the values that follow from what stands on record. An item that rests on
a turn not read now is dropped. The writer answers what is on record already as such, so the same answers may be written again
after a crash. An answer that is missing costs its own part of the list alone: what it was asked about keeps the label it had.

The client is not asked for, nothing is posted and no sitting is opened or closed. A closed project's last talk is read like any other.

Public interface:
    TalkPass(store, registry, read, folds, archive, write)
    read_sittings(store, half, programme, turns, zone, cutoff) -> (sittings, numbers)
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import timedelta
from typing import Any, FrozenSet, List, Mapping, Optional, Sequence, Set, Tuple

from ...domain.coaching.client_day import client_day
from ...domain.coaching.extension.fold import FoldTalk, ReadsTalk, TalkReading, TypeFold
from ...domain.coaching.extension.services import ProgrammeRef
from ...domain.coaching.records import SittingRecord
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching.talk_read import sitting_numbers
from ...domain.coaching_hooks import FoldMoment, FoldTurn, FoldWrite, FoldWritesHook, FoldWritten
from ...domain.project import Project
from ...domain.project_fold_pass import Answered, PassRequest
from ...domain.project_spend import ProjectSpendKind
from ...ports.coaching_store_port import CoachingStorePort
from ...utils.logger import logger
from .fold_writes import read_talk
from .programme_reader import ReadProgramme
from .talk_archive import ArchiveText, earlier_words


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


@dataclass(frozen=True)
class _Talk:
    """What a pass works on; `moment`: the fold's, with the day's earlier words among its turns."""

    half: ReadsTalk
    talk: FoldTalk
    reading: TalkReading
    moment: FoldMoment
    cutoff: int


class TalkPass:
    name = "lesson_marks"        # as a type's policy names it (`domain/project_policy.py`)
    spend = ProjectSpendKind.TALK_READ

    def __init__(self, store: CoachingStorePort, registry: CoachingRegistry, read: ReadProgramme,
                 folds: Mapping[str, TypeFold], archive: ArchiveText, write: FoldWritesHook) -> None:
        self._store = store
        self._registry = registry
        self._read = read
        self._folds = folds
        self._archive = archive
        self._write = write

    async def requests(self, user_id: str, project: Project, moment: FoldMoment) -> Tuple[PassRequest, ...]:
        held = await self._talk(user_id, project, moment)
        return await held.half.requests(held.talk, held.reading) if held is not None else ()

    def read(self, project: Project, answer: Mapping[str, Any]) -> None:
        half = self._half(project)
        if half is not None:
            half.check_answer(answer)

    async def write(self, user_id: str, project: Project, moment: FoldMoment, answered: Tuple[Answered, ...]) -> FoldWritten:
        held = await self._talk(user_id, project, moment)
        if held is None:
            return FoldWritten()
        who = f"{user_id[:8]}:{project.slug}"
        items: List[FoldWrite] = []
        for request, answer in answered:
            asked = held.half.items(held.talk, held.reading, request, answer)
            kept = [item for item in asked if not item.record and item.turn in held.reading.numbers]
            if len(kept) != len(asked):
                logger.info("[CoachingTalk] %s request %s: %d item(s) rest on no turn read now; dropped", who, request.name,
                            len(asked) - len(kept))
            items.extend(kept)
        first = await self._write(user_id, project, held.moment, tuple(items)) if items else FoldWritten()
        after = await read_talk(self._store, held.talk.programme, held.talk.facts, held.moment, held.cutoff)
        labels = tuple(item for item in await held.half.labels(
            after, held.reading, tuple(r for r, _ in answered), tuple(a for _, a in answered)) if item.record)
        second = await self._write(user_id, project, held.moment, labels) if labels else FoldWritten()
        done = FoldWritten(first.written + second.written, first.already + second.already, first.refused + second.refused,
                           first.broken + second.broken)
        logger.info("[CoachingTalk] %s read: sittings=%d turns=%d items=%d written=%d already=%d refused=%d; "
                    "values=%d written=%d already=%d refused=%d", who, len(held.reading.sittings), len(held.reading.numbers),
                    len(items), first.written, first.already, first.refused, len(labels), second.written, second.already,
                    second.refused)
        if done.broken:         # nothing comes back to them: the next fold's own answer is asked about what has no label
            logger.error("[CoachingTalk] %s %d item(s) not written: something failed", who, done.broken)
        return done

    # -- implementation -------------------------------------------------------------------------------------------

    def _half(self, project: Project) -> Optional[ReadsTalk]:
        half = self._folds.get(project.template)
        return half if isinstance(half, ReadsTalk) and self._registry.is_coaching(project.template) else None

    async def _talk(self, user_id: str, project: Project, moment: FoldMoment) -> Optional[_Talk]:
        """None when nothing of the folded talk is a sitting the type reads. A failed read raises."""
        half, slug, session = self._half(project), project.slug, project.session
        if half is None:
            return None
        cutoff, programme = self._registry.entry(project.template).switches.day_cutoff_hour, ProgrammeRef(user_id, slug)
        sittings, held = await read_sittings(self._store, half, programme, moment.turns, moment.zone, cutoff)
        numbers = held - frozenset(session.kept_seqs)
        root = await self._store.read_root(user_id, slug) if numbers else None
        if root is None:
            return None
        first = min(turn.at for turn in moment.turns if turn.number not in session.kept_seqs)
        earlier, since = await earlier_words(self._archive, user_id, slug, session.generation - 1, moment.turns,
                                             session.current_seqs(), first, moment.zone, cutoff, moment.now, moment.since)
        # by the session's own turns: the archive's have no ids, so the end of an earlier sitting of the day is not to be found there
        own = tuple(s for s in sittings if sitting_numbers(s, moment.turns) & numbers)
        moment = replace(moment, since=since, turns=tuple(sorted((*earlier, *moment.turns), key=lambda turn: turn.number)))
        facts = (await self._read(user_id, slug, project.template, client_day(moment.now, moment.zone, cutoff), root.start_on,
                                  state=True)).facts
        return _Talk(half, await read_talk(self._store, programme, facts, moment, cutoff), TalkReading(own, numbers), moment, cutoff)
