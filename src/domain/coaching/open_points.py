"""Open points: what was planned and not reached (COACHING_PLATFORM_RFC §5.3.4). Pure: stdlib and domain.

A sitting ends before everything in it is done. What it left must not vanish, and it must not pile up into a debt
either: whoever plans the next sitting sees what is still open and why, and decides. Nothing here refuses, reminds or
speaks to the client, and nothing is stored: the points are counted from the records on every read. Only a type that
declares them has any (`boxes.OpenPoints`).

**An open point** is a thing a version of a unit's plan names (what its lines work on, `line_rule.works_on`), that no line
still ahead works on and nothing has settled. The lines ahead are the line at hand and those after it in the plan in force;
what the line at hand lacks stands beside that line already.

**What the programme plan gave a unit and no line took** is open too, once the unit's attempt is over: its entry in the
programme plan names things as a line does, and one that no unit's plan ever named would fall out without a word, since every
later plan reads what the earlier ones left. It goes by the programme plan as it is now, for the units of its own frame, each
found by its lineage (`unit_end.entry_at`), since a new version may number them anew: a thing it has since moved to a unit still to come, or dropped, is not lost but decided. While the unit runs nothing is said,
since its plan is the coach's fresh choice. It is marked and settled as any other (`given`), and may be let go.

**Of which attempt a version is** the log of `unit` tells: code writes a value of it for every version that comes into force,
citing the version. So a version saved and never in force names nothing here. A point is of the last attempt that names its
thing, and comes from the last line there that does.

**Why it is open**, by its mark, the first that is true:

| Mark | When |
|---|---|
| answered outside a sitting only | its latest success was given in no sitting, or every answer it has was: that does not count toward a line, and it is not "never" either |
| missed since its last success | it succeeded in a sitting, and its latest answer there is a miss by the type's rule (`boxes.Answer`) |
| tried without success | its latest answer in a sitting is a miss, and none was a success |
| never tried | taught, with no answer; also when no record says what was taught: a sitting without a plan ran a line of it, or a closed one had it in a part whose state was never said |
| never taught | in no part of a sitting's plan that was begun (`sitting_state.py`), and never answered |

**What counts as an answer** is what counts toward a line (`sittings.toward`, `NamedThings.toward`), asked of the thing and
so over the sittings of every line. The long gap that makes the line at hand start again (`return.line_only_below`) is of that
line alone and takes nothing from here: a success stands through a break, and so do a miss and its count. Whether a thing
held over the break is what the return and the check days ask.

**How often it was carried** is the number of days with a closed sitting that took it on and ended without its success: its
line works on the thing, or a part of its plan does. A sitting is the occasion on which a thing is put off once more; a line
is not, since a revision renames and moves lines, and two sittings of one day put it off once. It is counted over the units,
from the last success or from the day it was let go, whichever is later. A thing that was in the line on those days and in
the plan of none of the sittings is told apart (`in_plan`): the coach's plans passed it by, so it never had its try. A point no
sitting took on has no count: it was only planned. From the third day on (`DECIDE_AT`) the summary says what is open to the
next plan.

**What settles a point:**
- a success; one before the plan named the thing too; and an answer whose success no rule tells, or that only the record of
  its sitting still shows;
- a place in a line ahead;
- a day still to come, today's too, on which it is checked again (`OpenPoints.checks`), for a thing that was taught: one
  never taught has nothing to check, and a day that passed with no answer settles nothing;
- being let go: an open entry of `let_go` with the coach's reason. It holds until a sitting takes the thing on after it, or a
  version saved after it names the thing in a line that did not name it before. A version that repeats an old line opens
  nothing again. What a line ahead works on, or needs, is not let go (`letting_go_problem`).

**What a line ahead needs** (`OpenPoints.rests_on`) comes first, of an earlier unit too, then this unit's points in the order
of the plan. Neither a letting go nor a check day hides it: a line planned later may rest on what was let go before.

**How far back it reads**: as a chat does (`facts.LOOKBACK_DAYS`), so the read stays bounded. An attempt that began before that
was not read whole, and nothing is said of it: it is named as left out (`Points.left_out`), with its plan. Only what a line
ahead needs is still told of it. A thing that such an attempt names as well may have been taught or answered there: its point says no more than
that there was no answer, or no success, since the day the read begins, or that nothing before it was read (`unsure`).

This module holds the shapes and the reckoning of one concept, waiving the one-public-class rule (RFC §4.1).

Public interface:
    DECIDE_AT, PointMark
    Ahead(lines, rests)     .names(thing) -> line ids, .needs(thing) -> line ids
    OpenPoint(...)          one of them
    LeftOut(unit, attempt, begun, plan)     an attempt that was not read whole
    Points(running, here, earlier, let_go, since, left_out)
    lines_ahead(d, facts, plan, next_line, held=None) -> Ahead, open_line(held, plans) -> its line and fields
    taught_things(d, facts, next_line) -> the things whose check days settle a point, for the read
    open_points(d, facts, next_line) -> Optional[Points]    None: what they rest on was not read
    point_words(point, since), unit_words(unit, attempt, running)    in words, for the summary and the page
    LetGoRead(ahead, planned, plan, pointer), planned_things(d, read), letting_go_problem(read, thing) -> str
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Any, Callable, Dict, Final, FrozenSet, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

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
from .unit_end import entry_at

DECIDE_AT: Final[int] = 3               # the day it is carried at which the summary says what is open to the next plan
Moment = Tuple[date, datetime]


class PointMark(str, Enum):
    NEVER_TAUGHT = "never taught"
    NEVER_TRIED = "never tried"
    NO_SUCCESS = "tried without success"
    MISSED_SINCE = "missed since its last success"
    OUTSIDE = "answered outside a sitting only"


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
    whether that is the one `in_force`, and its `words`; `carried`: on how many days, `in_plan`: whether a sitting's plan
    took it on then; `needed_by`: the lines ahead that need it; `answers`: those its mark goes by, in the order given;
    `let_go`: the day it was let go, though a line ahead needs it; `unsure`: an attempt not read whole names it too;
    `given`: the programme plan gave it to the unit and no line took it (`line` is empty, `words` are the unit's)."""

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
    in_plan: bool = True
    let_go: Optional[date] = None
    unsure: bool = False
    given: bool = False


@dataclass(frozen=True)
class LeftOut:
    """An attempt that began before the first day read; `plan`: its last version in force."""

    unit: str
    attempt: int
    begun: date
    plan: PlanRecord


@dataclass(frozen=True)
class Points:
    """`running`: the unit in progress and its attempt, None when none is; `here`: its points, `earlier` those of the
    units before, both in order (module docstring); `let_go`: the entries that hold; `since`: how far back was read;
    `left_out`: the attempts nothing is said of, the oldest first."""

    running: Optional[Tuple[str, int]]
    here: Tuple[OpenPoint, ...]
    earlier: Tuple[OpenPoint, ...]
    let_go: Tuple[ValueRecord, ...]
    since: date
    left_out: Tuple[LeftOut, ...] = ()


# ----------------------------------------------------------------------------- the lines ahead


def lines_ahead(d: TypeDescriptor, facts: Facts, plan: Optional[PlanRecord], next_line: Optional[str],
                held: Optional[Tuple[str, Mapping[str, Any]]] = None) -> Ahead:
    """The lines of `plan`, the one in force, from `next_line` on (None: none), and `held`, the line an open sitting runs
    (`open_line`), which may be of an older version."""
    box, declared = d.sitting_box, d.open_points
    if box is None or declared is None:
        return Ahead()
    planned = lines_of(plan)
    at = next((n for n, (line_id, _) in enumerate(planned) if line_id == next_line), len(planned))
    lines = (*((held,) if held is not None else ()), *planned[at:])
    return Ahead(tuple((line_id, works_on(box, fields)) for line_id, fields in lines),
                 declared.rests_on(facts) if declared.rests_on is not None else {})


def open_line(held: Optional[SittingRecord], plans: Sequence[PlanRecord]) -> Optional[Tuple[str, Mapping[str, Any]]]:
    """The line the open sitting `held` runs, with its fields; None when there is none, or its version was not read."""
    line = held.line if held is not None else None
    fields = fields_of(line, plans) if isinstance(line, SittingLine) else None
    return (line.line, fields) if isinstance(line, SittingLine) and fields is not None else None


def _ahead(d: TypeDescriptor, facts: Facts, standing: Standing, read: PointsRead, next_line: Optional[str]) -> Ahead:
    return lines_ahead(d, facts, standing.plan, next_line, open_line(standing.open_sitting, read.plans))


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
    given: bool = False                     # by the programme plan, whose version `place` holds and whose entry `fields` is


def _written(record: Any) -> Moment:
    return record.envelope.on, record.envelope.at


def _in_force(plans: Iterable[PlanRecord], units: Iterable[ValueRecord]) -> Tuple[_Version, ...]:
    """Every version that came into force, in the order they did, each of its attempt (the log of `unit`)."""
    known = {p.envelope.id: p for p in plans}
    held = [((str(u.fields.get("id") or ""), int(u.fields.get("attempt") or 1)), known[cited]) for u in units
            for cited in [next((c for c in u.cites if c in known), None)] if cited is not None]
    order = {of: n for n, of in enumerate(dict.fromkeys(of for of, _ in held))}
    return tuple(_Version(order[of], of[1], plan) for of, plan in held)


def _versions(read: PointsRead) -> Tuple[Tuple[_Version, ...], Tuple[_Version, ...], Tuple[LeftOut, ...]]:
    """The versions of the attempts read whole; those of the others; and these others, named."""
    begun: Dict[Tuple[str, int], date] = {}
    for u in read.units:
        begun.setdefault((str(u.fields.get("id") or ""), int(u.fields.get("attempt") or 1)), u.envelope.on)
    found = _in_force(read.plans, read.units)
    whole = tuple(v for v in found if begun[v.plan.for_, v.attempt] >= read.since)
    part = tuple(v for v in found if v not in whole)
    last = {(v.plan.for_, v.attempt): v.plan for v in part}
    return whole, part, tuple(LeftOut(*of, begun[of], plan) for of, plan in last.items())


def _named(box: Box, versions: Iterable[_Version]) -> Dict[str, _Named]:
    """Each thing by the last line that names it: of the last attempt, in its last version."""
    found: Dict[str, _Named] = {}
    for version in versions:
        for at, (line_id, fields) in enumerate(lines_of(version.plan)):
            for n, thing in enumerate(works_on(box, fields)):
                found[thing] = _Named(version, line_id, fields, (version.plan.version, at, n))
    return found


def _given(box: Box, read: PointsRead, versions: Sequence[_Version], named: Mapping[str, _Named],
           running: Optional[Tuple[str, int]]) -> Dict[str, _Named]:
    """What the programme plan gave the ended units among `versions` and no plan of a unit names (module docstring)."""
    programme = read.programme
    if programme is None:
        return {}
    known = {p.envelope.id: p for p in read.programmes}
    places = {(str(u.fields.get("id") or ""), int(u.fields.get("attempt") or 1)): entry_at(programme, u, known)
              for u in read.units}
    last = max((at for at in places.values() if at is not None), default=-1)
    to_come = {thing for entry in programme.outline[last + 1:] for thing in works_on(box, entry)}
    found: Dict[str, _Named] = {}
    for version in versions:
        of = (version.plan.for_, version.attempt)
        at = places.get(of)
        if at is None or of == running:
            continue
        entry = programme.outline[at]
        for n, thing in enumerate(works_on(box, entry)):
            if thing not in named and thing not in to_come:
                found[thing] = _Named(version, "", entry, (programme.version, len(version.plan.outline), n), given=True)
    return found


# ----------------------------------------------------------------------------- what became of them


def _took_on(box: Box, held: SittingRecord, plans: Sequence[PlanRecord]) -> FrozenSet[str]:
    """What a sitting took on: what its line works on, and what the parts of its plan do."""
    fields = fields_of(held.line, plans) if isinstance(held.line, SittingLine) else None
    return frozenset((*(works_on(box, fields) if fields is not None else ()),
                      *(held.plan.touches if held.plan is not None else ())))


def _of_box(box: Box, sittings: Iterable[SittingRecord]) -> Tuple[SittingRecord, ...]:
    return tuple(s for s in sittings if s.box == box.id)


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
    """The things a day set for their check may settle: planned, taught, and neither in a line ahead nor needed by one."""
    box, standing = d.sitting_box, facts.standing
    if box is None or standing is None or standing.points is None:
        return ()
    read, ahead = standing.points, _ahead(d, facts, standing, standing.points, next_line)
    held = _of_box(box, read.sittings)
    taught = _answered(d, held).union(*(_begun(s) for s in held))
    versions, part, _ = _versions(read)
    named = _named(box, versions)
    given = _given(box, read, versions, {**_named(box, part), **named}, _running(standing))
    return tuple(t for t in {**named, **given} if t in taught and not ahead.names(t) and not ahead.needs(t))


def _checked(d: TypeDescriptor, values: Iterable[ValueRecord], today: date) -> Set[str]:
    """The keys whose value holds a day it falls due on that has not passed."""
    declared = d.open_points
    attribute = next((a for a in d.vocabulary.attributes if declared is not None and a.key == declared.checks), None)
    if attribute is None:
        return set()
    return {v.key or "" for v in values for due in [v.fields.get(attribute.due_field)] if isinstance(due, date)
            and due >= today and not (attribute.due_unless and v.fields.get(attribute.due_unless))}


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


@dataclass(frozen=True)
class _Answers:
    """The answers of each thing in the order given: `inside` the box's sittings, `outside` any; and `known`, every thing
    with one inside, which the record of a sitting may say alone (`NamedThings.toward`)."""

    inside: Mapping[str, List[EvidenceRecord]]
    outside: Mapping[str, List[EvidenceRecord]]
    known: FrozenSet[str]


def _answers(d: TypeDescriptor, box: Box, day: date, standing: Standing, read: PointsRead) -> _Answers:
    named, held = d.named, standing.extra.evidence if standing.extra is not None else {}
    records = {e.envelope.id: e for a in named.answers for e in held.get(a.kind, ())}
    sittings = _of_box(box, read.sittings)
    view = toward(TRIAL_LINE, box, day, tuple(s for s in sittings if s.status is SittingStatus.CLOSED),
                  SittingRead(tuple(records.values()), None, sittings, versions=read.plans))
    counted = {e.id for e in (*view.before, *view.evidence)}
    inside: Dict[str, List[EvidenceRecord]] = {}
    outside: Dict[str, List[EvidenceRecord]] = {}
    for e in sorted(records.values(), key=lambda e: (e.envelope.at, len(e.envelope.id), e.envelope.id)):
        for thing in named.answered(e.evidence_kind, e.line_fields):
            (inside if e.envelope.id in counted else outside).setdefault(thing, []).append(e)
    return _Answers(inside, outside, named.toward(view))


def _mark(last: Sequence[EvidenceRecord], loose: Sequence[EvidenceRecord], right: Callable[[EvidenceRecord], Optional[bool]],
          taught: bool) -> Tuple[PointMark, Tuple[EvidenceRecord, ...]]:
    """The mark of an open thing by its answers in sittings (`last`) and in none (`loose`), and the ones it goes by."""
    if loose and (not last or any(right(e) and e.envelope.at > last[-1].envelope.at for e in loose)):
        return PointMark.OUTSIDE, (*last, *loose)
    if last:
        return PointMark.MISSED_SINCE if any(right(e) for e in last) else PointMark.NO_SUCCESS, tuple(last)
    return PointMark.NEVER_TRIED if taught else PointMark.NEVER_TAUGHT, ()


def open_points(d: TypeDescriptor, facts: Facts, next_line: Optional[str]) -> Optional[Points]:
    """The open points on the facts' day; `next_line`: the id of the next line in force, None when none is left."""
    box, declared, standing = d.sitting_box, d.open_points, facts.standing
    if box is None or declared is None or standing is None or standing.points is None or _unread(d, standing):
        return None
    read, rules = standing.points, {a.kind: a for a in d.named.answers}
    answers = _answers(d, box, facts.day, standing, read)

    def right(e: EvidenceRecord) -> Optional[bool]:
        return rules[e.evidence_kind].success(e.fields)

    held = _of_box(box, read.sittings)
    took = [(s, _took_on(box, s, read.plans)) for s in held]
    taught = answers.known.union(_answered(d, held), *(_begun(s) for s in held))
    untold = set().union(*(_untold(s, on) for s, on in took))
    checked = _checked(d, read.checks or (), facts.day)
    ahead, (versions, part, left_out) = _ahead(d, facts, standing, read, next_line), _versions(read)
    let_go: Dict[str, ValueRecord] = {
        str(v.fields.get(THING_FIELD)): v for v in sorted(facts.values.get(LET_GO, ()), key=_written)
        if v.status != EntryStatus.ENDED.value}
    order = [line for line, _ in ahead.lines]
    running = _running(standing)
    unsure = _named(box, part)
    planned = _named(box, versions)
    given = _given(box, read, versions, {**unsure, **planned}, running)
    named = {**{t: of for t, of in unsure.items() if ahead.needs(t)}, **planned, **given}
    kept: List[ValueRecord] = []
    found: List[Tuple[Tuple[int, int, Tuple[int, int, int]], OpenPoint]] = []
    for thing, of in named.items():
        last, needed = answers.inside.get(thing, []), ahead.needs(thing)
        if ahead.names(thing) or (thing in answers.known and (not last or right(last[-1]) is not False)):
            continue
        if not needed and thing in taught and checked & set(declared.check_keys(thing)):
            continue
        gone = let_go.get(thing)
        holds = gone is not None and not any(thing in on and s.opened_at > gone.envelope.at for s, on in took
                                             ) and not _named_anew(box, thing, _written(gone), versions)
        if gone is not None and holds and not needed:
            kept.append(gone)
            continue
        after = [*(e.envelope.at for e in last if right(e)), *([gone.envelope.at] if gone is not None else [])]
        carried = [s for s, on in took if thing in on and s.status is SittingStatus.CLOSED and all(s.opened_at > at for at in after)]
        mark, by = _mark(last, answers.outside.get(thing, []), right, thing in taught or thing in untold)
        plan = of.version.plan
        found.append(((order.index(needed[0]) if needed else len(order), -of.version.order, of.place), OpenPoint(
            thing, mark, unit=plan.for_, attempt=of.version.attempt, line=of.line, version=of.place[0],
            in_force=not of.given and standing.plan is not None and plan.envelope.id == standing.plan.envelope.id,
            words=str(of.fields.get("what") or ""), needed_by=needed, answers=by,
            carried=len({s.performed_on for s in carried}),
            in_plan=any(s.plan is None or thing in s.plan.touches for s in carried),
            let_go=gone.envelope.on if gone is not None and holds else None, unsure=thing in unsure, given=of.given)))
    points = [p for _, p in sorted(found, key=lambda pair: pair[0])]
    return Points(running, tuple(p for p in points if (p.unit, p.attempt) == running),
                  tuple(p for p in points if (p.unit, p.attempt) != running), tuple(kept), read.since, left_out)


def _running(standing: Standing) -> Optional[Tuple[str, int]]:
    return (standing.unit, standing.attempt) if standing.unit else None


def unit_words(unit: str, attempt: int, running: Optional[Tuple[str, int]]) -> str:
    """A unit by its id, with the attempt where the id alone would not tell it."""
    again = attempt > 1 or (running is not None and running[0] == unit and running[1] != attempt)
    return f"{unit}, attempt {attempt}" if again else unit


def _carried_words(point: OpenPoint) -> str:
    if not point.carried:
        return ""
    if not point.in_plan:
        return f"in the line on {point.carried} day{'s' if point.carried > 1 else ''}, never in a sitting's plan"
    return {1: "carried once", 2: "carried twice"}.get(point.carried, f"carried {point.carried} times")


def _mark_words(point: OpenPoint, since: date) -> str:
    if not point.unsure or point.mark is PointMark.MISSED_SINCE:
        return point.mark.value
    if point.mark is PointMark.OUTSIDE:         # a sitting before `since` may have had an answer too
        return f"answered outside a sitting; not read before {since.isoformat()}"
    return f"no {'success' if point.mark is PointMark.NO_SUCCESS else 'answer'} since {since.isoformat()}, not read further back"


def point_words(point: OpenPoint, since: date) -> Tuple[str, ...]:
    """A point, piece by piece: why it is open, how often it was carried, the line it comes from, the lines that need it;
    `since`: the first day read (`Points.since`)."""
    came = (f"given to {point.unit} by the programme plan, taken by no line" if point.given else
            f"from {point.line}{'' if point.in_force else f' of plan version {point.version}'}")
    return tuple(p for p in (
        _mark_words(point, since), _carried_words(point), came,
        f"needed by {', '.join(point.needed_by)}" if point.needed_by else "",
        f"though let go on {point.let_go.isoformat()}" if point.let_go is not None else "") if p)


# ----------------------------------------------------------------------------- letting one go


@dataclass(frozen=True)
class LetGoRead:
    """What a write of `let_go` is judged by, read before its commit: the lines ahead, every thing a unit plan that came
    into force names or the programme plan gave its unit; and the plan in force and the pointer it was read with, which the commit compares again (a sitting that
    opens meanwhile is of a line of that plan)."""

    ahead: Ahead = Ahead()
    planned: FrozenSet[str] = frozenset()
    plan: str = ""
    pointer: Optional[str] = None


def planned_things(d: TypeDescriptor, read: PointsRead) -> FrozenSet[str]:
    """Every thing a unit plan that came into force names, and what the programme plan gave their units."""
    box = d.sitting_box
    if box is None:
        return frozenset()
    versions = _in_force(read.plans, read.units)
    named = _named(box, versions)
    return frozenset({**named, **_given(box, read, versions, named, None)})


def letting_go_problem(read: LetGoRead, thing: str) -> str:
    """Why `thing` is not let go, in plain words; "" when it may be."""
    if thing not in read.planned:
        return texts.let_go_not_planned(thing)
    named = read.ahead.names(thing)
    if named:
        return texts.let_go_ahead(thing, named[0])
    needed = read.ahead.needs(thing)
    return texts.let_go_needed(thing, needed[0]) if needed else ""
