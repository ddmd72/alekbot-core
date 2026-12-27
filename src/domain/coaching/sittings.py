"""The sitting rule, applied (COACHING_PLATFORM_RFC §5.3.2, §5.5.5; ruling 12; kernel concept §4.4). Pure: stdlib and
domain.

A sitting runs one line of a unit plan (or an intake's trial, which has none). The kernel's tool opens none: a type's
opener reaches the sitting interface (`sitting_interface.py`), whose service reads what a step needs and lets this
module decide. A box's rule judges a sitting (`judge`) and names the line after it (`advance`); everything else about
the open sitting, the pointer and the line is decided here, once. `done` says that a line was gone through with the
client, never that the client has learnt it: what they can do is what the evidence and the type's beliefs say, and a
weak item comes back by its own check, not by holding the line.

**What each step does.** The pointer is the next line of the unit plan in force, stamped with its plan, version and
attempt; "its own line" is the line a sitting runs, and the pointer "stands on" it when all four agree.

| Step | The open sitting | The pointer | The line |
|---|---|---|---|
| open | a new record with the next sequence number of the box on that client day; refused while the programme is not active, while one of another client day is open, for a line of another plan, version, attempt or unit than the pointer's, or for a line its plan does not hold | stays | not begun by it |
| a second opener the same day | the open record, fed: no second one, whoever comes first; its plan stays, and one with none takes the plan sent for its own line | stays | same |
| the plan of the sitting changed (`sitting_plan.py`) | the change put under its plan, which came with the opening when the box asks for one | stays | same |
| how the plan's parts stand is said (`sitting_state.py`) | the state put on its record, or on that of one closed already: nothing is judged again | stays | same |
| record (evidence) | nothing is written in it; the evidence of its day is its own up to its close, but for what a sitting of the box closed before its opening that day had taken; and that of the turns that open, close and amend it | stays | same |
| close by the type's closer, `done` | closed, judged, with what was reported | on its own line: the next line, or none left, as `advance` names it | done |
| the same, a line after it done already (told of while this one was missed) | closed, judged | past every such line to the first not done; a line run again after its own `done` is followed by the next, whatever it was | done |
| the same, `partial` or `unknown` | closed, judged, with what was reported | stays | begun (`partial`), and the evening counts toward the line; `unknown` counts for nothing |
| the same, the report naming `next_line` | as its outcome says | from any line of the plan in force to the line named, unless a later day of the box has run | as its outcome says |
| the day ends | closed `day_end`, judged with no report | as a close by its outcome, and no line is named | as judged |
| a pause starts that day | closed `pause`, judged, the outcome kept `partial` | stays | begun: what was done is kept, and counts |
| resume | none open | stays | as it was: evenings before the break count, unless `return.line_only_below` days or more lie between two sittings of the box; then the line is gone over again |
| a line run again after `done` | as any other | goes back only to a line the coach names, then as a close | starts anew: nothing up to its last `done` counts |
| a late report, the day's latest record closed | that record amended | see the amendment | see the amendment |
| a late report, the day's latest record open | that record closed with the report | as a close | as a close |
| a late report that names its line (`of_line`) | that day's latest record of that line, as above; a day with records of other lines alone gets a new one | as above | as above |
| a late report, no record that day | a new record, written closed: it is never seen open; refused for a line its plan does not hold, and in the pointer's plan for another version, attempt or unit | as a close | as a close |
| an addition to the very record the caller names (`SittingService.amend`), whatever its day and whatever was held since | see the amendment; one still open is fed, never added to | see the amendment | see the amendment |
| an amendment | closed as before; judged again with what it adds | moves only when it turns the outcome into `done` and stands on its own line, so not once a later sitting moved it | as judged again |
| an amendment that takes `done` back | the same | stays: it never moves back | as judged again |
| an amendment by code | what it adds, but for the fields that name things (the kernel's rule of a line), the outcome as it was | stays | same |
| the plan revised in between | the open one stays open, on the line of the version it runs | the first line of the new version; when that is the open one's own line, worded as before, its close by `done` moves on from it, and the line a close names moves it as above, when the new version has that line, worded as before | a line the new version words as an older one did goes on from it: its evenings before the revision count; a line worded anew is begun by nothing |
| the unit's last line done | closed | none left; the stamp stays | done: the unit's end comes due |
| a new unit, a new attempt | the open one stays open, and its close moves nothing | the first line of the plan that came into force | nothing of another attempt counts |
| the trial | as any other | never moves | none |

**What always holds** (`test_coaching_sitting_sequences.py` walks short sequences of these steps):
1. One box has at most one open sitting.
2. The pointer never moves back and passes no line that is not `done`, except to a line the coach names; it is empty
   once the last line is done.
3. A line is `done` only on what sittings of that line, in that attempt at the unit, hold.
4. An amendment and a late report never undo the move of a later sitting.
5. A message of the client's that comes while a sitting is open is counted on it once (`heard`), the one that opened it as
   its first; the count stands from the close on. A sitting opened with no turn, or before there was a count, has none.
6. No close loses what was recorded: a verdict is merged onto the record, and an amendment onto what it amends.

**Which evidence is a sitting's** (`SittingRead`, `_evidence`): of its box's kinds, of its client day, written up to its
own close, but for what an earlier sitting took. So an answer the coach wrote before opening the sitting, or before
reporting it, is not lost: its quote could not be written again later. A sitting of the box that closed before this one
opened that day took, of what was written before its close, what the box's rule says its line takes (`SittingRule.takes`:
everything, unless the type says otherwise); an answer to this one's line written while that one was open is this one's.
Each line is asked by its own plan version; the trial, and a line of another unit, took everything. Also what the turn
that opened the sitting wrote (a turn's records are written in the order the coach sends them, so some of a lesson's may
come before the close of the one before). Which of it says anything about the line is the rule's to tell. What the turns
that closed and amended it write is its own too, whatever the day it carries: a late report is told on a later day than
its sitting's. The record keeps those turns' ids, so a later amendment still counts it. So an answer that the turn which
closes one line's sitting records in the next line's counts toward the first line too.

**Which earlier sittings count toward a line** (`SittingView.earlier`): closed `partial` ones of the same box, unit,
attempt and line, before this one, back to the first of two bounds. Whether a line of an older version of the plan is
the same line is `line_versions.py`'s to tell, by its words, as it is for the summary; only a rule a type wrote itself
(`SittingRule.by_line` None) is given the sittings of the line's own version alone. One bound is the line's last `done`:
a line run again starts anew. The other is a gap of `return.line_only_below` days (PP-2) or more between two neighbouring
sittings of the box, of whatever line: after a break that long a conclusion waits for new evidence, and after a
shorter one the line is taken up as it was left. The gap is counted between the sittings, so it makes no difference
whether the client declared a pause. What the sittings add up to is the box's rule's. A trial has none.

**What those sittings held** (`SittingView.before`): the evidence of each by the rule above, each piece once. The kernel's
rule of a line and the chat's summary count by it (`toward`, the view a summary asks of); a rule a type wrote itself gets
the records alone.

This module holds the decisions and small shapes of one concept, waiving the one-public-class rule (RFC §4.1).

Public interface:
    Feed(key), NewSitting(key, seq), Amend(key)
    SittingRead(evidence, plan, sittings, line_only_below, versions)   what was read for one sitting before its transaction
    Act(closer, at, turn, report)                     who closes or amends, when, in which turn, with what report
    Judged(record, view, verdict)                     a sitting as its rule left it
    open_decision(sittings, box, performed_on, active) -> Feed | NewSitting | str
    late_report(sittings, box, performed_on, line=None) -> Amend | NewSitting
    earlier_of(record, box, read) -> the sittings that count toward a sitting's line, before it
    counted(sittings, box, line, day, line_only_below, versions=()) -> the closed sittings that count toward a line on a day
    plan_versions(rule, versions) -> the versions in which the earlier sittings of a rule's line are looked for
    closed(record, box, act, read) -> Judged
    heard(record, turn) -> SittingRecord              an open sitting with the client's message of `turn` counted on it
    look(record, box, at, read) -> SittingView        an open sitting as its rule would see it now, nothing judged
    as_ended(record, box, closer, at, read) -> (SittingRecord, SittingView)   how it stands once over, nothing written
    toward(line, box, day, earlier, read) -> SittingView   what counts toward a line on a day, for a summary
    loose(box, day, read) -> the day's evidence no sitting holds yet, while none is open
    left_behind(line, box, day, read) -> the evidence of earlier days no sitting holds and a report would still bring to a line
    settle(sittings, today, boxes, at, reads) -> tuple of Judged
    close_for_pause(sittings, day, boxes, act, reads) -> tuple of closed records
    amendment_problems(amendment, box) -> tuple of problems
    amended(record, box, amendment, act, read) -> Judged | tuple of problems
    line_problem(line, plan) -> str
    next_line_problem(report, line, read) -> str
    advance(rule, pointer, judged, was, sittings, versions) -> Optional[PointerMark]
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, datetime, timezone
from typing import Any, Iterable, List, Mapping, Optional, Sequence, Tuple, Union

from .envelope import FORM_VERSION, Envelope
from .extension.boxes import (NEXT_LINE_FIELD, Box, SittingEvidence, SittingRule, SittingView, Verdict)
from .extension.vocabulary import field_problems
from .ids import sitting_key
from .kept_text import KeptState, KeptText
from .line_rule import settled
from .line_versions import fields_of, id_in, same_line, since
from .merge import merge_fields
from .names import SITTING, TRIAL_LINE, Actor, Flag, KernelCloser, Outcome, RecordKind, SittingStatus
from .records import Amendment, EvidenceRecord, PlanRecord, SittingLine, SittingRecord
from .sitting_state import part_in_work
from .store_calls import PointerMark
from .switches import Switches
from .write_rules import line_ids

NOT_ACTIVE = "a sitting opens only while the programme is active"
_KERNEL_CLOSERS = frozenset(c.value for c in KernelCloser)
LATEST = datetime.max.replace(tzinfo=timezone.utc)       # no evidence is written later


@dataclass(frozen=True)
class Feed:
    key: str


@dataclass(frozen=True)
class NewSitting:
    key: str
    seq: int


@dataclass(frozen=True)
class Amend:
    key: str


@dataclass(frozen=True)
class SittingRead:
    """What was read for one sitting before the transaction that closes or amends it: the evidence from its client day
    on (under the kernel's rule of a line, from the first earlier sitting that counts), the plan version its line is of,
    the sittings of the read window, the days between two sittings from which on the earlier ones no longer count (the
    type's `return.line_only_below`), and every version of the unit its line is of, by which an earlier sitting says
    what it took and whether it ran the same line."""

    evidence: Tuple[EvidenceRecord, ...] = ()
    plan: Optional[PlanRecord] = None
    sittings: Tuple[SittingRecord, ...] = ()
    line_only_below: int = Switches.return_line_only_below
    versions: Tuple[PlanRecord, ...] = ()


@dataclass(frozen=True)
class Act:
    """One close or amendment: its closer (None: an amendment), its instant, the id of its turn (empty: none), and what
    the coach reported in it."""

    closer: Optional[str]
    at: datetime
    turn: str = ""
    report: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Judged:
    """A sitting closed or amended, with the view its rule judged and the verdict (what the outcome rests on)."""

    record: SittingRecord
    view: SittingView
    verdict: Verdict


def other_day_open(key: str) -> str:
    return f"the sitting {key}, of another client day, is still open; close it first"


# ----------------------------------------------------------------------------- where an opener and a report land


def _of(sittings: Iterable[SittingRecord], box: str, day: date) -> Tuple[SittingRecord, ...]:
    return tuple(s for s in sittings if s.box == box and s.performed_on == day)


def _new(sittings: Iterable[SittingRecord], box: str, day: date) -> NewSitting:
    seq = max((s.seq for s in _of(sittings, box, day)), default=0) + 1
    return NewSitting(sitting_key(day, box, seq), seq)


def open_decision(sittings: Tuple[SittingRecord, ...], box: str, performed_on: date,
                  active: bool) -> Union[Feed, NewSitting, str]:
    """What an opener gets, from the open sittings and those of `performed_on`. An open sitting of another day is not
    fed: this day's evidence would be no part of it."""
    if not active:
        return NOT_ACTIVE
    open_now = next((s for s in sittings if s.box == box and s.status is SittingStatus.OPEN), None)
    if open_now is None:
        return _new(sittings, box, performed_on)
    if open_now.performed_on != performed_on:
        return other_day_open(open_now.envelope.id)
    return Feed(open_now.envelope.id)


def late_report(sittings: Tuple[SittingRecord, ...], box: str, performed_on: date,
                line: Union[SittingLine, str, None] = None) -> Union[Amend, NewSitting]:
    """Where a report of a past client day lands: that day's latest record of the box (of `line`, when the report
    names one), or a new one."""
    day_records = tuple(s for s in _of(sittings, box, performed_on) if line is None or s.line == line)
    if day_records:
        return Amend(max(day_records, key=lambda s: s.seq).envelope.id)
    return _new(sittings, box, performed_on)


# ----------------------------------------------------------------------------- what a rule sees


def _line_fields(line: Union[SittingLine, str], read: SittingRead) -> Optional[Mapping[str, Any]]:
    """The fields of `line` in its own plan version; None for the trial, and for a plan that was not read."""
    if not isinstance(line, SittingLine):
        return None
    return fields_of(line, tuple(p for p in (read.plan, *read.versions) if p is not None))


def _seen(e: EvidenceRecord) -> SittingEvidence:
    return SittingEvidence(e.envelope.id, e.evidence_kind, e.line_fields, e.about, e.envelope.at,
                           e.fields if e.named_at_first else None)


def _evidence(record: SittingRecord, box: Box, act: Act, read: SittingRead) -> Tuple[SittingEvidence, ...]:
    """The sitting's evidence (module docstring), in written order. For a record not closed yet the close is `act`."""
    opened = record.envelope.turn.id if record.envelope.turn is not None else ""
    until = record.closed_at if record.closed_at is not None else act.at
    told = {act.turn, record.closed_turn, *(a.turn for a in record.amendments)}
    before = tuple((s.closed_at, _line_fields(s.line, read))
                   for s in _of(read.sittings, record.box, record.performed_on)
                   if s.seq < record.seq and s.closed_at is not None and s.closed_at <= record.opened_at)

    def taken(e: EvidenceRecord) -> bool:
        return any(e.envelope.at < closed_at and (fields is None or box.rule is None or box.rule.takes(fields, _seen(e)))
                   for closed_at, fields in before)

    def belongs(e: EvidenceRecord) -> bool:
        turn = e.envelope.turn.id if e.envelope.turn is not None else ""
        if turn and turn in told:
            return True
        return e.envelope.on == record.performed_on and e.envelope.at <= until and (
            bool(turn and turn == opened) or not taken(e))

    found = [e for e in read.evidence if e.evidence_kind in box.evidence_kinds and belongs(e)]
    found.sort(key=lambda e: (e.envelope.at, e.envelope.id))
    return tuple(_seen(e) for e in found)


def _when(s: SittingRecord) -> Tuple[date, datetime]:
    return s.performed_on, s.opened_at


def counted(sittings: Iterable[SittingRecord], box: str, line: Union[SittingLine, str], day: date,
            line_only_below: int, versions: Sequence[PlanRecord] = ()) -> Tuple[SittingRecord, ...]:
    """The closed ones among `sittings` that count toward `line` on `day` (module docstring), oldest first; `versions`
    are the plan's, by which a sitting of the line in another version is known."""
    if not isinstance(line, SittingLine):
        return ()
    found: List[SittingRecord] = []
    later = day
    for s in sorted((s for s in sittings if s.box == box and s.status is SittingStatus.CLOSED), key=_when, reverse=True):
        if (later - s.performed_on).days >= line_only_below:
            break
        later = s.performed_on
        if not isinstance(s.line, SittingLine) or not same_line(s.line, line, versions):
            continue
        if s.outcome is Outcome.DONE:
            break
        if s.outcome is Outcome.PARTIAL:
            found.append(s)
    return tuple(reversed(found))


def plan_versions(rule: Optional[SittingRule], read_versions: Iterable[Optional[PlanRecord]]) -> Tuple[PlanRecord, ...]:
    """The versions the earlier sittings of a line are looked for in: all of them under the kernel's rule of a line; a
    type's own rule sees those of the line's own version alone, as it was written for."""
    return tuple(p for p in read_versions if p is not None) if rule is not None and rule.by_line is not None else ()


def earlier_of(record: SittingRecord, box: Box, read: SittingRead) -> Tuple[SittingRecord, ...]:
    return counted((s for s in read.sittings if _when(s) < _when(record)), record.box, record.line,
                   record.performed_on, read.line_only_below, plan_versions(box.rule, (read.plan, *read.versions)))


def _by_line(box: Box) -> bool:
    return box.rule is not None and box.rule.by_line is not None


def _before(earlier: Tuple[SittingRecord, ...], box: Box, at: datetime, read: SittingRead) -> Tuple[SittingEvidence, ...]:
    """The evidence of the sittings `earlier`, each piece once: a day's may be of two of them."""
    return tuple({e.id: e for s in earlier for e in _evidence(s, box, Act(None, at), read)}.values())


def _view(record: SittingRecord, box: Box, act: Act, read: SittingRead, held: Mapping[str, Any]) -> SittingView:
    earlier = earlier_of(record, box, read)
    planned = read.plan is not None and isinstance(record.line, SittingLine)
    lines = line_ids(read.plan.for_, read.plan.outline) if read.plan is not None and planned else ()
    return SittingView(box=record.box, origin=record.origin, performed_on=record.performed_on, line=record.line,
                       line_fields=_line_fields(record.line, read) or {}, lines=lines,
                       evidence=_evidence(record, box, act, read),
                       report=act.report, record=held, earlier=earlier,
                       before=_before(earlier, box, act.at, read) if _by_line(box) else (), closer=act.closer,
                       closed_by=record.closed_by,
                       added=(*(a.record for a in record.amendments), act.report) if record.closed_by is not None else ())


def _flags(record: SittingRecord, verdict: Verdict) -> Tuple[str, ...]:
    """The sitting's flags with the verdict's: a flag an earlier verdict set goes with it."""
    kept = [f for f in record.envelope.flags if f != Flag.YES_KEPT_PARTIAL.value]
    return tuple(kept + [f.value for f in verdict.flags if f.value not in kept])


# ----------------------------------------------------------------------------- closes


def closed(record: SittingRecord, box: Box, act: Act, read: SittingRead = SittingRead()) -> Judged:
    """`record` closed by `act`: judged by the box's rule over everything it holds, the report included. A pause keeps
    the outcome `partial` whatever the rule says, and a box with no rule leaves nothing decided."""
    held = merge_fields(record.record, act.report)
    view = _view(record, box, act, read, held)
    verdict = box.rule.judge(view) if box.rule is not None else Verdict(Outcome.UNKNOWN)
    if act.closer == KernelCloser.PAUSE.value:
        verdict = replace(verdict, outcome=Outcome.PARTIAL)
    return Judged(replace(record, envelope=replace(record.envelope, flags=_flags(record, verdict)),
                          status=SittingStatus.CLOSED, closed_at=act.at, closed_by=act.closer, closed_turn=act.turn,
                          outcome=verdict.outcome, record=merge_fields(held, verdict.record)), view, verdict)


def heard(record: SittingRecord, turn: str) -> SittingRecord:
    """The same record for a sitting that is closed or keeps no count, and for the turn counted last: it was run again."""
    if record.status is not SittingStatus.OPEN or record.messages is None or not turn or turn == record.last_message:
        return record
    return replace(record, messages=record.messages + 1, last_message=turn,
                   message_parts=(*record.message_parts, part_in_work(record.plan, record.state)))


def look(record: SittingRecord, box: Box, at: datetime, read: SittingRead) -> SittingView:
    """What an open sitting holds at `at`: the view its rule would judge, with nobody closing it."""
    return _view(record, box, Act(None, at), read, record.record)


def as_ended(record: SittingRecord, box: Box, closer: str, at: datetime,
             read: SittingRead) -> Tuple[SittingRecord, SittingView]:
    """`record` and what its rule sees, as they stand once it is over: a closed one as it is, an open one as `closer` would
    leave it at `at`, judged as its close judges it, with nothing written."""
    if record.status is SittingStatus.CLOSED:
        return record, look(record, box, at, read)
    judged = closed(record, box, Act(closer, at), read)
    return judged.record, judged.view


def _open_of(sittings: Iterable[SittingRecord], box: Box) -> Optional[SittingRecord]:
    return next((s for s in sittings if s.box == box.id and s.status is SittingStatus.OPEN), None)


def toward(line: Union[SittingLine, str], box: Box, day: date, earlier: Tuple[SittingRecord, ...],
           read: SittingRead) -> SittingView:
    """What counts toward `line` on `day`, over the sittings `earlier` that count (`counted`) and everything written so
    far: theirs, and that of the box's open sitting. With none open, nothing of the day is counted yet (`loose`)."""
    now = _open_of(read.sittings, box)
    return SittingView(box=box.id, origin=now.origin if now else "", performed_on=now.performed_on if now else day,
                       line=now.line if now else line, line_fields=_line_fields(line, read) or {},
                       evidence=_evidence(now, box, Act(None, LATEST), read) if now else (),
                       record=now.record if now else {}, earlier=earlier, before=_before(earlier, box, LATEST, read))


def loose(box: Box, day: date, read: SittingRead) -> Tuple[SittingEvidence, ...]:
    """With no sitting of the box open, the evidence of `day` that one opened now would hold as its own; none while one
    is open. It counts toward no line yet: a sitting of another line may be opened first and take it, and an addition to
    a closed sitting does not reach it."""
    if _open_of(read.sittings, box) is not None:
        return ()
    return _evidence(_written_now(box, TRIAL_LINE, day, read), box, Act(None, LATEST), read)


def _written_now(box: Box, line: Union[SittingLine, str], day: date, read: SittingRead) -> SittingRecord:
    """A sitting of `day` that nobody wrote, as one opened or reported now would be: the last of its day."""
    new = _new(read.sittings, box.id, day)
    envelope = Envelope(new.key, RecordKind.SITTING.value, FORM_VERSION, day, LATEST, SITTING, Actor.CODE.value)
    return SittingRecord(envelope, box.id, new.seq, line, "", day, day, LATEST)


def left_behind(line: Union[SittingLine, str], box: Box, day: date, read: SittingRead) -> Tuple[Tuple[date, SittingEvidence], ...]:
    """The evidence of the days before `day`, since a plan first held `line`, that lies in no sitting and that a sitting
    of the line, reported now for its day, would still bring to it: an opening was refused, say, and nobody opened again.
    None of a day that has a record of the line, which such a report would only add to, and none of a day whose sitting
    would no longer count toward the line (`counted`)."""
    versions = tuple(p for p in (read.plan, *read.versions) if p is not None)
    first = since(line, versions) if isinstance(line, SittingLine) else None
    if first is None:
        return ()
    days = {e.envelope.on for e in read.evidence if e.evidence_kind in box.evidence_kinds and first <= e.envelope.on < day}
    ours = tuple(s for s in read.sittings if s.box == box.id)
    held = {e.id for s in ours for e in _evidence(s, box, Act(None, LATEST), read)} if days else set()
    found: List[Tuple[date, SittingEvidence]] = []
    for on in sorted(days - {s.performed_on for s in ours if s.line == line}):
        told = replace(_written_now(box, line, on, read), status=SittingStatus.CLOSED, outcome=Outcome.PARTIAL)
        if told in counted((*ours, told), box.id, line, day, read.line_only_below, plan_versions(box.rule, versions)):
            found.extend((on, e) for e in _evidence(told, box, Act(None, LATEST), read) if e.id not in held)
    return tuple(found)


def settle(sittings: Tuple[SittingRecord, ...], today: date, boxes: Mapping[str, Box], at: datetime,
           reads: Optional[Mapping[str, SittingRead]] = None) -> Tuple[Judged, ...]:
    """The sittings `settle(today)` closes: every one still open from a client day before `today`."""
    reads = reads or {}
    act = Act(KernelCloser.DAY_END.value, at)
    return tuple(closed(s, boxes[s.box], act, reads.get(s.envelope.id, SittingRead()))
                 for s in sittings if s.status is SittingStatus.OPEN and s.performed_on < today)


def close_for_pause(sittings: Tuple[SittingRecord, ...], day: date, boxes: Mapping[str, Box], act: Act,
                    reads: Mapping[str, SittingRead]) -> Tuple[SittingRecord, ...]:
    """The day's open sittings, closed by a pause span starting that day (in the span's transaction); one of a box the
    type no longer declares closes with nothing judged, so a pause is never refused for it."""
    return tuple(closed(s, boxes.get(s.box) or Box(s.box, (), activity=False, presence=False), act,
                        reads.get(s.envelope.id, SittingRead())).record
                 for s in sittings if s.status is SittingStatus.OPEN and s.performed_on == day)


# ----------------------------------------------------------------------------- amendments


def amendment_problems(amendment: Amendment, box: Box) -> Tuple[str, ...]:
    """What is wrong with `amendment` against its box: nothing added, a field outside the box's record fields or not of
    its kind, a coach amendment with no reason."""
    problems = [] if amendment.record else ["an amendment adds at least one field"]
    problems.extend(field_problems(box.record_fields, amendment.record))
    if amendment.actor is Actor.COACH_TURN and not amendment.why.strip():
        problems.append("a coach amendment needs its why")
    return tuple(problems)


def _still_kept(record: SittingRecord, box: Box, held: Mapping[str, Any]) -> Optional[KeptText]:
    """The text the sitting keeps, unless its field has been filled: then it is given, or nothing of it is wanted. Nor is one
    that still waits wanted once what the sitting owed is in (`LineRule.owes`)."""
    kept = record.kept_text
    if kept is None or held.get(kept.field) or kept.state is not KeptState.POSTING and settled(box, held):
        return None
    return kept


def amended(record: SittingRecord, box: Box, amendment: Amendment, act: Act,
            read: SittingRead = SittingRead()) -> Union[Judged, Tuple[str, ...]]:
    """`record` with `amendment` added, or why it is refused. The coach's is judged again over what the sitting holds
    now, which ends a `sitting_outcome_unknown` due; code's adds its fields and keeps the outcome. Under the kernel's
    rule of a line the fields that name things are left out of code's: nothing judges it, and only evidence answers.
    Either ends a kept text whose field it fills, or whose sitting it settles (`kept_text.py`)."""
    if record.status is SittingStatus.OPEN:
        return ("an open sitting is fed, not amended",)
    if amendment.actor is not Actor.COACH_TURN and _by_line(box):
        amendment = replace(amendment, record={name: value for name, value in amendment.record.items()
                                               if name not in box.named.line_fields})
    problems = amendment_problems(amendment, box)
    if problems:
        return problems
    held = merge_fields(record.record, amendment.record)
    view = _view(record, box, act, read, held)
    added = replace(record, amendments=record.amendments + (amendment,), kept_text=_still_kept(record, box, held))
    if amendment.actor is not Actor.COACH_TURN or box.rule is None:
        return Judged(replace(added, record=held), view, Verdict(record.outcome or Outcome.UNKNOWN))
    verdict = box.rule.judge(view)
    return Judged(replace(added, envelope=replace(record.envelope, flags=_flags(record, verdict)),
                          outcome=verdict.outcome, record=merge_fields(held, verdict.record)), view, verdict)


# ----------------------------------------------------------------------------- the pointer


def line_problem(line: Union[SittingLine, str], plan: Optional[PlanRecord]) -> str:
    """Why a new sitting may not run `line`: the plan it names holds no such line, so the sitting would count for
    nothing. "" when it does, for the trial, and when the plan was not found."""
    if not isinstance(line, SittingLine) or plan is None:
        return ""
    lines = line_ids(plan.for_, plan.outline)
    return "" if line.line in lines else (f"the plan {line.plan}, version {line.version}, has no line {line.line}; "
                                          f"send one of its lines: {', '.join(lines)}")


def next_line_problem(report: Mapping[str, Any], line: Union[SittingLine, str], read: SittingRead) -> str:
    """Why the line a report names to take next is refused: no line of the plan the sitting runs. "" when it is one,
    or nothing is named."""
    named = report.get(NEXT_LINE_FIELD)
    if named is None or not isinstance(line, SittingLine) or read.plan is None:
        return ""
    lines = line_ids(read.plan.for_, read.plan.outline)
    return "" if named in lines else f"{NEXT_LINE_FIELD} names a line of the unit plan: {', '.join(lines)}"


def _done_already(record: SittingRecord, line: SittingLine, sittings: Iterable[SittingRecord],
                  versions: Sequence[PlanRecord]) -> bool:
    """Whether another sitting of the box brought `line` to `done`."""
    return any(s.box == record.box and s.envelope.id != record.envelope.id and s.outcome is Outcome.DONE
               and isinstance(s.line, SittingLine) and same_line(s.line, line, versions) for s in sittings)


def _after_revision(pointer: PointerMark, record: SittingRecord, line: SittingLine, sittings: Sequence[SittingRecord],
                    versions: Sequence[PlanRecord], taught: bool, named: Optional[str]) -> Optional[PointerMark]:
    """Where the pointer goes once `line` of an older version is closed, a line being the same one by its words
    (`line_versions.py`): to the line the coach `named`, an id of that older version, when the version in force has it; else,
    when the line is `taught` and the pointer stands on it, to the first line after it not done yet; else it stays. A line
    of another unit or attempt moves nothing."""
    plan = next((p for p in versions if p.envelope.id == pointer.plan), None)
    if plan is None or plan.for_ != line.unit or pointer.attempt != line.attempt:
        return None
    wanted = id_in(replace(line, line=named), plan, versions) if named is not None else None
    if wanted is not None:
        return replace(pointer, line=wanted) if wanted != pointer.line else None
    if not taught or pointer.line is None or id_in(line, plan, versions) != pointer.line:
        return None
    lines = line_ids(plan.for_, plan.outline)
    there = replace(line, plan=pointer.plan, version=pointer.version)
    return replace(pointer, line=next((i for i in lines[lines.index(pointer.line) + 1:]
                                       if not _done_already(record, replace(there, line=i), sittings, versions)), None))


def advance(rule: Optional[SittingRule], pointer: Optional[PointerMark], judged: Judged, was: Optional[Outcome],
            sittings: Sequence[SittingRecord] = (), versions: Sequence[PlanRecord] = ()) -> Optional[PointerMark]:
    """The one place the pointer moves by a sitting: where it goes, or None when it stays (the table above). `was` is
    the outcome before an amendment, None for a close; `sittings`, the read window's, tell of a later day of the box and
    of the lines done already, one of an older of the plan's `versions` among them."""
    record, view = judged.record, judged.view
    line = record.line
    if rule is None or pointer is None or not isinstance(line, SittingLine) or line.line not in view.lines:
        return None                                     # no line of a plan: a trial, or a plan that was not read
    taught = judged.verdict.outcome is Outcome.DONE and was is not Outcome.DONE
    proposed = rule.advance(view, judged.verdict)
    named = proposed is not None and proposed in view.lines and proposed == record.record.get(NEXT_LINE_FIELD)
    later = any(s.box == record.box and s.performed_on > record.performed_on for s in sittings)
    by_the_coach = view.closer is not None and view.closer not in _KERNEL_CLOSERS and not later
    if (pointer.plan, pointer.version, pointer.attempt) != (line.plan, line.version, line.attempt):
        return _after_revision(pointer, record, line, sittings, plan_versions(rule, versions), taught,
                               proposed if named and by_the_coach else None)
    if not (named and by_the_coach) and not (taught and pointer.line == line.line):
        return None
    following = view.lines[view.lines.index(line.line) + 1:]
    if proposed is not None and not named:
        if proposed not in following[:1]:
            return None                                 # no line of the plan, or one that passes another
        if not _done_already(record, line, sittings, versions):     # one gone back to is followed by the next as it was
            proposed = next((i for i in following
                             if not _done_already(record, replace(line, line=i), sittings, versions)), None)
    return replace(pointer, line=proposed) if proposed != pointer.line else None
