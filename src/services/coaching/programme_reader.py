"""What a run's summary and the `client/` pages read of one programme (COACHING_PLATFORM_RFC §5.2.5, §5.3.4,
§5.3.7): one bounded read through the store port, into the summary's `SummaryInput`.

What it reads: the projection documents of every attribute (a `keyed: open` attribute's key documents only for the
keys a checklist names), the record-kind exits, the newest evidence per kind, the pointer and the skipped count (one
`read_projection`); the open sittings, and the sittings of the last two weeks (`RECENT_DAYS`, one query: `Facts.recent_sittings`), of which
the client day's are `Facts.sittings`; the pause spans from `pauses`; the type facts
from the type's provider (`TypeServices.facts`, checked by `type_facts_problems`; a failure or a refused answer marks
`type_facts` unread, which renders "not computed"); while a unit is in progress, the unit plan in force (its versions
of that unit) for the next line; while intake is at work, the epochs, for the current one (its beginning is `Facts.epoch_began`), and the log of the beliefs that stand in for its
held evidence (`held_reads.py`); and, for the progress
section, the evidence of the checklists' kinds since the earliest window of a step at work, and one entry of each
attribute its checklist asks for any of (`ChecklistKind.ENTRIES`); while a plan check is in
force (P14) and its checked plan not in force since, its findings (`records_on(plan_finding)` from the check's own
day) and their answer documents, and plan_check's exit computed over them (once the checked plan is in force since
the check, that value is the exit; no log is read, §5.2.5).

**A chat and the day's message read further** (`read(state=True)`), into `Facts.standing` (`domain/coaching/standing.py`), for the strands of
its summary: the sittings from the day of the running unit's first plan, at most the look-back (`LOOKBACK_DAYS`), in the
one sittings query, and beside it the day claims of the last two weeks, which say on which days the message offered the
sitting (`Facts.invited_days`: what a missed day is); that unit's plan versions, which the next line's read brings anyway; and what the type's sections and
its named things need (`strands.state_reads`), each read with its own bound (`page_reads.py`), the evidence that answers
the line at hand back to the day the line was begun. For a type that declares open points (`open_points.py`) the same
queries reach further, and no round trip is added: the plan versions are those of every unit and the programme's own, with the log of `unit` read
beside them; the sittings and the evidence that answers a thing go back to the look-back; and the values that hold the days its taught things are checked on are read beside the last ones. `recent_sittings` stays the last two weeks. No other kind of run
reads any of it. These reads, the type's facts and the check in force run at the same time, and a ledger the type's
facts were made of comes with them, so such a run waits no longer than another while the type gives its ledgers so. A
failed read of the type's is logged and named in `standing.extra.unread`.
Every other read is the pages' own. P13's fixed reader (`EngineReader.facts`) takes over the facts part with the engine's look-back.

Public interface:
    ProgrammeReader(store, registry, services)
    read(user_id, slug, package, day, floor, state=False, line_state=False) -> SummaryInput
    descriptor(package) -> TypeDescriptor, switches(package) -> Switches
    services(package) -> Optional[TypeServices]
"""
import asyncio
from dataclasses import replace
from datetime import date, timedelta
from typing import Any, Awaitable, Dict, FrozenSet, List, Mapping, Optional, Protocol, Tuple

from ...domain.coaching.breaks import PauseSpan, registered_break_kinds, spans_of
from ...domain.coaching.descriptor import TypeDescriptor
from ...domain.coaching.extension.services import ProgrammeRef, TypeServices
from ...domain.coaching.extension.steps import ChecklistKind
from ...domain.coaching.extension.views import PAGE_READ_LIMIT, PageExtra, PageRead, PageSource
from ...domain.coaching.extension.vocabulary import KeyKind
from ...domain.coaching.facts import LOOKBACK_DAYS, RECENT_DAYS, Facts, type_facts_problems
from ...domain.coaching.anchors import Anchor, Anchors, every_entry_path
from ...domain.coaching.names import (BOUND_FOR, FINDING, INTAKE, PAUSES, PLAN_CHECK, PLAN_CHECK_ATTR, UNIT, RecordKind,
                                      SittingStatus)
from ...domain.coaching.open_points import taught_things
from ...domain.coaching.plan_check import CheckState, answered_exit, check_state, milestone_kind
from ...domain.coaching.projection import DocName, ProjectionDoc
from ...domain.coaching.records import DayClaim, EpochRecord, EvidenceRecord, PlanFinding, SittingLine, SittingRecord, ValueRecord
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching.sitting_day import can_invite, missed_days
from ...domain.coaching.standing import PointsRead, Standing
from ...domain.coaching.strands import state_reads
from ...domain.coaching.step_at_work import step_exit, steps_at_work
from ...domain.coaching.held_evidence import held_kinds
from ...domain.coaching.summary import SummaryInput
from ...domain.coaching.switches import Switches
from ...ports.coaching_store_port import CoachingStorePort
from ...utils.logger import logger
from .held_reads import latest_epoch, read_held
from .next_line import UnitLines, unit_lines
from .page_reads import read_state

TYPE_FACTS = "type_facts"


class ReadProgramme(Protocol):
    """`ProgrammeReader.read`, for the parts that are given it alone."""

    def __call__(self, user_id: str, slug: str, package: str, day: date, floor: date,
                 state: bool = False, line_state: bool = False) -> Awaitable[SummaryInput]: ...


class ProgrammeReader:
    def __init__(self, store: CoachingStorePort, registry: CoachingRegistry,
                 services: Optional[Mapping[str, TypeServices]] = None) -> None:
        self._store = store
        self._registry = registry
        self._services = services if services is not None else {}    # the one shared mapping, never a copy

    def descriptor(self, package: str) -> TypeDescriptor:
        return self._registry.entry(package).descriptor

    def switches(self, package: str) -> Switches:
        return self._registry.entry(package).switches

    def services(self, package: str) -> Optional[TypeServices]:
        """The type's own half, whose ledgers a page may read."""
        return self._services.get(package)

    async def read(self, user_id: str, slug: str, package: str, day: date, floor: date,
                   state: bool = False, line_state: bool = False) -> SummaryInput:
        """The programme as of client day `day`; `floor` is the programme's first day (the root's `start_on`), the
        earliest any window reaches. `state`: with the longer read of a chat and of the day's message; `line_state`, with it: what says how
        the things of the next line stand too, for a chat and its page alone. A failed read raises."""
        entry = self._registry.entry(package)
        d = entry.descriptor
        attributes = d.attributes
        keyed = {a.key for a in attributes if a.key_kind is KeyKind.KEYED_OPEN}
        keys: Dict[str, Optional[Tuple[str, ...]]] = {}
        for use in d.steps.uses:
            for item in use.checklist:
                if item.kind is ChecklistKind.ATTRIBUTE and item.name in keyed and item.key:
                    keys[item.name] = tuple(sorted({*(keys.get(item.name) or ()), item.key}))
        read = await self._store.read_projection(user_id, slug, tuple(a.key for a in attributes), keys or None)
        values: Dict[str, List[ValueRecord]] = {}
        for name, doc in read.docs.items():
            values.setdefault(name.attribute, []).extend(doc.values)
        spans = self._spans(values.get(PAUSES, ()), d)
        open_sittings = (await self._store.open_sittings(user_id, slug)).records
        held = {k: tuple(v) for k, v in values.items()}
        unit = await unit_lines(self._store, user_id, slug, Facts(day=day, values=held), read.pointer, always=state,
                                every=state and d.open_points is not None)
        recent_from = day - timedelta(days=RECENT_DAYS)
        since = min(recent_from, max(day - timedelta(days=LOOKBACK_DAYS), min(p.envelope.on for p in unit.versions))
                    ) if state and unit.in_progress and unit.versions else recent_from
        # The open points of a chat are of the units before this one too: their sittings come with the same query.
        wide = min(since, max(floor, day - timedelta(days=LOOKBACK_DAYS))) if state and d.open_points is not None else since
        page, invited = await asyncio.gather(self._store.sittings_since(user_id, slug, wide),
                                             self._invited(user_id, slug, recent_from, state))
        every = tuple(s for s in page.records if s.performed_on <= day)
        window = tuple(s for s in every if s.performed_on >= since)
        recent = tuple(s for s in window if s.performed_on >= recent_from)
        facts = Facts(day=day, values=held, anchors=read.anchors(),
                      latest_evidence=read.latest_evidence, spans=spans,
                      sittings=tuple(s for s in recent if s.performed_on == day), recent_sittings=recent,
                      invited_days=invited)
        if not can_invite(facts, entry.switches.day_daily_message):
            facts = replace(facts, invited_days=None)
        plan_check = read.docs[DocName(PLAN_CHECK_ATTR)]
        if state:       # none of the three reads waits for another, and the client waits for them all
            programme = ProgrammeRef(user_id, slug)
            standing = self._standing(d, entry.switches, facts, unit, window, since, max(floor, recent_from), floor)
            open_line = None if standing.open_sitting is None else (
                standing.fields_of(standing.line) if standing.line is not None else None) or {}
            first = [s.performed_on for s in standing.begun[:1]]
            if d.open_points is not None:       # all but the days their checks fall on
                standing = replace(standing, points=PointsRead(
                    wide, unit.plans, unit.units, every, programmes=unit.programmes, programme=unit.programme))
                first.append(wide)
            reads = state_reads(d, (day - min(first)).days if first else 0, open_line, standing.touched,
                                unit.line[1] if line_state and unit.line is not None else None)
            ledgers = tuple(r for r in reads if r.source is PageSource.LEDGER)
            taught = taught_things(d, replace(facts, standing=standing), unit.line[0] if unit.line is not None else None)
            facts, (check, passed), extra, checks = await asyncio.gather(
                self._with_type_facts(facts, package, day, user_id, slug),
                self._check(user_id, slug, plan_check, d, facts),
                read_state(self._store, self.services(package), programme, tuple(r for r in reads if r not in ledgers),
                           facts, floor),
                self._check_days(programme, d, taught))
            extra = await self._type_ledgers(programme, package, extra, ledgers, facts, floor)
            if standing.points is not None:
                standing = replace(standing, points=replace(standing.points, checks=checks))
            facts = replace(facts, standing=replace(standing, extra=extra))
        else:
            facts = await self._with_type_facts(facts, package, day, user_id, slug)
            check, passed = await self._check(user_id, slug, plan_check, d, facts)
        if check is not None:
            exit_ = answered_exit(check, d, passed)
            if exit_ is not None:
                facts = replace(facts, anchors={**facts.anchors,
                                                every_entry_path(FINDING): Anchors(by_step={PLAN_CHECK: exit_})})
        bound = facts.value(BOUND_FOR)
        at_work = steps_at_work(facts.anchors, facts.latest_evidence.values(),
                                str(bound.fields.get("value")) if bound else None, d)
        epoch = await latest_epoch(self._store, user_id, slug, floor) if INTAKE in at_work else None
        if epoch is not None:
            facts = replace(facts, epoch_began=Anchor(epoch.envelope.id, epoch.envelope.on, epoch.envelope.at))
        evidence = await self._window_evidence(user_id, slug, d, facts, at_work, floor, epoch)
        intake = d.steps.use(INTAKE)
        held = await read_held(self._store, user_id, slug, intake.checklist if intake is not None else (), d, epoch, evidence)
        empty = [name for name in dict.fromkeys(self._wanted(d, at_work, ChecklistKind.ENTRIES))
                 if not (await self._store.values_by_key(user_id, slug, name, 1)).records]
        return SummaryInput(descriptor=d, switches=entry.switches, facts=facts, open_sittings=open_sittings,
                            next_line=unit.line, unit_in_progress=unit.in_progress, epoch=epoch.envelope.id if epoch is not None else None,
                            evidence=evidence, held=held, empty=tuple(empty), skipped=read.skipped, check=check)

    # ------------------------------------------------------------------------- the parts

    @staticmethod
    def _spans(pauses: Any, d: TypeDescriptor) -> Tuple[PauseSpan, ...]:
        return spans_of(pauses, registered_break_kinds(d.vocabulary))

    async def _invited(self, user_id: str, slug: str, since: date, state: bool) -> Optional[FrozenSet[date]]:
        """The days from `since` on whose message offered the sitting; None in a run that shows no missed day."""
        if not state:
            return None
        claims = (await self._store.records_on(user_id, slug, RecordKind.DAY_CLAIM, since)).records
        return frozenset(r.day for r in claims if isinstance(r, DayClaim) and r.invited)

    async def _with_type_facts(self, facts: Facts, package: str, day: date, user_id: str, slug: str) -> Facts:
        services = self.services(package)
        if services is None:
            return facts
        try:
            typed = await services.facts(ProgrammeRef(user_id, slug), facts, day)
        except Exception as e:      # "not computed" in the summary; the kernel's own sections still show
            logger.error("[CoachingRead] %s:%s type facts failed: %s: %s", user_id[:8], slug, type(e).__name__, e)
            return replace(facts, unread_sources=facts.unread_sources + (TYPE_FACTS,))
        problems = type_facts_problems(self.descriptor(package).vocabulary, typed)
        if problems:
            logger.error("[CoachingRead] %s:%s type facts refused: %s", user_id[:8], slug, "; ".join(problems))
            return replace(facts, unread_sources=facts.unread_sources + (TYPE_FACTS,))
        return replace(facts, type_facts=typed)

    @staticmethod
    def _standing(d: TypeDescriptor, switches: Switches, facts: Facts, unit: UnitLines,
                  window: Tuple[SittingRecord, ...], since: date, missed_from: date, start_on: date) -> Standing:
        """What the reads above say of where the programme stands (`standing.py`'s table), but for its `extra`."""
        opened = facts.value(UNIT) if unit.in_progress else None
        name = str(opened.fields.get("id") or "") if opened is not None else ""
        attempt = int(opened.fields.get("attempt") or 1) if opened is not None else 0
        open_now = next((s for s in reversed(window) if s.status is SittingStatus.OPEN), None)
        line = SittingLine(unit.plan.envelope.id, unit.plan.version, name, attempt, unit.line[0]
                           ) if unit.plan is not None and unit.line is not None else None
        if open_now is not None:
            line = open_now.line if isinstance(open_now.line, SittingLine) else None
        box = next((b.id for b in d.boxes if b.makes_sittings), "")
        standing = Standing(
            since=since, sittings=window, unit=name, attempt=attempt, plan=unit.plan, versions=unit.versions, line=line,
            missed=missed_days(replace(facts, sittings=facts.recent_sittings), start_on, missed_from))
        below = switches.return_line_only_below
        return replace(standing, begun=standing.begun_in(box, facts.day, below), line_only_below=below)

    async def _check_days(self, programme: ProgrammeRef, d: TypeDescriptor,
                          things: Tuple[str, ...]) -> Optional[Tuple[ValueRecord, ...]]:
        """The values that may hold the day one of `things` is checked on; None when the read failed."""
        declared = d.open_points
        keys = tuple(dict.fromkeys(k for t in things for k in declared.check_keys(t))
                     ) if declared is not None and declared.checks else ()
        if declared is None or not keys:
            return ()
        try:
            return (await self._store.values_of(programme.user_id, programme.slug, declared.checks, keys)).records
        except Exception as e:      # the points are then said to be not computed; the rest of the summary still shows
            logger.error("[CoachingRead] %s:%s the check days of the open points not read: %s: %s",
                         programme.user_id[:8], programme.slug, type(e).__name__, e, exc_info=True)
            return None

    async def _type_ledgers(self, programme: ProgrammeRef, package: str, extra: PageExtra, asked: Tuple[PageRead, ...],
                            facts: Facts, floor: date) -> PageExtra:
        """`extra` with the ledgers `asked` for: those the type's facts were made of came with them
        (`TypeFacts.ledgers`), and only another is read."""
        given = facts.type_facts.ledgers
        rest = tuple(r for r in asked if r.name not in given)
        read = await read_state(self._store, self.services(package), programme, rest, facts, floor) if rest else PageExtra()
        held = {r.name: given[r.name] for r in asked if r.name in given}
        return replace(extra, ledgers={**read.ledgers, **{n: rows[:PAGE_READ_LIMIT] for n, rows in held.items()}},
                       cut=(*extra.cut, *read.cut, *(n for n, rows in held.items() if len(rows) > PAGE_READ_LIMIT)),
                       unread=(*extra.unread, *read.unread))

    async def _check(self, user_id: str, slug: str, doc: ProjectionDoc, d: TypeDescriptor,
                     facts: Facts) -> Tuple[Optional[CheckState], Optional[ValueRecord]]:
        """The plan check in force with its findings and their answers (None while no check was written), and the
        value in force that passed it. The reader's rule (`plan_check`'s table): the checked plan in force since the
        check passed it; otherwise its findings and their answers give the exit. No log is read (§5.2.5)."""
        bare = check_state(doc)         # an absent document is empty
        if bare.value is None or bare.since is None:
            return None, None
        kind = milestone_kind(d, bare.milestone)
        in_force = facts.value(kind) if kind else None
        if (in_force is not None and in_force.fields.get("plan") == bare.plan
                and (in_force.envelope.on, in_force.envelope.at) > bare.since):
            return bare, in_force
        page = await self._store.records_on(user_id, slug, RecordKind.PLAN_FINDING, bare.since[0])
        findings = tuple(f for f in page.records if isinstance(f, PlanFinding)
                         and f.plan == bare.plan and f.version == bare.version)
        if not findings:
            return bare, None
        ids = tuple(f.envelope.id for f in findings)
        answers = await self._store.read_projection(user_id, slug, (FINDING,), {FINDING: ids})
        return check_state(doc, findings, [answers.docs[DocName(FINDING, i)] for i in ids
                                           if DocName(FINDING, i) in answers.docs]), None

    @staticmethod
    def _wanted(d: TypeDescriptor, steps: Tuple[str, ...], kind: ChecklistKind) -> List[str]:
        """What the checklists of `steps` ask for of `kind`, by name."""
        return [i.name for use in map(d.steps.use, steps) for i in (use.checklist if use else ()) if i.kind is kind]

    async def _window_evidence(self, user_id: str, slug: str, d: TypeDescriptor, facts: Facts,
                               at_work: Tuple[str, ...], floor: date,
                               epoch: Optional[EpochRecord]) -> Tuple[EvidenceRecord, ...]:
        """An intake's window is its epoch: its stay is written as its exit is (`bound_for`), so that write opens none."""
        kinds: List[str] = []
        since = None
        for step in at_work:
            use = d.steps.use(step)
            wanted = [*self._wanted(d, (step,), ChecklistKind.EVIDENCE), *held_kinds(use.checklist if use is not None else (), d)]
            if not wanted:
                continue
            kinds.extend(k for k in wanted if k not in kinds)
            exit_ = step_exit(facts.anchors, step, d)
            day = exit_.on if exit_ is not None else floor
            day = min(day, epoch.envelope.on) if step == INTAKE and epoch is not None else day
            since = day if since is None or day < since else since
        if not kinds or since is None:
            return ()
        return (await self._store.evidence_since(user_id, slug, since, tuple(kinds))).records
