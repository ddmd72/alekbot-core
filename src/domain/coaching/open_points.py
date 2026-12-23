"""Open points: what was planned and not reached (COACHING_PLATFORM_RFC §5.3.4). Pure: stdlib and domain.

A sitting ends before everything in it is done. What it left must not vanish, and it must not pile up into a debt
either: whoever plans the next sitting sees what is still open and why, and decides. Nothing here refuses, reminds or
speaks to the client, and nothing is stored: the points are counted from the records on every read. Only a type that
declares them has any (`boxes.OpenPoints`).

**An open point** is a thing a version of a unit's plan names (what its lines work on, `line_rule.works_on`), that no line
still ahead works on and nothing has settled. The lines ahead are the line at hand and those after it in the plan in force;
what the line at hand lacks stands beside that line already.

**Of which attempt a version is** the log of `unit` tells: code writes a value of it for every version that comes into force,
citing the version. So a version saved and never in force names nothing here. A point is of the last attempt that names its
thing, and comes from the last line there that does.

**Why it is open**, by its mark:

| Mark | When |
|---|---|
| never taught | in no part of a sitting's plan that was begun (`sitting_state.py`), and never answered |
| never tried | taught, with no answer that counts; also when no record says what was taught: a sitting without a plan ran a line of it, or a closed one had it in a part whose state was never said |
| tried without success | its latest answer that counts is a miss by the type's rule (`boxes.Answer`) |

**What counts as an answer** is what counts toward a line (`sittings.toward`, `NamedThings.toward`), asked of the thing and
so over the sittings of every line: those of the box since its last gap of `return.line_only_below` days, and the open one.
An answer in no sitting is not counted, as it is not toward a line. An answer older than the gap no longer counts; the
point then says that it was not tried since.

**How often it was carried** is the number of closed sittings that took it on and ended without its success: their line
works on it, or a part of their plan does. A sitting is the occasion on which a thing is put off once more; a line is not,
since a revision renames and moves lines and one line may take three evenings. It is counted over the units, from the
last success, from the last long gap or from the day it was let go, whichever is latest. A point no sitting took on has no count: it was never put off,
only planned. At the third time (`DECIDE_AT`) the words for the coach say that it is time to decide.

**What settles a point:**
- a success, one before the plan named the thing too; and an answer whose success no rule tells;
- a place in a line ahead;
- a day it is checked on again (`OpenPoints.checks`), for a thing that was taught: one never taught has nothing to check;
- being let go: an open entry of `let_go` with the coach's reason. It holds until a sitting takes the thing on after it, or a
  version saved after it names the thing in a line that did not name it before. A version that repeats an old line opens
  nothing again. What a line ahead works on, or needs, is not let go (`letting_go_problem`).

**What comes first**: the points a line ahead needs (`OpenPoints.rests_on`), of an earlier unit too, then this unit's in the order
of the plan.

It reads no further back than a chat does (`facts.LOOKBACK_DAYS`): an attempt that ended before that shows nothing, since
what became of its things was not read.

This module holds the shapes and the reckoning of one concept, waiving the one-public-class rule (RFC §4.1).

Public interface:
    DECIDE_AT, PointMark
    Ahead(lines, rests)     .names(thing) -> line ids, .needs(thing) -> line ids
    OpenPoint(...)          one of them
    Points(running, here, earlier, let_go, since)
    lines_ahead(d, facts, plan, next_line, open_line=None) -> Ahead
    taught_things(d, facts, next_line) -> the things whose check days settle a point, for the read
    open_points(d, facts, next_line) -> Optional[Points]    None: what they rest on was not read
    point_words(point), unit_words(unit, attempt, running)    in words, for the summary and the page
    LetGoRead(ahead, planned, plan, pointer), planned_things(d, plans), letting_go_problem(read, thing) -> str
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Any, Dict, Final, FrozenSet, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from . import coaching_tool_texts as texts
from .descriptor import TypeDescriptor
from .extension.boxes import Box
from .facts import Facts
from .kernel_vocabulary import THING_FIELD
from .line_rule import works_on
from .line_versions import fields_of, id_in, lines_of
from .names import LET_GO, TRIAL_LINE, EntryStatus, PartStands, SittingStatus
from .records import EvidenceRecord, PlanRecord, SittingLine, SittingRecord, ValueRecord
from .sittings import SittingRead, toward
from .standing import PointsRead, Standing

DECIDE_AT: Final[int] = 3               # the time it is carried at which the coach decides
Moment = Tuple[date, datetime]


class PointMark(str, Enum):
    NEVER_TAUGHT = "never taught"
    NEVER_TRIED = "never tried"
    NO_SUCCESS = "tried without success"


@dataclass(frozen=True)
class Ahead:
    """The lines still ahead, each with the things it works on, and what each thing rests on."""

    lines: Tuple[Tuple[str, Tuple[str, ...]], ...] = ()
    rests: Mapping[str, Tuple[str, ...]] = field(default_factory=dict)

    def names(self, thing: str) -> Tuple[str, ...]:
        return tuple(dict.fromkeys(line for line, things in self.lines if thing in things))

    def needs(self, thing: str) -> Tuple[str, ...]:
        """The lines that work on something resting on `thing`."""
        return tuple(dict.fromkeys(line for line, things in self.lines
                                   if any(thing in self.rests.get(t, ()) for t in things)))


@dataclass(frozen=True)
class OpenPoint:
    """One open point (module docstring). `line`: the line it comes from, with the `version` of the plan that holds it,
    whether that is the one `in_force`, and its `words`; `needed_by`: the lines ahead that need it; `answers`: those that count,
    in the order given; `lapsed`: it was answered, before the last long gap."""

    thing: str
    mark: PointMark
    unit: str
    attempt: int
    line: str
    version: int
    in_force: bool = False
    words: str = ""
    carried: int = 0
    needed_by: Tuple[str, ...] = ()
    answers: Tuple[EvidenceRecord, ...] = ()
    lapsed: bool = False


@dataclass(frozen=True)
class Points:
    """`running`: the unit in progress and its attempt, None when none is; `here`: its points, `earlier` those of the
    units before, both in order (module docstring); `let_go`: the entries that hold; `since`: how far back was read."""

    running: Optional[Tuple[str, int]]
    here: Tuple[OpenPoint, ...]
    earlier: Tuple[OpenPoint, ...]
    let_go: Tuple[ValueRecord, ...]
    since: date


# ----------------------------------------------------------------------------- the lines ahead


def lines_ahead(d: TypeDescriptor, facts: Facts, plan: Optional[PlanRecord], next_line: Optional[str],
                open_line: Optional[Tuple[str, Mapping[str, Any]]] = None) -> Ahead:
    """The lines of `plan`, the one in force, from `next_line` on (None: none), and the line an open sitting runs, which
    may be of an older version."""
    box, declared = d.sitting_box, d.open_points
    if box is None or declared is None:
        return Ahead()
    held = lines_of(plan)
    at = next((n for n, (line_id, _) in enumerate(held) if line_id == next_line), len(held))
    lines = (*((open_line,) if open_line is not None else ()), *held[at:])
    return Ahead(tuple((line_id, works_on(box, fields)) for line_id, fields in lines),
                 declared.rests_on(facts) if declared.rests_on is not None else {})


def _ahead(d: TypeDescriptor, facts: Facts, standing: Standing, read: PointsRead, next_line: Optional[str]) -> Ahead:
    held = standing.open_sitting
    fields = fields_of(held.line, read.plans) if held is not None and isinstance(held.line, SittingLine) else None
    return lines_ahead(d, facts, standing.plan, next_line,
                       (held.line.line, fields) if held is not None and isinstance(held.line, SittingLine)
                       and fields is not None else None)


# ----------------------------------------------------------------------------- what the plans named


@dataclass(frozen=True)
class _Version:
    """A version of a unit's plan in the attempt it is of; `order`: the attempt's place among those read."""

    order: int
    attempt: int
    plan: PlanRecord

    def line(self, line_id: str) -> SittingLine:
        return SittingLine(self.plan.envelope.id, self.plan.version, self.plan.for_, self.attempt, line_id)


@dataclass(frozen=True)
class _Named:
    version: _Version
    line: str
    fields: Mapping[str, Any]
    place: Tuple[int, int, int]             # in the plan: the version, the line, the thing in it


def _written(record: Any) -> Moment:
    return record.envelope.on, record.envelope.at


def _versions(read: PointsRead) -> Tuple[_Version, ...]:
    """Every version that came into force in an attempt that ran on or after `read.since`, in the order they did."""
    plans = {p.envelope.id: p for p in read.plans}
    held: List[Tuple[Tuple[str, int], date, Optional[PlanRecord]]] = [
        ((str(u.fields.get("id") or ""), int(u.fields.get("attempt") or 1)), u.envelope.on,
         next((plans[c] for c in u.cites if c in plans), None)) for u in read.units]
    order = {of: n for n, of in enumerate(dict.fromkeys(of for of, _, _ in held))}
    begun = {of: min(on for o, on, _ in held if o == of) for of in order}
    ended = dict(zip(order, [begun[of] for of in list(order)[1:]]))
    return tuple(_Version(order[of], of[1], plan) for of, _, plan in held
                 if plan is not None and ended.get(of, read.since) >= read.since)


def _named(box: Box, versions: Iterable[_Version]) -> Dict[str, _Named]:
    """Each thing by the last line that names it: of the last attempt, in its last version."""
    found: Dict[str, _Named] = {}
    for version in versions:
        for at, (line_id, fields) in enumerate(lines_of(version.plan)):
            for n, thing in enumerate(works_on(box, fields)):
                found[thing] = _Named(version, line_id, fields, (version.plan.version, at, n))
    return found


# ----------------------------------------------------------------------------- what became of them


def _took_on(box: Box, held: SittingRecord, plans: Sequence[PlanRecord]) -> FrozenSet[str]:
    """What a sitting took on: what its line works on, and what the parts of its plan do."""
    fields = fields_of(held.line, plans) if isinstance(held.line, SittingLine) else None
    return frozenset((*(works_on(box, fields) if fields is not None else ()),
                      *(held.plan.touches if held.plan is not None else ())))


def _begun(held: SittingRecord) -> Set[str]:
    """The things of the parts of its plan that were begun."""
    if held.plan is None or held.state is None:
        return set()
    parts = {s.id for s in held.state.parts if s.stands in (PartStands.IN_WORK, PartStands.FINISHED)}
    return {thing for p in held.plan.parts_ever if p.id in parts for thing in p.ids}


def _untold(held: SittingRecord, on: Iterable[str]) -> Set[str]:
    """The things a closed sitting took on that no record says were taught or not: all `on` of one with no plan, and those
    of the parts whose state was never said."""
    if held.plan is None:
        return set(on)
    said = {s.id for s in held.state.parts} if held.state is not None else set()
    return {t for p in held.plan.parts_now if p.id not in said for t in p.ids} if held.status is not SittingStatus.OPEN else set()


def _answered(d: TypeDescriptor, sittings: Iterable[SittingRecord]) -> Set[str]:
    return {thing for s in sittings for thing in d.named.ids(s.record)}


def taught_things(d: TypeDescriptor, facts: Facts, next_line: Optional[str]) -> Tuple[str, ...]:
    """The things a day set for their check may settle: planned, in no line ahead, and taught."""
    box, standing = d.sitting_box, facts.standing
    if box is None or standing is None or standing.points is None:
        return ()
    read = standing.points
    ahead = _ahead(d, facts, standing, read, next_line)
    taught = _answered(d, read.sittings).union(*(_begun(s) for s in read.sittings))
    return tuple(t for t in _named(box, _versions(read)) if t in taught and not ahead.names(t))


def _checked(d: TypeDescriptor, values: Iterable[ValueRecord]) -> Set[str]:
    """The keys whose value holds the day it falls due on."""
    declared = d.open_points
    attribute = next((a for a in d.vocabulary.attributes if declared is not None and a.key == declared.checks), None)
    if attribute is None:
        return set()
    return {v.key or "" for v in values if isinstance(v.fields.get(attribute.due_field), date)
            and not (attribute.due_unless and v.fields.get(attribute.due_unless))}


def _names_it(box: Box, thing: str, fields: Optional[Mapping[str, Any]]) -> bool:
    return fields is not None and thing in works_on(box, fields)


def _named_anew(box: Box, thing: str, let_go: Moment, versions: Tuple[_Version, ...]) -> bool:
    """Whether a version saved after `let_go` names `thing` in a line that did not name it before."""
    plans = [v.plan for v in versions]
    for new in (v for v in versions if _written(v.plan) > let_go):
        before = [v.plan for v in versions if (v.plan.for_, v.attempt) == (new.plan.for_, new.attempt)
                  and _written(v.plan) <= let_go]
        if any(_names_it(box, thing, fields) and not any(
                _names_it(box, thing, dict(lines_of(plan)).get(id_in(new.line(line_id), plan, plans) or "")) for plan in before)
                for line_id, fields in lines_of(new.plan)):
            return True
    return False


def _unread(d: TypeDescriptor, standing: Standing) -> bool:
    return (standing.extra is None or bool({a.kind for a in d.named.answers} & set(standing.extra.unread))
            or standing.points is None or standing.points.checks is None)


def _answers(d: TypeDescriptor, box: Box, day: date, standing: Standing,
             read: PointsRead) -> Tuple[Dict[str, List[EvidenceRecord]], FrozenSet[str]]:
    """The answers that count, by thing, in the order given; and every thing with one, which the record of a sitting may
    say alone (`NamedThings.toward`)."""
    named, held = d.named, standing.extra.evidence if standing.extra is not None else {}
    records = {e.envelope.id: e for a in named.answers for e in held.get(a.kind, ())}
    view = toward(TRIAL_LINE, box, day, read.counting, SittingRead(tuple(records.values()), None, read.sittings,
                                                                 versions=read.plans))
    found: Dict[str, List[EvidenceRecord]] = {}
    for e in sorted({e.id: e for e in (*view.before, *view.evidence)}.values(), key=lambda e: (e.at, len(e.id), e.id)):
        for thing in named.answered(e.kind, e.fields):
            found.setdefault(thing, []).append(records[e.id])
    return found, named.toward(view)


def open_points(d: TypeDescriptor, facts: Facts, next_line: Optional[str]) -> Optional[Points]:
    """The open points on the facts' day; `next_line`: the id of the next line in force, None when none is left."""
    box, declared, standing = d.sitting_box, d.open_points, facts.standing
    if box is None or declared is None or standing is None or standing.points is None or _unread(d, standing):
        return None
    read, rules = standing.points, {a.kind: a for a in d.named.answers}
    answers, known = _answers(d, box, facts.day, standing, read)

    def success(e: EvidenceRecord) -> Optional[bool]:
        return rules[e.evidence_kind].success(e.fields)

    took = [(s, _took_on(box, s, read.plans)) for s in read.sittings]
    counting = {s.envelope.id for s in read.counting}
    begun = set().union(*(_begun(s) for s in read.sittings))
    untold = set().union(*(_untold(s, on) for s, on in took))
    ever = _answered(d, read.sittings) | known
    checked = _checked(d, read.checks or ())
    ahead, versions = _ahead(d, facts, standing, read, next_line), _versions(read)
    let_go: Dict[str, ValueRecord] = {
        str(v.fields.get(THING_FIELD)): v for v in sorted(facts.values.get(LET_GO, ()), key=_written)
        if v.status != EntryStatus.ENDED.value}
    order = [line for line, _ in ahead.lines]
    running = (standing.unit, standing.attempt) if standing.unit else None
    kept: List[ValueRecord] = []
    found: List[Tuple[Tuple[int, int, Tuple[int, int, int]], OpenPoint]] = []
    for thing, of in _named(box, versions).items():
        last = answers.get(thing, [])
        if ahead.names(thing) or (thing in known and (not last or success(last[-1]) is not False)):
            continue
        taught = thing in begun or thing in ever
        if taught and checked & set(declared.check_keys(thing)):
            continue
        gone = let_go.get(thing)
        if gone is not None:
            if not any(thing in on and s.opened_at > gone.envelope.at for s, on in took) and not _named_anew(
                    box, thing, _written(gone), versions):
                kept.append(gone)
                continue
        after = [*(e.envelope.at for e in last if success(e)), *([gone.envelope.at] if gone is not None else [])]
        plan, needed = of.version.plan, ahead.needs(thing)
        found.append(((order.index(needed[0]) if needed else len(order), -of.version.order, of.place), OpenPoint(
            thing, unit=plan.for_, attempt=of.version.attempt, line=of.line, version=plan.version,
            mark=PointMark.NO_SUCCESS if last else PointMark.NEVER_TRIED if taught or thing in untold
            else PointMark.NEVER_TAUGHT,
            in_force=standing.plan is not None and plan.envelope.id == standing.plan.envelope.id,
            words=str(of.fields.get("what") or ""), needed_by=needed,
            answers=tuple(last),
            carried=sum(1 for s, on in took if thing in on and s.envelope.id in counting
                        and all(s.opened_at > at for at in after)),
            lapsed=thing in ever and not last)))
    points = [p for _, p in sorted(found, key=lambda pair: pair[0])]
    return Points(running, tuple(p for p in points if (p.unit, p.attempt) == running),
                  tuple(p for p in points if (p.unit, p.attempt) != running), tuple(kept), standing.points.since)


def unit_words(unit: str, attempt: int, running: Optional[Tuple[str, int]]) -> str:
    """A unit by its id, with the attempt where the id alone would not tell it."""
    again = attempt > 1 or (running is not None and running[0] == unit and running[1] != attempt)
    return f"{unit}, attempt {attempt}" if again else unit


def carried_words(times: int) -> str:
    return {1: "carried once", 2: "carried twice"}.get(times, f"carried {times} times")


def point_words(point: OpenPoint) -> Tuple[str, ...]:
    """A point, piece by piece: why it is open, how often it was carried, the line it comes from, the lines that need it."""
    came = point.line if point.in_force else f"{point.line} of plan version {point.version}"
    return tuple(p for p in (
        "not tried since the last long gap" if point.lapsed and point.mark is PointMark.NEVER_TRIED else point.mark.value,
        carried_words(point.carried) if point.carried else "", f"from {came}",
        f"needed by {', '.join(point.needed_by)}" if point.needed_by else "") if p)


# ----------------------------------------------------------------------------- letting one go


@dataclass(frozen=True)
class LetGoRead:
    """What a write of `let_go` is judged by, read before its commit: the lines ahead, every thing a unit plan names, and
    the plan in force and the pointer it was read with, which the commit compares again."""

    ahead: Ahead = Ahead()
    planned: FrozenSet[str] = frozenset()
    plan: str = ""
    pointer: Optional[str] = None


def planned_things(d: TypeDescriptor, plans: Iterable[PlanRecord]) -> FrozenSet[str]:
    box = d.sitting_box
    return frozenset(t for p in plans for _, fields in lines_of(p) for t in works_on(box, fields)) if box else frozenset()


def letting_go_problem(read: LetGoRead, thing: str) -> str:
    """Why `thing` is not let go, in plain words; "" when it may be."""
    if thing not in read.planned:
        return texts.let_go_not_planned(thing)
    named = read.ahead.names(thing)
    if named:
        return texts.let_go_ahead(thing, named[0])
    needed = read.ahead.needs(thing)
    return texts.let_go_needed(thing, needed[0]) if needed else ""
