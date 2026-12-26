"""The kernel's sittings over the store (COACHING_PLATFORM_RFC §5.3.2): the sitting interface a type's openers call,
and `settle`, which closes the ended days. What each call does to the open sitting, the pointer and the line is the
table of `domain/coaching/sittings.py`; this service reads what the decision needs and writes what it answers.

- **open** closes a sitting of the box left open from an earlier client day by that day's end first, then decides and
  writes in one transaction over the open sittings, the day's sittings, the breaks and the pointer, so two openers at
  once make one sitting: the second is answered with the first one's. A line whose plan, version or attempt is not the
  pointer's is refused, since a sitting of it could move nothing and the client would be taught the line again; the
  refusal names the line to send. A line its plan does not hold is refused too, with the lines it holds: the plan's
  version is read before the transaction, since a saved one never changes. With no pointer to compare with, or no plan
  found, nothing is refused. A report of a day with no record may be of an older plan, since it tells what was run
  then; it is held to its own plan's lines, and in the pointer's plan to that plan's version, attempt and unit.
- **a plan** (`sitting_plan.py`): an opening through a box that declares one brings the sitting's plan and is refused
  without it, unless its origin is one whose sittings code opens. The ids its parts name are held to what the unit's plan
  versions name (read before the transaction), the entries of the client's goals, situations, events and requests (read in it) and
  what the type vouches for. An opening that feeds the open sitting leaves the plan that stands alone; when that sitting has none
  (code opened it), the plan sent becomes its plan, as `change_plan` would take it, but only with that sitting's own
  line: a plan for another line is refused, naming the line that is open. A report asks for none.
- **close** and an amendment read the evidence, the plan version and the earlier sittings
  (`sitting_read.py`), then judge the stored record inside `sitting_conditional`, one transaction on the sitting's key
  and the pointer: a close never overwrites a close, and the pointer is compared where it is moved.
- **report** (a client day told of later) amends that day's latest record of the box, closes it when it is still open,
  or, when the day has none, writes one already closed, in one transaction with its sequence number and the pointer's
  move, so no run ever sees it open.
- **settle** closes every sitting left open from a client day that ended (`day_end`), then replays the type's
  after-write mirrors (§5.5.8). A failed close is logged and the next is tried; it never raises past a failed read.
  Hook 1 runs it at every run start (`kernel_hooks.py`).
- **standing** and **look** write nothing: the pointer with the breaks and `bound_for` in one transaction, the plan's
  versions of the unit and the box's sittings of the last weeks (`RECENT_DAYS`); and what an open sitting is judged over.
- **feed** merges record fields onto the open record in one transaction on its key; it judges nothing. **change_plan**
  puts a change under its plan the same way.

- **heard** counts the client's message of the run on the sittings open on its day, before the run reads its record: one
  query while none is open, and a transaction for each that is. The message that opens a sitting is counted by the opening.
- **keep_state** puts what the coach said of the plan's parts at a run's end on the sitting it is of, closed or not
  (`sitting_state.py`; the review of a call changes none that is closed): the day's sittings are read once, then the record is changed in one transaction on its key. It
  judges nothing and moves nothing; when nothing is due and nothing said, that one read is all.

A refusal is an answer, a sentence the type's tool passes on; a failed read or write raises, logged.

Public interface:
    SittingService(store, registry, replay, clock)
    open(run, box, origin, line, performed_on, plan=None, known=()), close(run, box, closer, record_fields, still=None),
    report(run, box, closer, performed_on, record_fields, why, origin, line, of_line=False)
        -> SittingAnswer | str
    settle(run) -> the sittings closed
    standing(run, box) -> SittingStanding, look(run, record) -> SittingView, feed(run, box, add) -> SittingAnswer | str
    change_plan(run, box, change, known=()) -> SittingAnswer | str
    heard(run) -> None
    keep_state(run, value, own_message) -> StateStep
"""
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Collection, List, Mapping, Optional, Tuple, Union

from ...domain.coaching.breaks import registered_break_kinds, spans_of
from ...domain.coaching.envelope import FORM_VERSION, Envelope
from ...domain.coaching.extension.boxes import Box, SittingView
from ...domain.coaching.extension.vocabulary import field_problems
from ...domain.coaching.facts import RECENT_DAYS
from ...domain.coaching.merge import merge_fields
from ...domain.coaching.ids import sitting_day
from ...domain.coaching.line_rule import owed_at_first
from ...domain.coaching.line_versions import same_line
from ...domain.coaching.nameable import ENTRY_LISTS, nameable
from ...domain.coaching.plan_run_texts import NO_SITTING_IN_A_PLAN_RUN
from ...domain.coaching.names import (BOUND_FOR, FALLBACK, PAUSES, SITTING,
                                      TRIAL_LINE, UNIT, Actor, Flag, KernelCloser, PlanKind, RecordKind, SittingStatus)
from ...domain.coaching.projection import DocName
from ...domain.coaching.records import Amendment, PlanRecord, SittingLine, SittingRecord
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching.run import CoachingRun
from ...domain.coaching.sitting_interface import Added, SittingAnswer, SittingStanding
from ...domain.coaching.sitting_plan import changed_plan, first_plan
from ...domain.coaching.sitting_state import StateOutcome, StateStep, next_state, stated_sitting
from ...domain.coaching.sittings import (Act, Amend, Feed, Judged, SittingRead, advance, amended, closed, heard, late_report,
                                         line_problem, look, next_line_problem, open_decision)
from ...domain.coaching.status import ProgrammeStatus, programme_status
from ...domain.coaching.store_calls import (CommitNames, CommitReads, CommitWrites, PointerMark, SittingChange)
from ...domain.coaching.write_rules import line_ids, line_unit
from ...ports.coaching_store_port import CoachingStorePort
from ...utils.logger import logger
from .sitting_read import plan_of, read_sittings, read_versions

Replay = Callable[[str, str, str], Awaitable[None]]
Line = Union[SittingLine, str]
Alter = Callable[[SittingRecord], Union[SittingRecord, str]]
Judge = Callable[[SittingRecord], Union[Judged, Tuple[str, ...]]]

NO_BOX = "there is no box {box!r}"
NO_SITTINGS = "the box {box!r} makes no sittings"
ORIGIN_REFUSED = "the box {box!r} opens from {known}, not from {origin!r}"
CLOSER_REFUSED = "a sitting of the box {box!r} is closed by {known}, not by {closer!r}"
LINE_REFUSED = "a sitting runs a line of a unit plan, or the trial"
LINE_REPLACED = ("the line {line} (plan {plan}, version {version}, attempt {attempt}) is not of the unit plan in force, so a "
                 "sitting of it would move nothing; send {now}, with its plan {now_plan}, version {now_version}, attempt "
                 "{now_attempt}")
NEXT_LINE = "{line}, the next line of the plan in force"
NO_LINE_LEFT = "a line of the plan in force to run again (none of its lines is left to run)"
DAY_AHEAD = "{day} has not come yet; a sitting is of today or of a day before it"
KEEPS_NO_PLAN = "a sitting of the box {box!r} keeps no plan; send the call without one"
OTHER_LINE = ("the {word} open now is on {held}, not on {sent}, so this plan is not taken. To plan the one that is open, send a "
              "plan for its line, with this call or a later one while it is open; to run another line, close it first")
NO_SUCH_SITTING = "the box {box!r} has no sitting {key!r}"
NONE_OPEN = "no sitting of the box {box!r} is open"
MOVED = "the sitting {key} changed while this was written; read it again and send what is still missing"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _line_name(line: Line) -> str:
    return f"{line.line} (version {line.version} of the plan)" if isinstance(line, SittingLine) else f"the {line}"


def _one_line(a: Line, b: Line, versions: Tuple[PlanRecord, ...]) -> bool:
    """Whether both name one line; over two versions of a plan by its words (`line_versions.py`)."""
    return same_line(a, b, versions) if isinstance(a, SittingLine) and isinstance(b, SittingLine) else a == b


_ENTRIES = tuple(DocName(name) for name in ENTRY_LISTS)      # `PAUSES` among them


def _known(spec: Box, versions: Tuple[PlanRecord, ...], entries: CommitReads,
           vouched: Collection[str]) -> Tuple[str, ...]:
    return nameable(spec, versions, lambda name: entries.doc(DocName(name)).values, vouched)


def _replaced(line: Line, pointer: Optional[PointerMark]) -> str:
    """Why `line` may not be opened: it is not of the plan, version and attempt the pointer stands in, or names a unit
    that plan is not of. Empty when it is, for the trial, and with no pointer to compare with."""
    if not isinstance(line, SittingLine) or pointer is None or (
            (line.plan, line.version, line.attempt) == (pointer.plan, pointer.version, pointer.attempt)
            and (pointer.line is None or line_unit(pointer.line) == line.unit)):
        return ""
    now = NEXT_LINE.format(line=pointer.line) if pointer.line else NO_LINE_LEFT
    return LINE_REPLACED.format(line=line.line, plan=line.plan, version=line.version, attempt=line.attempt, now=now,
                                now_plan=pointer.plan, now_version=pointer.version, now_attempt=pointer.attempt)


class SittingService:
    def __init__(self, store: CoachingStorePort, registry: CoachingRegistry, replay: Replay,
                 clock: Callable[[], datetime] = _utc_now) -> None:
        self._store = store
        self._registry = registry
        self._replay = replay
        self._clock = clock

    # ------------------------------------------------------------------------- the interface

    async def open(self, run: CoachingRun, box: str, origin: str, line: Line,
                   performed_on: date, plan: Optional[Mapping[str, Any]] = None,
                   known: Collection[str] = (),
                   record: Optional[Mapping[str, Any]] = None) -> Union[SittingAnswer, str]:
        spec = self._box(run, box)
        if isinstance(spec, str):
            return spec
        if run.planning:
            return NO_SITTING_IN_A_PLAN_RUN
        problem = self._opening_problem(run, spec, origin, line, performed_on) or (
            KEEPS_NO_PLAN.format(box=box) if plan and spec.plan is None else "") or (
            "; ".join(field_problems(spec.record_fields, record or {})))
        if problem:
            return problem
        await self._end_days(run, performed_on, (spec,))
        kinds = registered_break_kinds(self._registry.entry(run.package).descriptor.vocabulary)
        versions = await read_versions(self._store, run.user_id, run.slug, line)
        of_line = plan_of(line, versions)
        planned = spec.plan if plan or (spec.plan is not None and origin not in spec.plan.unplanned) else None
        at = self._clock()
        read: List[CommitReads] = []

        def apply(reads: CommitReads) -> CommitWrites:
            read.append(reads)
            spans = spans_of(reads.doc(DocName(PAUSES)).values, kinds)
            there = {s.envelope.id: s for s in reads.open_sittings + reads.day_sittings}
            decision = open_decision(tuple(there.values()), box, performed_on,
                                     programme_status(spans, performed_on) is ProgrammeStatus.ACTIVE)
            if isinstance(decision, str):
                return CommitWrites(answer=decision)
            if isinstance(decision, Feed):
                return CommitWrites(answer=SittingAnswer(there[decision.key]))
            refused = _replaced(line, reads.pointer) or line_problem(line, of_line)
            if refused:
                return CommitWrites(answer=refused)
            meant = None if planned is None else first_plan(plan, _known(spec, versions, reads, known), at, run.turn,
                                                            planned.word, planned.turns)
            if isinstance(meant, str):
                return CommitWrites(answer=meant)
            new = self._new(run, spec, decision.key, decision.seq, line, origin, performed_on, at)
            new = replace(new, record=merge_fields(new.record, record or {}),
                          plan=meant, messages=1 if run.turn is not None else None,
                          last_message=run.turn.id if run.turn is not None else "")
            return CommitWrites(sittings=(new,), answer=SittingAnswer(new, opened=True))

        names = CommitNames(docs=_ENTRIES if planned else (DocName(PAUSES),), open_sittings=True, pointer=True,
                            sittings_on=performed_on)
        answer = await self._commit(run, f"{box} of {performed_on}", names, apply)
        if plan and spec.plan is not None and isinstance(answer, SittingAnswer) and answer.record.plan is None:
            if not _one_line(answer.record.line, line, versions):
                return OTHER_LINE.format(word=spec.plan.word, held=_line_name(answer.record.line), sent=_line_name(line))
            return await self._plan_put(run, spec, answer.record, plan, read[-1], known, onto_a_plan=False)
        return answer

    async def close(self, run: CoachingRun, box: str, closer: str,
                    record_fields: Mapping[str, Any],
                    still: Optional[Callable[[SittingRecord], bool]] = None) -> Union[SittingAnswer, str]:
        spec = self._box(run, box)
        if isinstance(spec, str):
            return spec
        problem = self._report_problem(spec, closer, record_fields)
        if problem:
            return problem
        open_now = (await self._store.open_sittings(run.user_id, run.slug)).records
        record = next((s for s in open_now if s.box == box), None)
        if record is None:
            return NONE_OPEN.format(box=box)
        return await self._close(run, spec, record, self._act(run, closer, record_fields), still)

    async def report(self, run: CoachingRun, box: str, closer: str, performed_on: date,
                     record_fields: Mapping[str, Any], why: str, origin: str, line: Line,
                     of_line: bool = False) -> Union[SittingAnswer, str]:
        spec = self._box(run, box)
        if isinstance(spec, str):
            return spec
        problem = self._report_problem(spec, closer, record_fields) or self._opening_problem(
            run, spec, origin, line, performed_on)
        if problem:
            return problem
        since = (await self._store.sittings_since(run.user_id, run.slug, performed_on)).records
        named = line if of_line else None
        landing = late_report(since, box, performed_on, named)
        act = self._act(run, closer, record_fields)
        if not isinstance(landing, Amend):
            return await self._late(run, spec, line, origin, performed_on, act, named)
        stored = next(s for s in since if s.envelope.id == landing.key)
        if stored.status is SittingStatus.OPEN:
            return await self._close(run, spec, stored, act)
        return await self._amend(run, spec, stored, act, why)

    async def amend(self, run: CoachingRun, box: str, key: str, record_fields: Added, why: str) -> Union[SittingAnswer, str]:
        spec = self._box(run, box)
        if isinstance(spec, str):
            return spec
        problem = "" if callable(record_fields) else "; ".join(field_problems(spec.record_fields, record_fields))
        if problem:
            return problem
        await self._end_days(run, self._today(run), (spec,))
        day = sitting_day(key)
        since = (await self._store.sittings_since(run.user_id, run.slug, day)).records if day is not None else ()
        stored = next((s for s in since if s.envelope.id == key and s.box == box), None)
        if stored is None:
            return NO_SUCH_SITTING.format(box=box, key=key)
        fields = record_fields(stored.record) if callable(record_fields) else record_fields
        problem = "; ".join(field_problems(spec.record_fields, fields))
        if problem:
            return problem
        act = Act(None, self._clock(), run.turn.id if run.turn is not None else "", dict(fields))
        return await self._amend(run, spec, stored, act, why)

    async def settle(self, run: CoachingRun) -> Tuple[SittingRecord, ...]:
        done = await self._end_days(run, self._today(run), self._registry.entry(run.package).descriptor.boxes)
        await self._replay(run.user_id, run.slug, run.package)
        return done

    async def standing(self, run: CoachingRun, box: str) -> SittingStanding:
        today = self._today(run)
        docs = (DocName(PAUSES), DocName(BOUND_FOR), DocName(UNIT))
        reads: CommitReads = (await self._store.commit(         # one reading of the four; nothing is written
            run.user_id, run.slug, CommitNames(docs=docs, pointer=True), lambda found: CommitWrites(answer=found))).answer
        spans = spans_of(reads.doc(docs[0]).values,
                         registered_break_kinds(self._registry.entry(run.package).descriptor.vocabulary))
        bound, unit, pointer = reads.doc(docs[1]).value(), reads.doc(docs[2]).value(), reads.pointer
        plan: Optional[PlanRecord] = None
        if pointer is not None and unit is not None:
            versions = (await self._store.plans(run.user_id, run.slug, PlanKind.UNIT_PLAN,
                                                str(unit.fields.get("id")))).records
            plan = next((p for p in versions if p.envelope.id == pointer.plan), None)
        since = (await self._store.sittings_since(run.user_id, run.slug, today - timedelta(days=RECENT_DAYS))).records
        return SittingStanding(
            today=today, status=programme_status(spans, today).value,
            bound_for=str(bound.fields.get("value") or "") if bound is not None else "",
            sittings=tuple(sorted((s for s in since if s.box == box), key=lambda s: (s.performed_on, s.seq))),
            pointer=pointer, lines=line_ids(plan.for_, plan.outline) if plan is not None else (),
            outline=plan.outline if plan is not None else (),
            plan_day=plan.envelope.on if plan is not None else None)

    async def look(self, run: CoachingRun, record: SittingRecord) -> SittingView:
        spec = next(b for b in self._registry.entry(run.package).descriptor.boxes if b.id == record.box)
        return look(record, spec, self._clock(), await self._read(run, record))

    async def feed(self, run: CoachingRun, box: str,
                   add: Callable[[Mapping[str, Any]], Mapping[str, Any]]) -> Union[SittingAnswer, str]:
        spec = self._box(run, box)
        if isinstance(spec, str):
            return spec
        record = await self._open_today(run, box)
        if record is None:
            return NONE_OPEN.format(box=box)

        def fed(held: SittingRecord) -> Union[SittingRecord, str]:
            fields = add(held.record)
            return "; ".join(field_problems(spec.record_fields, fields)) or replace(
                held, record=merge_fields(held.record, fields))

        return await self._while_open(run, record, fed)

    async def change_plan(self, run: CoachingRun, box: str, change: Mapping[str, Any],
                          known: Collection[str] = ()) -> Union[SittingAnswer, str]:
        spec = self._box(run, box)
        if isinstance(spec, str):
            return spec
        if spec.plan is None:
            return KEEPS_NO_PLAN.format(box=box)
        record = await self._open_today(run, box)
        if record is None:
            return NONE_OPEN.format(box=box)
        return await self._plan_put(run, spec, record, change, await self._entries(run), known)

    async def nameable(self, run: CoachingRun, box: str, line: Line, known: Collection[str] = ()) -> Tuple[str, ...]:
        spec = next(b for b in self._registry.entry(run.package).descriptor.boxes if b.id == box)
        return _known(spec, await read_versions(self._store, run.user_id, run.slug, line), await self._entries(run), known)

    async def _entries(self, run: CoachingRun) -> CommitReads:
        found: CommitReads = (await self._store.commit(
            run.user_id, run.slug, CommitNames(docs=_ENTRIES), lambda reads: CommitWrites(answer=reads))).answer
        return found

    async def heard(self, run: CoachingRun) -> None:
        """The client's own message, which `run` answers, counted on what is open on its day. The caller logs what it raises."""
        turn, today = run.turn.id if run.turn is not None else "", self._today(run)
        for record in (await self._store.open_sittings(run.user_id, run.slug)).records if turn else ():
            if record.performed_on == today and heard(record, turn) is not record:
                await self._while_open(run, record, lambda held: heard(held, turn))

    async def keep_state(self, run: CoachingRun, value: Optional[str], own_message: bool) -> StateStep:
        """What the reply of `run` said of the plan's parts (None: its answer had no key), on the sitting it is of;
        `own_message`: the run answered the client, so a state is due only from a sitting it met, planned or closed. Any
        other run leaves a sitting that it did not close itself as it was. The caller logs what it raises."""
        day, at = self._today(run), self._clock()
        turn = run.turn.id if run.turn is not None else ""
        nothing = StateStep(StateOutcome.NOT_DUE)
        for _ in range(2):                          # a close between the read and the write is met once at most
            held = (await self._store.sittings_since(run.user_id, run.slug, day)).records
            due = stated_sitting(held, day, run.now if own_message else None, turn)
            record = due or stated_sitting(held, day)
            if record is None:
                return nothing

            def said(stored: Optional[SittingRecord], owed: bool = due is not None) -> StateStep:
                if stored is None or stored.plan is None:
                    return nothing
                if not own_message and stored.status is SittingStatus.CLOSED and not (turn and stored.closed_turn == turn):
                    return nothing
                step = next_state(stored.plan, stored.state, value, at, run.now)
                return step if owed or step.outcome is StateOutcome.KEPT else nothing

            if said(record) is nothing:
                return nothing
            steps: List[StateStep] = []

            def change(stored: Optional[SittingRecord], pointer: Optional[PointerMark]) -> Optional[SittingChange]:
                steps.append(said(stored))
                if stored is None or steps[-1].outcome in (StateOutcome.NOT_DUE, StateOutcome.OVERTAKEN):
                    return None
                return SittingChange(replace(stored, state=steps[-1].state))

            kept = await self._store.sitting_conditional(run.user_id, run.slug, record.envelope.id, record.status, change)
            # A transaction that lost to a close runs again and finds the sitting closed before it asks `change`: the
            # step of its first body was not written, so the sitting is read again.
            if steps and (kept is not None or steps[-1].outcome in (StateOutcome.NOT_DUE, StateOutcome.OVERTAKEN)):
                return steps[-1]
        raise RuntimeError(f"the day's sitting changed twice while its state was kept ({day})")

    async def _plan_put(self, run: CoachingRun, spec: Box, record: SittingRecord, sent: Mapping[str, Any],
                        entries: CommitReads, known: Collection[str],
                        onto_a_plan: bool = True) -> Union[SittingAnswer, str]:
        """The open sitting `record` with `sent` as its plan or as a change of it; without `onto_a_plan` (an opening's) a
        plan another call gave it meanwhile stays."""
        ids = _known(spec, await read_versions(self._store, run.user_id, run.slug, record.line), entries, known)
        at, word = self._clock(), spec.plan.word if spec.plan is not None else ""
        turns = spec.plan is not None and spec.plan.turns

        def changed(held: SittingRecord) -> Union[SittingRecord, str]:
            if held.plan is not None and not onto_a_plan:
                return held
            plan = changed_plan(held.plan, sent, ids, at, run.turn, word, turns)
            return plan if isinstance(plan, str) else replace(held, plan=plan)

        return await self._while_open(run, record, changed)

    async def _open_today(self, run: CoachingRun, box: str) -> Optional[SittingRecord]:
        today = self._today(run)
        open_now = (await self._store.open_sittings(run.user_id, run.slug)).records
        return next((s for s in open_now if s.box == box and s.performed_on == today), None)

    async def _while_open(self, run: CoachingRun, record: SittingRecord, alter: Alter) -> Union[SittingAnswer, str]:
        """The open sitting `record` as `alter` leaves it, in one transaction on its key: it stays open and nothing is
        judged. A sentence of `alter` writes nothing."""
        answer: Union[SittingAnswer, str] = MOVED.format(key=record.envelope.id)

        def change(stored: Optional[SittingRecord], pointer: Optional[PointerMark]) -> Optional[SittingChange]:
            nonlocal answer
            altered = alter(stored or record)
            if isinstance(altered, str):
                answer = altered
                return None
            answer = SittingAnswer(altered)
            return SittingChange(altered)

        moved, key = answer, record.envelope.id
        try:
            written = await self._store.sitting_conditional(run.user_id, run.slug, key, SittingStatus.OPEN, change)
        except Exception as e:
            self._not_written(run, key, e)
            raise
        return answer if written is not None or isinstance(answer, str) else moved

    # ------------------------------------------------------------------------- what is refused before a read

    def _box(self, run: CoachingRun, box: str) -> Union[Box, str]:
        spec = next((b for b in self._registry.entry(run.package).descriptor.boxes if b.id == box), None)
        if spec is None:
            return NO_BOX.format(box=box)
        return spec if spec.rule is not None else NO_SITTINGS.format(box=box)

    def _opening_problem(self, run: CoachingRun, spec: Box, origin: str, line: Line, day: date) -> str:
        if origin not in spec.origins:
            return ORIGIN_REFUSED.format(box=spec.id, known=", ".join(spec.origins) or "nothing", origin=origin)
        if not isinstance(line, SittingLine) and line != TRIAL_LINE:
            return LINE_REFUSED
        return DAY_AHEAD.format(day=day.isoformat()) if day > self._today(run) else ""

    @staticmethod
    def _report_problem(spec: Box, closer: str, record_fields: Mapping[str, Any]) -> str:
        if closer not in spec.closers:
            return CLOSER_REFUSED.format(box=spec.id, known=", ".join(spec.closers) or "code alone", closer=closer)
        return "; ".join(field_problems(spec.record_fields, record_fields))

    # ------------------------------------------------------------------------- the steps

    async def _end_days(self, run: CoachingRun, day: date, of: Tuple[Box, ...]) -> Tuple[SittingRecord, ...]:
        """The sittings of the boxes `of` left open from a client day before `day`, closed by that day's end."""
        boxes = {b.id: b for b in of if b.rule is not None}
        open_now = (await self._store.open_sittings(run.user_id, run.slug)).records
        ended = tuple(s for s in open_now if s.performed_on < day and s.box in boxes)
        if not ended:
            return ()
        entry = self._registry.entry(run.package)
        reads = await read_sittings(self._store, run.user_id, run.slug, entry, ended)
        act = Act(KernelCloser.DAY_END.value, self._clock())
        done: List[SittingRecord] = []
        for record in ended:
            spec, read = boxes[record.box], reads[record.envelope.id]
            try:                # the lambda runs inside this call, so it sees this turn of the loop
                answer = await self._change(run, spec, record, read, lambda s: closed(s, spec, act, read))
            except Exception:
                continue        # logged; the next settle closes it
            if isinstance(answer, SittingAnswer):
                done.append(answer.record)
        return tuple(done)

    async def _close(self, run: CoachingRun, spec: Box, record: SittingRecord,
                     act: Act, still: Optional[Callable[[SittingRecord], bool]] = None) -> Union[SittingAnswer, str]:
        read = await self._read(run, record)
        problem = next_line_problem(act.report, record.line, read)
        if problem:
            return problem

        def judge(stored: SittingRecord) -> Union[Judged, Tuple[str, ...]]:
            if still is not None and not still(stored):
                return (MOVED.format(key=stored.envelope.id),)
            return closed(stored, spec, act, read)
        return await self._change(run, spec, record, read, judge)

    async def _amend(self, run: CoachingRun, spec: Box, record: SittingRecord, act: Act,
                     why: str) -> Union[SittingAnswer, str]:
        read = await self._read(run, record)
        problem = next_line_problem(act.report, record.line, read)
        if problem:
            return problem
        amendment = Amendment(on=self._today(run), at=act.at, actor=Actor(run.actor.partition(":")[0]),
                              record=dict(act.report), why=why, turn=act.turn)
        by_report = Act(None, act.at, act.turn, act.report)
        return await self._change(run, spec, record, read, lambda s: amended(s, spec, amendment, by_report, read))

    async def _late(self, run: CoachingRun, spec: Box, line: Line, origin: str, performed_on: date,
                    act: Act, named: Optional[Line]) -> Union[SittingAnswer, str]:
        """A day's first record (of the line `named`, when the report names it), told of later: written
        closed, with the pointer's move, in one transaction."""
        draft = self._new(run, spec, "", 0, line, origin, performed_on, act.at)
        read = await self._read(run, draft)
        problem = line_problem(line, read.plan) or next_line_problem(act.report, line, read)
        if problem:
            return problem

        def apply(reads: CommitReads) -> CommitWrites:
            landing = late_report(reads.day_sittings, spec.id, performed_on, named)
            if isinstance(landing, Amend):      # another report of the day came first
                return CommitWrites(answer=MOVED.format(key=landing.key))
            pointer = reads.pointer     # an older plan's line may be told of; a line of this plan must be its own
            if isinstance(line, SittingLine) and pointer is not None and line.plan == pointer.plan and (
                    refused := _replaced(line, pointer)):
                return CommitWrites(answer=refused)
            record = self._new(run, spec, landing.key, landing.seq, line, origin, performed_on, act.at)
            judged = closed(record, spec, act, read)
            moved = advance(spec.rule, reads.pointer, judged, None, read.sittings, read.versions)
            return CommitWrites(sittings=(judged.record,), pointer=moved,
                                answer=SittingAnswer(judged.record, True, judged.view, moved))

        names = CommitNames(pointer=True, sittings_on=performed_on)
        return await self._commit(run, f"{spec.id} of {performed_on}", names, apply)

    async def _change(self, run: CoachingRun, spec: Box, record: SittingRecord, read: SittingRead,
                      judge: Judge) -> Union[SittingAnswer, str]:
        """`judge` over the stored sitting in one transaction, with the pointer's move (`sittings.advance`)."""
        key = record.envelope.id
        changed = MOVED.format(key=key)
        answer: Union[SittingAnswer, str] = changed

        def change(stored: Optional[SittingRecord], pointer: Optional[PointerMark]) -> Optional[SittingChange]:
            nonlocal answer
            judged = judge(stored) if stored is not None else (changed,)
            if isinstance(judged, tuple):
                answer = "; ".join(judged)
                return None
            was = stored.outcome if stored is not None else None
            moved = advance(spec.rule, pointer, judged, was, read.sittings, read.versions)
            answer = SittingAnswer(judged.record, view=judged.view, pointer=moved)
            return SittingChange(judged.record, moved)

        try:
            stored = await self._store.sitting_conditional(run.user_id, run.slug, key, record.status, change)
        except Exception as e:
            self._not_written(run, key, e)
            raise
        return answer if stored is not None or isinstance(answer, str) else changed

    # ------------------------------------------------------------------------- the parts

    def _today(self, run: CoachingRun) -> date:
        return run.day(self._registry.entry(run.package).switches.day_cutoff_hour)

    def _act(self, run: CoachingRun, closer: str, report: Mapping[str, Any]) -> Act:
        return Act(closer, self._clock(), run.turn.id if run.turn is not None else "", dict(report))

    async def _read(self, run: CoachingRun, record: SittingRecord) -> SittingRead:
        entry = self._registry.entry(run.package)
        return (await read_sittings(self._store, run.user_id, run.slug, entry, (record,)))[record.envelope.id]

    def _new(self, run: CoachingRun, spec: Box, key: str, seq: int, line: Line, origin: str, performed_on: date,
             at: datetime) -> SittingRecord:
        envelope = Envelope(id=key, kind=RecordKind.SITTING.value, form_version=FORM_VERSION, on=performed_on, at=at,
                            by=SITTING, actor=Actor.CODE.value, turn=run.turn,
                            flags=(Flag.FALLBACK_OPEN.value,) if origin == FALLBACK else ())
        return SittingRecord(envelope=envelope, box=spec.id, seq=seq, line=line, origin=origin,
                             performed_on=performed_on, recorded_on=self._today(run), opened_at=at,
                             record=owed_at_first(spec, line))

    async def _commit(self, run: CoachingRun, what: str, names: CommitNames,
                      apply: Callable[[CommitReads], CommitWrites]) -> Union[SittingAnswer, str]:
        try:
            answer: Union[SittingAnswer, str] = (await self._store.commit(run.user_id, run.slug, names, apply)).answer
        except Exception as e:
            self._not_written(run, what, e)
            raise
        return answer

    @staticmethod
    def _not_written(run: CoachingRun, what: str, e: Exception) -> None:
        logger.error("[CoachingSitting] %s:%s sitting %s not written: %s: %s", run.user_id[:8], run.slug, what,
                     type(e).__name__, e, exc_info=True)
