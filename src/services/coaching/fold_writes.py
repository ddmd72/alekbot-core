"""Hook 9, what the fold of a programme's conversation writes to its records (COACHING_PLATFORM_RFC §5.7), and the talk
hook 8 shows the type's half (`domain/coaching/extension/fold.py`).

The fold's answer asks, code decides, one item at a time: those that rest on a turn, those that end a sitting, those that
correct evidence, then the rest, each in the order given:

| Checked here, for every type | Refused when |
|---|---|
| the turn | the number is none of the folded turns |
| the words | they are quoted from the client's own words and it is not known that they were typed (a voice note's transcript, a turn stored before that was kept, a turn nobody wrote) |
| the quote | it does not stand in those words, or in the answer for a kind of `TypeFold.answer_kinds`, exactly once (`quote.py`) |

The type's half then says what the item means and writes it or refuses. Its run is the message's own (`CoachingRun.as_of`):
its instant, its client day, its turn, the client's words, and the actor `role_agent:fold`. So a verdict that comes hours
after the sitting closed lies in that sitting, whose outcome and whose line stay as they were: nothing here judges, opens
or closes one. An item that names what is on record instead (`FoldWrite.record`) goes to the type unchecked, with a run of the
fold's own day, and with the way to end a sitting (`fold_ends.py`). The write either is given takes observations, corrections of evidence (`amend`) and the values the type lets its
fold set (`TypeDescriptor.fold_sets`), and nothing else (`_allowed`): no plan, note, status or place in the programme is written
at a fold, whatever an item asks.

**What the record lacks** (`KeepsGaps`): the gaps are counted before the items and after them, from the records alone, so a
line of the log says what became of each: written, left with a reason, refused, or passed over. The last two are there again at
the next fold, since nothing on record has changed.

Never raises: a refused item, a failed read or a failed write is logged and the rest goes on. The same items may come
again, since a stored fold is applied again after a crash; what stands on record is answered so and not written twice
(`write_service.py`, "A run for an earlier message"). The plan of the next sittings may have been made between the talk
and its fold, without what is written here: how often is logged, and nothing is done about it.

Public interface:
    FOLD_ACTOR, FOLD_RUN_ORIGIN
    read_talk(store, programme, facts, moment, cutoff) -> FoldTalk
    gaps_of(half, talk) -> tuple of Gap                                     none for a type that counts none
    FoldWriter(store, registry, read, write, folds, ends=None)
        .write(user_id, project, moment, writes) -> FoldWritten            the hook (`FoldWritesHook`)
"""
from collections import Counter
from dataclasses import dataclass, replace
from datetime import date
from typing import Any, Awaitable, Callable, Dict, Iterable, List, Mapping, Optional, Tuple, Union

from ...domain.coaching.bound_programme import BoundProgramme
from ...domain.coaching.client_day import client_day
from ...domain.coaching.envelope import ROLE_AGENT_PREFIX, TurnRef
from ...domain.coaching.extension.fold import FoldItem, FoldResult, FoldTalk, Gap, KeepsGaps, TypeFold
from ...domain.coaching.extension.services import ProgrammeRef
from ...domain.coaching.facts import Facts
from ...domain.coaching.names import Modality
from ...domain.coaching.plan_run import RunState
from ...domain.coaching.projection import in_force
from ...domain.coaching.quote import find_quote
from ...domain.coaching.records import EvidenceRecord
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching.run import CoachingRun
from ...domain.coaching.write_call import Op, WriteAnswer
from ...domain.coaching_hooks import FoldMoment, FoldTurn, FoldWrite, FoldWritten
from ...domain.project import Project
from ...ports.coaching_store_port import CoachingStorePort
from ...utils.logger import logger
from .fold_ends import FoldEnds
from .programme_reader import ReadProgramme

FOLD_ACTOR = f"{ROLE_AGENT_PREFIX}fold"
FOLD_RUN_ORIGIN = "background:project_fold"
OBSERVES_ONLY = "the fold writes observations, corrections of them, and the values its type lets it set"
NO_SUCH_TURN = "no turn of this fold has that number"
NO_ENDS = "nothing ends a sitting here"
NOT_TYPED = "the client's words of that turn are not known to have been typed"
KernelWrite = Callable[[CoachingRun, Mapping[str, Any]], Awaitable[WriteAnswer]]


def _beside(talk: FoldTalk, evidence: Tuple[EvidenceRecord, ...], replaced: Mapping[str, Tuple[str, ...]]) -> FoldTalk:
    """`talk` with `evidence` as all there is, what each of its turns has on record, and what of its days quotes a file."""
    numbers = {turn.id: turn.number for turn in talk.turns if turn.id}
    found: Dict[int, List[EvidenceRecord]] = {}
    of_days = [r for r in evidence if r.envelope.on >= min(talk.days.values())] if talk.days else []
    for record in of_days:
        turn = record.envelope.turn
        if turn is not None and turn.id in numbers:
            found.setdefault(numbers[turn.id], []).append(record)
    return replace(talk, evidence=evidence, replaced=replaced, on_record={number: tuple(records) for number, records in found.items()},
                   of_files=tuple(r for r in of_days if r.source.file))


async def _read_again(store: CoachingStorePort, talk: FoldTalk, since: date) -> FoldTalk:
    """`talk` with its evidence of `since` and later read anew."""
    late = (await store.evidence_since(talk.programme.user_id, talk.programme.slug, since, every=True)).records
    replaced: Dict[str, Tuple[str, ...]] = dict(talk.replaced)
    for old in {e.supersedes for e in late if e.supersedes}:         # a correction keeps the day of what it corrects
        replaced[old] = tuple(e.envelope.id for e in late if e.supersedes == old)
    return _beside(talk, (*(e for e in talk.evidence if e.envelope.on < since), *in_force(late)), replaced)


async def read_talk(store: CoachingStorePort, programme: ProgrammeRef, facts: Facts, moment: FoldMoment,
                    cutoff: int) -> FoldTalk:
    """The folded talk beside the records (`FoldTalk`); a failed read raises."""
    days = {turn.number: client_day(turn.at, moment.zone, cutoff) for turn in moment.turns}
    since = client_day(moment.since, moment.zone, cutoff) if moment.since is not None else None
    talk = FoldTalk(programme, facts, moment.zone, moment.turns, days, since_day=since, quiet=moment.quiet)
    return await _read_again(store, talk, date.min)


async def gaps_of(half: TypeFold, talk: FoldTalk) -> Tuple[Gap, ...]:
    return await half.gaps(talk) if isinstance(half, KeepsGaps) else ()


def by_kind(gaps: Iterable[Gap]) -> str:
    """"3 (mistake 2, label 1)", for the log."""
    counted = Counter(gap.kind for gap in gaps)
    return f"{sum(counted.values())}" + (f" ({', '.join(f'{k} {n}' for k, n in sorted(counted.items()))})" if counted else "")


def _allowed(write: KernelWrite, run: CoachingRun,
             sets: Tuple[str, ...]) -> Callable[[Mapping[str, Any]], Awaitable[WriteAnswer]]:
    """The coaching tool's write bound to `run`, for what a fold may write (module docstring)."""

    def fits(record: Any) -> bool:
        op = record.get("op") if isinstance(record, Mapping) else None
        return op in (Op.OBSERVE.value, Op.AMEND.value) or (
            op in (Op.SET.value, Op.ADD.value) and record.get("attribute") in sets)

    async def write_it(args: Mapping[str, Any]) -> WriteAnswer:
        records = args.get("records")
        if not isinstance(records, list) or not records or not all(map(fits, records)):
            return WriteAnswer(OBSERVES_ONLY, failed=True, refused=1)
        return await write(run, args)

    return write_it


@dataclass(frozen=True)
class _Fold:
    """One fold's items being written: the type's half, the project, the moment, the folded generation, the client day of
    the fold and the attributes it may set."""

    half: TypeFold
    project: Project
    moment: FoldMoment
    generation: int
    day: date
    sets: Tuple[str, ...]


class FoldWriter:
    def __init__(self, store: CoachingStorePort, registry: CoachingRegistry, read: ReadProgramme, write: KernelWrite,
                 folds: Mapping[str, TypeFold], ends: Optional[FoldEnds] = None) -> None:
        self._store = store
        self._registry = registry
        self._read = read
        self._write = write
        self._folds = folds
        self._ends = ends

    async def write(self, user_id: str, project: Project, moment: FoldMoment,
                    writes: Tuple[FoldWrite, ...]) -> FoldWritten:
        package, half = project.template, self._folds.get(project.template)
        if not writes or half is None or not self._registry.is_coaching(package):
            return FoldWritten()
        entry = self._registry.entry(package)
        cutoff = entry.switches.day_cutoff_hour
        today = client_day(moment.now, moment.zone, cutoff)
        try:
            root = await self._store.read_root(user_id, project.slug)
            if root is None:
                return FoldWritten(refused=len(writes))
            read = await self._read(user_id, project.slug, package, today, root.start_on, state=True)
            talk = await read_talk(self._store, ProgrammeRef(user_id, project.slug), read.facts, moment, cutoff)
        except Exception as e:
            logger.error("[CoachingFold] %s:%s records not read, %d item(s) of the fold not written: %s: %s", user_id[:8],
                         project.slug, len(writes), type(e).__name__, e, exc_info=True)
            return FoldWritten(refused=len(writes), broken=len(writes))
        fold = _Fold(half, project, moment, project.session.generation, today, entry.descriptor.fold_sets)
        lacking = await self._gaps(fold, talk)
        results: List[Tuple[FoldWrite, FoldResult]] = []
        written = already = refused = broken = 0
        days: List[date] = []
        sittings = {s.envelope.id for s in talk.facts.recent_sittings} | {
            s.envelope.id for s in (talk.facts.standing.sittings if talk.facts.standing is not None else ())}
        pieces = {*(e.envelope.id for e in talk.evidence), *talk.replaced}
        # a stable order: what rests on a turn, then what ends a sitting, which is judged by the first, then what corrects a
        # piece of evidence, then the rest, a value that cites the corrected ones among it
        for item in sorted(writes, key=lambda w: 0 if not w.record else 1 if w.record in sittings else 2 if w.record in pieces else 3):
            result, talk = await self._one(fold, talk, item)
            results.append((item, result))
            if result.written:
                written += 1
                days.extend([talk.days[item.turn]] if not item.record else [])
            elif result.already:
                already += 1
            else:
                refused += 1
                broken += result.broken
                logger.info("[CoachingFold] %s:%s item %d (%s, %s) not written: %s", user_id[:8], project.slug,
                            item.place, item.kind[:40], item.record[:60] or f"turn {item.turn}", result.refused or "refused")
        if lacking:
            self._tell(fold, talk, lacking, await self._gaps(fold, talk), results)
        await self._after_the_plan(user_id, project.slug, moment, cutoff, days)
        return FoldWritten(written, already, refused, broken)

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
            return FoldResult(refused="it failed", broken=True), talk
        since = (next((e.envelope.on for e in talk.evidence if e.envelope.id == write.record), None) if write.record
                 else min(talk.days.values()))
        if since is None:           # a value: the evidence is as it was
            return result, talk
        try:
            return result, await _read_again(self._store, talk, since)
        except Exception as e:      # the write stands; the next item is judged by the records as they were read before
            logger.warning("[CoachingFold] %s:%s records not read again: %s: %s", talk.programme.user_id[:8],
                           talk.programme.slug, type(e).__name__, e)
            return result, talk

    async def _gaps(self, fold: _Fold, talk: FoldTalk) -> Tuple[Gap, ...]:
        try:
            return await gaps_of(fold.half, talk)
        except Exception as e:      # they are counted for the log alone
            logger.warning("[CoachingFold] %s:%s gaps not counted: %s: %s", talk.programme.user_id[:8], talk.programme.slug,
                           type(e).__name__, e)
            return ()

    @staticmethod
    def _tell(fold: _Fold, talk: FoldTalk, asked: Tuple[Gap, ...], after: Tuple[Gap, ...],
              results: List[Tuple[FoldWrite, FoldResult]]) -> None:
        """One line of what became of the gaps the fold was asked about (module docstring), and the ids of the open ones."""
        still = {gap.id for gap in after}
        became: Dict[str, List[Gap]] = {"written": [], "left": [], "refused": [], "skipped": []}
        for gap in asked:
            named = [r for w, r in results if w.record == gap.id or gap.about and gap.about in map(str, w.fields.values())]
            if gap.id in still and not any(r.filled for r in named):
                became["refused" if any(r.refused for r in named) else "skipped"].append(gap)
            else:
                became["left" if any(r.left for r in named) else "written"].append(gap)
        passed = [gap.id for gap in (*became["refused"], *became["skipped"])]
        logger.info("[CoachingFold] %s:%s gaps asked=%s %s%s", talk.programme.user_id[:8], talk.programme.slug, by_kind(asked),
                    " ".join(f"{name}={by_kind(gaps)}" for name, gaps in became.items()),
                    f"; asked again at the next fold: {', '.join(passed)}" if passed else "")

    def _item(self, fold: _Fold, talk: FoldTalk, write: FoldWrite) -> Union[FoldItem, str]:
        """The item as the type gets it, or why it is refused before the type is asked (module docstring)."""
        if write.record:
            of_day = CoachingRun(user_id=talk.programme.user_id, slug=talk.programme.slug, package=fold.project.template,
                                 zone=talk.zone, now=fold.moment.now, origin=FOLD_RUN_ORIGIN, actor=FOLD_ACTOR)
            ends = self._ends

            async def end(key: str, closer: str, fields: Mapping[str, Any],
                          text: Optional[Tuple[str, str]] = None) -> FoldResult:
                return await ends.end(of_day, talk, key, closer, fields, text) if ends is not None else FoldResult(refused=NO_ENDS)
            return FoldItem(write, FoldTurn(0, "", fold.moment.now), "", fold.day, talk,
                            BoundProgramme(of_day, _allowed(self._write, of_day, fold.sets), talk.facts), end)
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
        return FoldItem(write, turn, span.text, day, talk, BoundProgramme(run, _allowed(self._write, run, fold.sets), talk.facts))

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
