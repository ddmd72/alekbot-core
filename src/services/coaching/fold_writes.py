"""Hook 9, what the fold of a programme's conversation writes to its records (COACHING_PLATFORM_RFC §5.7), and the talk
hook 8 shows the type's half (`domain/coaching/extension/fold.py`).

The fold's answer asks, code decides, one item at a time, in the order given:

| Checked here, for every type | Refused when |
|---|---|
| the turn | the number is none of the folded turns |
| the words | they are quoted from the client's own words and it is not known that they were typed (a voice note's transcript, a turn stored before that was kept, a turn nobody wrote) |
| the quote | it does not stand in those words, or in the answer for a kind of `TypeFold.answer_kinds`, exactly once (`quote.py`) |

The type's half then says what the item means and writes it or refuses. Its run is the message's own (`CoachingRun.as_of`):
its instant, its client day, its turn, the client's words, and the actor `role_agent:fold`. So a verdict that comes hours
after the sitting closed lies in that sitting, whose outcome and whose line stay as they were: nothing here judges, opens
or closes one. The write it is given takes observations alone (`_observing`): no value, plan, note or status is written at a fold,
whatever an item asks.

Never raises: a refused item, a failed read or a failed write is logged and the rest goes on. The same items may come
again, since a stored fold is applied again after a crash; what stands on record is answered so and not written twice
(`write_service.py`, "A run for an earlier message"). The plan of the next sittings may have been made between the talk
and its fold, without what is written here: how often is logged, and nothing is done about it.

Public interface:
    FOLD_ACTOR, FOLD_RUN_ORIGIN
    read_talk(store, programme, facts, moment, cutoff) -> FoldTalk
    FoldWriter(store, registry, read, write, folds)
        .write(user_id, project, moment, writes) -> FoldWritten            the hook (`FoldWritesHook`)
"""
from dataclasses import dataclass, replace
from datetime import date
from typing import Any, Awaitable, Callable, Dict, List, Mapping, Tuple, Union

from ...domain.coaching.bound_programme import BoundProgramme
from ...domain.coaching.client_day import client_day
from ...domain.coaching.envelope import ROLE_AGENT_PREFIX, TurnRef
from ...domain.coaching.extension.fold import FoldItem, FoldResult, FoldTalk, TypeFold
from ...domain.coaching.extension.services import ProgrammeRef
from ...domain.coaching.facts import Facts
from ...domain.coaching.names import Modality
from ...domain.coaching.plan_run import RunState
from ...domain.coaching.quote import find_quote
from ...domain.coaching.records import EvidenceRecord
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching.run import CoachingRun
from ...domain.coaching.write_call import Op, WriteAnswer
from ...domain.coaching_hooks import FoldMoment, FoldTurn, FoldWrite, FoldWritten
from ...domain.project import Project
from ...ports.coaching_store_port import CoachingStorePort
from ...utils.logger import logger
from .programme_reader import ReadProgramme

FOLD_ACTOR = f"{ROLE_AGENT_PREFIX}fold"
FOLD_RUN_ORIGIN = "background:project_fold"
OBSERVES_ONLY = "the fold writes observations alone"
NO_SUCH_TURN = "no turn of this fold has that number"
NOT_TYPED = "the client's words of that turn are not known to have been typed"
KernelWrite = Callable[[CoachingRun, Mapping[str, Any]], Awaitable[WriteAnswer]]


async def _on_record(store: CoachingStorePort, programme: ProgrammeRef, turns: Tuple[FoldTurn, ...],
                     since: date) -> Tuple[Dict[int, Tuple[EvidenceRecord, ...]], Tuple[EvidenceRecord, ...]]:
    """The evidence each of the turns has on record, by its number, and what since that day quotes a file."""
    numbers = {turn.id: turn.number for turn in turns if turn.id}
    found: Dict[int, List[EvidenceRecord]] = {}
    held = (await store.evidence_since(programme.user_id, programme.slug, since)).records
    for record in held:
        turn = record.envelope.turn
        if turn is not None and turn.id in numbers:
            found.setdefault(numbers[turn.id], []).append(record)
    return {number: tuple(records) for number, records in found.items()}, tuple(r for r in held if r.source.file)


async def read_talk(store: CoachingStorePort, programme: ProgrammeRef, facts: Facts, moment: FoldMoment,
                    cutoff: int) -> FoldTalk:
    """The folded talk beside the records (`FoldTalk`); a failed read raises."""
    days = {turn.number: client_day(turn.at, moment.zone, cutoff) for turn in moment.turns}
    since = client_day(moment.since, moment.zone, cutoff) if moment.since is not None else None
    held, of_files = await _on_record(store, programme, moment.turns, min(days.values())) if days else ({}, ())
    return FoldTalk(programme, facts, moment.zone, moment.turns, days, held, since, of_files)


def _observing(write: KernelWrite, run: CoachingRun) -> Callable[[Mapping[str, Any]], Awaitable[WriteAnswer]]:
    """The coaching tool's write bound to `run`, for observations alone (module docstring)."""

    async def observe(args: Mapping[str, Any]) -> WriteAnswer:
        records = args.get("records")
        if not isinstance(records, list) or not records or not all(
                isinstance(r, Mapping) and r.get("op") == Op.OBSERVE.value for r in records):
            return WriteAnswer(OBSERVES_ONLY, failed=True, refused=1)
        return await write(run, args)

    return observe


@dataclass(frozen=True)
class _Fold:
    """One fold's items being written: the type's half, the project, the moment and the folded generation."""

    half: TypeFold
    project: Project
    moment: FoldMoment
    generation: int


class FoldWriter:
    def __init__(self, store: CoachingStorePort, registry: CoachingRegistry, read: ReadProgramme, write: KernelWrite,
                 folds: Mapping[str, TypeFold]) -> None:
        self._store = store
        self._registry = registry
        self._read = read
        self._write = write
        self._folds = folds

    async def write(self, user_id: str, project: Project, moment: FoldMoment,
                    writes: Tuple[FoldWrite, ...]) -> FoldWritten:
        package, half = project.template, self._folds.get(project.template)
        if not writes or half is None or not self._registry.is_coaching(package):
            return FoldWritten()
        cutoff = self._registry.entry(package).switches.day_cutoff_hour
        try:
            root = await self._store.read_root(user_id, project.slug)
            if root is None:
                return FoldWritten(refused=len(writes))
            read = await self._read(user_id, project.slug, package, client_day(moment.now, moment.zone, cutoff),
                                    root.start_on, state=True)
            talk = await read_talk(self._store, ProgrammeRef(user_id, project.slug), read.facts, moment, cutoff)
        except Exception as e:
            logger.error("[CoachingFold] %s:%s records not read, %d item(s) of the fold not written: %s: %s", user_id[:8],
                         project.slug, len(writes), type(e).__name__, e, exc_info=True)
            return FoldWritten(refused=len(writes))
        fold = _Fold(half, project, moment, project.session.generation)
        written = already = refused = 0
        days: List[date] = []
        for item in writes:
            result, talk = await self._one(fold, talk, item)
            if result.written:
                written += 1
                days.append(talk.days[item.turn])
            elif result.already:
                already += 1
            else:
                refused += 1
                logger.info("[CoachingFold] %s:%s item %d (%s, turn %d) not written: %s", user_id[:8], project.slug,
                            item.place, item.kind[:40], item.turn, result.refused or "refused")
        await self._after_the_plan(user_id, project.slug, moment, cutoff, days)
        return FoldWritten(written, already, refused)

    async def _one(self, fold: _Fold, talk: FoldTalk, write: FoldWrite) -> Tuple[FoldResult, FoldTalk]:
        """What came of one item, and the talk as it stands after it. An item is apart from every other: whatever it
        raises is its own refusal."""
        try:
            item = self._item(fold, talk, write)
            if isinstance(item, str):
                return FoldResult(refused=item), talk
            result = await fold.half.write(item)
            if not result.written:
                return result, talk
        except Exception as e:
            logger.error("[CoachingFold] %s:%s item %d (%s) failed: %s: %s", talk.programme.user_id[:8], talk.programme.slug,
                         write.place, write.kind[:40], type(e).__name__, e, exc_info=True)
            return FoldResult(refused="it failed"), talk
        try:
            held, of_files = await _on_record(self._store, talk.programme, talk.turns, min(talk.days.values()))
            return result, replace(talk, on_record=held, of_files=of_files)
        except Exception as e:      # the write stands; the next item is judged by the records as they were read before
            logger.warning("[CoachingFold] %s:%s records not read again: %s: %s", talk.programme.user_id[:8],
                           talk.programme.slug, type(e).__name__, e)
            return result, talk

    def _item(self, fold: _Fold, talk: FoldTalk, write: FoldWrite) -> Union[FoldItem, str]:
        """The item as the type gets it, or why it is refused before the type is asked (module docstring)."""
        turn = next((t for t in talk.turns if t.number == write.turn), None)
        if turn is None:
            return NO_SUCH_TURN
        answered = write.kind in fold.half.answer_kinds
        if not answered and not turn.typed:
            return NOT_TYPED
        span = find_quote(turn.answer if answered else turn.words, write.quote)
        if isinstance(span, str):
            return span
        programme, day = talk.programme, talk.days[turn.number]
        run = CoachingRun(user_id=programme.user_id, slug=programme.slug, package=fold.project.template, zone=talk.zone,
                          now=fold.moment.now, origin=FOLD_RUN_ORIGIN,
                          modality=Modality.TYPED if turn.typed else Modality.SPOKEN,
                          turn=TurnRef(turn.id, fold.generation, turn.number, 1), turn_text=turn.words if turn.typed else "",
                          actor=FOLD_ACTOR, as_of=turn.at)
        return FoldItem(write, turn, span.text, day, talk, BoundProgramme(run, _observing(self._write, run), talk.facts))

    async def _after_the_plan(self, user_id: str, slug: str, moment: FoldMoment, cutoff: int, days: List[date]) -> None:
        """Logs how many of the records came after a plan run of the same day, which had been made without them."""
        if not days:
            return
        try:
            mark = await self._store.plan_run(user_id, slug)
        except Exception as e:
            logger.warning("[CoachingFold] %s:%s plan run not read: %s: %s", user_id[:8], slug, type(e).__name__, e)
            return
        if mark is None or mark.state != RunState.DONE.value:
            return
        late = days.count(client_day(mark.at, moment.zone, cutoff))
        if late:
            logger.info("[CoachingFold] %s:%s %d record(s) of the fold came after that day's plan run", user_id[:8], slug,
                        late)
