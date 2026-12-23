"""How a programme goes, strand by strand: what a chat's summary says under each message (COACHING_PLATFORM_RFC
§5.3.4). Pure.

The coach decides, on every message, what comes next: whether a line begun twice needs another approach, whether a day
in the client's life is near, whether an agreed day was let pass. Where the programme stands does not tell it; how each
strand goes does. So each strand gives numbers, which way they move and what is stuck, as facts, never as an
instruction, and names the page that holds more: opening one costs a round the client waits for.

**No sitting open: the strands whole, in this order.**

| Strand | Whose | What it says |
|---|---|---|
| programme | the kernel | the unit with its plan's page, the sittings held in it, the agreed days of two weeks with none; the lines done, by their words over every version of the plan, and the lines passed over; the next line whole, on how many days it was begun and how each thing it names was answered; the line after it |
| the last sittings | the kernel | the last two: the day, the line, how it ended, what its record holds |
| the type's sections | the type | what only its subject has, in the order of its declaration (`SummarySection.outside`) |
| life | the kernel | the near dates with the days and the agreed sitting days left, the past ones whose outcome nobody recorded, a moved sitting, a pause to come |
| how | the kernel | how the client wants to be coached, and their engagement |

**A sitting open: only what touches its line.** The line whole, how each thing it names was answered today or before; the
type's sections that ask to stand there (`SummarySection.inside`); how the client wants to be coached. The rest is one
page away and would pull at the sitting.

**What a type declares**: the things its lines name (`boxes.NamedThings`, of the box that makes sittings). A type that
declares nothing gets every strand, with no word on how each thing was answered.

**What an answer counts as.** With a success on a day that counts toward the line, the thing is answered; with answers
and none of them a success, it was tried and is not right yet. An answer older than the evidence read (`RECENT_DAYS`) is
known from its sitting's record, which does not say how it went: it counts as answered. The days are those that count
toward the line (`sittings.counted`).

**What is not here, because no record holds it**: why a sitting stopped; what of a line was never taught, as against
never tried; an outcome of a date that was asked about and not written down.

A next line and the line of an open sitting are shown whole and never cut: the coach runs all of it. Whatever the client
or the coach wrote is quoted as data (whole and unquoted on `client/now.md`, `uncut`). The strands' titles are in
`summary_texts.py`, their short words here, beside what they say.

Public interface:
    Strand(lines, id, budget)                        id "": never cut
    programme(...), last_sittings(...), life(...), how(...)     a strand each, none for nothing to say
    sitting(...)                                                the open sitting
    wishes(...)                                                 the wishes alone, for the review of a call
    state_reads(d) -> the reads of a chat beside the facts: the type's (`views.state`) and those of the answers
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Dict, Final, Iterable, List, Mapping, Optional, Sequence, Tuple

from ..code_signal import signal_value
from .descriptor import TypeDescriptor
from . import summary_texts as texts
from .extension.boxes import NEXT_LINE_FIELD, NamedThings
from .extension.views import PageRead, PageSource
from .extension.vocabulary import FieldKind
from .facts import RECENT_DAYS, Facts
from .names import (AGREED_DATES, AVAILABILITY, ENGAGEMENT, EVENTS, GOALS_ATTR, HOW_COACHED, SITUATIONS, UNIT,
                    EntryStatus, GoalOutcome, KernelCloser, SittingStatus)
from .pages import plan_page_name
from .records import EvidenceRecord, SittingLine, SittingRecord, ValueRecord
from .sitting_day import SITTINGS_PART, agreed_days
from .standing import Standing
from .value_words import quoted, whole_words

Fields = Mapping[str, Any]

LAST_SITTINGS: Final[int] = 2
PROGRAMME_MAX, LINE_MAX, LAST_SITTINGS_MAX, LIFE_MAX, HOW_MAX = 1400, 1200, 1400, 1200, 800     # characters
_NAME_CAP: Final[int] = 120                 # a line named, not worked on: enough to know it by
_OVER_NAMED: Final[int] = 3
_NOT_READ: Final[str] = "not computed"
_CLOSED_BY: Final[Mapping[str, str]] = {KernelCloser.DAY_END.value: "closed by the day's end",
                                        KernelCloser.PAUSE.value: "closed by a pause"}


@dataclass(frozen=True)
class Strand:
    """The lines of one strand, or of a part of it; without an id it is never cut."""

    lines: Tuple[str, ...]
    id: str = ""
    budget: int = 0


def _day(day: date) -> str:
    return f"{day.strftime('%a')} {day.isoformat()}"


def _name(text: str, uncut: bool) -> str:
    return quoted(text, uncut=True) if uncut else signal_value(text, _NAME_CAP)


def _some(shown: Sequence[str], cap: int, uncut: bool) -> str:
    """The first `cap` of them, and how many more there are."""
    cap = len(shown) if uncut else cap
    return " · ".join([*shown[:cap], *([f"{len(shown) - cap} more"] if len(shown) > cap else [])])


def _joined(parts: Iterable[str]) -> str:
    return " · ".join(p for p in parts if p)


def _strand(id_: str, budget: int, lines: Iterable[str]) -> Tuple[Strand, ...]:
    held = tuple(line for line in lines if line)
    return (Strand(held, id_, budget),) if held else ()


def _open(values: Iterable[ValueRecord]) -> List[ValueRecord]:
    return [v for v in values if v.status != EntryStatus.ENDED.value]


def _said(value: ValueRecord) -> str:
    """The words of an entry, whichever field its attribute keeps them in."""
    return str(next((value.fields[n] for n in ("text", "value", "what") if value.fields.get(n)), ""))


# ----------------------------------------------------------------------------- the line at hand


def _named_things(d: TypeDescriptor) -> NamedThings:
    return next((b.named for b in d.boxes if b.makes_sittings), NamedThings())


def state_reads(d: TypeDescriptor) -> Tuple[PageRead, ...]:
    """What a chat reads of the type's own beside the facts: its sections' reads, and the evidence that answers a named
    thing, each kind once."""
    own = {r.name for r in d.views.state.reads if r.source is PageSource.EVIDENCE}
    return (*d.views.state.reads, *(PageRead(PageSource.EVIDENCE, a.kind, days=RECENT_DAYS)
                                    for a in _named_things(d).answers if a.kind not in own))


def _listed(value: Any) -> Tuple[str, ...]:
    """The ids of a field: of a list, or the one a text is."""
    return (value,) if isinstance(value, str) and value else tuple(map(str, value or ()))


def _ids(named: NamedThings, fields: Fields) -> Tuple[str, ...]:
    return tuple(dict.fromkeys(i for name in named.line_fields for i in _listed(fields.get(name))))


def _words(fields: Fields, uncut: bool, without: Tuple[str, ...] = ()) -> List[str]:
    """A plan line, field by field and whole; `without`: its ids, when how they were answered says them."""
    shown = []
    for name, value in fields.items():
        if value in (None, "", ()) or name in without:
            continue
        shown.append(f"{name}: {whole_words(value, uncut)}")
    return shown


def _named(line_id: str, fields: Fields, uncut: bool) -> str:
    """A line that is not the one at hand: its id and its words."""
    words = str(fields.get("what") or "")
    return f"{line_id} {_name(words, uncut)}" if words else line_id


def _evidence(standing: Standing, kinds: Iterable[str]) -> List[EvidenceRecord]:
    found = [e for kind in kinds for e in (standing.extra.evidence.get(kind, ()) if standing.extra else ())]
    return sorted(found, key=lambda e: (e.envelope.on, e.envelope.at))


def _by_answer(named: NamedThings, facts: Facts, standing: Standing, ids: Sequence[str], inside: bool) -> List[str]:
    """`ids` by how each was answered on the days that count toward the line at hand (module docstring); `inside` a
    sitting an answer of today is told from an earlier one."""
    if standing.extra is None:
        return [f"answers: {_NOT_READ}"]
    since = standing.begun[0].performed_on if standing.begun else facts.day
    right = {a.kind: a for a in named.answers}
    answers = [e for e in _evidence(standing, right) if e.envelope.on >= since]
    recorded = {i for s in standing.begun for name in named.line_fields for i in _listed(s.record.get(name))}
    before = "answered on an earlier day" if inside else "answered"
    order = ("right today", before, "tried, not right yet", "no answer yet")
    groups: Dict[str, List[str]] = {}
    for id_ in ids:
        own = [e for e in answers if id_ in {str(e.fields[n]) for n in named.evidence_fields if e.fields.get(n)}]
        well = [e for e in own if right[e.evidence_kind].success(e.fields)]
        name = (order[0] if inside and any(e.envelope.on == facts.day for e in well) else order[1] if well
                else order[2] if own else order[1] if id_ in recorded else order[3])
        groups.setdefault(name, []).append(id_)
    return [f"{name}: {', '.join(groups[name])}" for name in order if name in groups]


def _look_up(named: NamedThings, *before: str) -> str:
    """Where the answers are (`before`), and where an id is looked up."""
    ids = [f"grep the id in {', '.join(f'client/{p}' for p in named.pages)}"] if named.pages else []
    return f" → {'; '.join([*before, *ids])}" if before or ids else ""


# ----------------------------------------------------------------------------- the programme


def programme(d: TypeDescriptor, facts: Facts, next_line: Optional[Tuple[str, Fields]], in_progress: bool,
              text: Tuple[str, ...], uncut: bool) -> Tuple[Strand, ...]:
    """`text`: the lines after the next line, on where the text of a sitting is."""
    standing = facts.standing
    unit = facts.value(UNIT) if in_progress else None
    head: List[str] = []
    below: List[str] = []
    if unit is not None:
        attempt = int(unit.fields.get("attempt") or 1)
        page = f" → client/plans/{plan_page_name(standing.plan)}" if standing and standing.plan else ""
        head.append(f"unit {unit.fields.get('id')}{f', attempt {attempt}' if attempt > 1 else ''}{page}")
    if standing is not None:
        if unit is not None:
            first = max([standing.since, *(p.envelope.on for p in standing.versions[:1])])
            head.append(f"sittings held in it since {first.isoformat()}: {len(standing.held)}")
        if standing.missed:
            head.append(f"agreed days with no sitting in {RECENT_DAYS} days: {', '.join(map(_day, standing.missed))}")
        done, over = standing.done, standing.passed_over
        below = [f"  done: {' · '.join(_name(w, uncut) for w in done)}" if done else "",
                 "  passed over, not done: " + " · ".join(_named(i, f, uncut) for i, f in over) if over else ""]
    top = _strand("programme", PROGRAMME_MAX, [_joined([texts.PROGRAMME, *head]) if head else "", *below])
    return (*top, *(_next(_named_things(d), facts, standing, next_line, text, uncut) if next_line is not None else ()))


def _next(named: NamedThings, facts: Facts, standing: Optional[Standing], line: Tuple[str, Fields],
          text: Tuple[str, ...], uncut: bool) -> Tuple[Strand, ...]:
    begun = [_day(s.performed_on) for s in standing.begun] if standing is not None else []
    said = f"begun on {len(begun)} day{'s' if len(begun) > 1 else ''}: {', '.join(begun)}" if begun else ""
    ids = _ids(named, line[1])
    first = _joined([f"{texts.NEXT_LINE} {line[0]}", *_words(line[1], uncut), said])
    more = []
    if standing is not None and begun and ids and named.answers:
        more.append(f"  {_joined(_by_answer(named, facts, standing, ids, False))}{_look_up(named)}")
    elif ids:
        first += _look_up(named)
    if standing is not None and standing.after is not None:
        more.append("  " + _joined([f"then: {_named(*standing.after, uncut)}",
                                    ", ".join(_ids(named, standing.after[1]))]))
    return Strand((first, *text)), *_strand("the next line", LINE_MAX, more)


# ----------------------------------------------------------------------------- the last sittings


def _record(d: TypeDescriptor, held: SittingRecord, uncut: bool) -> List[str]:
    """What a sitting's record holds, in the order its box declares the fields."""
    shown = []
    for spec in (f for b in d.boxes if b.id == held.box for f in b.record_fields if f.name != NEXT_LINE_FIELD):
        value = held.record.get(spec.name)
        if value not in (None, "", (), []):
            text = (", ".join(map(str, value)) if isinstance(value, (list, tuple))
                    else quoted(value, uncut) if spec.kind is FieldKind.TEXT else str(value))
            shown.append(f"{spec.name.replace('_', ' ')} {text}")
    return shown


def last_sittings(d: TypeDescriptor, facts: Facts, uncut: bool) -> Tuple[Strand, ...]:
    standing = facts.standing
    first = facts.day - timedelta(days=RECENT_DAYS) if standing is None else standing.since
    held = sorted((s for s in (facts.recent_sittings if standing is None else standing.sittings)
                   if s.status is SittingStatus.CLOSED and s.closed_at is not None),
                  key=lambda s: (s.performed_on, s.closed_at), reverse=True)[:LAST_SITTINGS]
    if held:
        pages = dict.fromkeys(f"client/sittings/{s.performed_on:%Y-%m}.md" for s in held)
        rows = [_joined([f"  {_day(s.performed_on)}", s.line.line if isinstance(s.line, SittingLine) else str(s.line),
                         s.outcome.value if s.outcome is not None else "outcome unknown",
                         _CLOSED_BY.get(s.closed_by or "", ""), *_record(d, s, uncut)])
                for s in held]
        return _strand("the last sittings", LAST_SITTINGS_MAX, [
            f"{texts.LAST_SITTINGS} → {', '.join(pages)}", *rows])
    last = facts.last_sitting_on
    if last is None or last >= first:       # one inside the window whose record was not shown is not called missing
        return ()
    return _strand("the last sittings", LAST_SITTINGS_MAX,
                   [texts.no_recent_sitting((facts.day - first).days, last.isoformat())])


# ----------------------------------------------------------------------------- life, and how


def _ahead(facts: Facts, when: date) -> str:
    """How near a date is, and the agreed sitting days left before it, today's own when none was held yet."""
    left = (when - facts.day).days
    held = any(s.performed_on == facts.day for s in facts.sittings)
    counted = (f", {len(agreed_days(facts, facts.day + timedelta(days=held), when - timedelta(days=1)))} agreed sitting "
               "days before it" if facts.value(AVAILABILITY, SITTINGS_PART) is not None else "")
    return f"{when.strftime('%a')}, {'today' if not left else f'in {left} day' + ('s' if left > 1 else '')}{counted}"


def _moves(facts: Facts) -> List[str]:
    out = []
    for v in _open(facts.values.get(AGREED_DATES, ())):
        old, new = v.fields.get("moved_from"), v.fields.get("moved_to")
        days = [d for d in (old, new) if isinstance(d, date)]
        if days and max(days) >= facts.day:
            out.append(" ".join(["- agreed sitting", *([f"moved from {_day(old)}"] if isinstance(old, date) else []),
                                 *([f"to {_day(new)}"] if isinstance(new, date) else [])]))
    for span in facts.spans:
        if span.start > facts.day:
            ends = f" to {_day(span.resumes_on)}" if span.resumes_on is not None else ""
            out.append(f"- pause from {_day(span.start)}{ends}")
    return out


def life(facts: Facts, uncut: bool) -> Tuple[Strand, ...]:
    dated = sorted(((v.fields["date"], attribute, v.key or "", quoted(_said(v), uncut))
                    for attribute in (GOALS_ATTR, SITUATIONS, EVENTS) for v in _open(facts.values.get(attribute, ()))
                    if isinstance(v.fields.get("date"), date)
                    and v.fields.get("outcome") in (None, "", GoalOutcome.OPEN.value)))
    ahead = [f"- {when.isoformat()} {attribute} {key} ({_ahead(facts, when)}): {words}"
             for when, attribute, key, words in dated if when >= facts.day]
    over = [f"{_day(when)} {key} {words}" for when, _, key, words in reversed(dated) if when < facts.day]
    lines = [*ahead, *_moves(facts),
             f"- over, no outcome recorded: {_some(over, _OVER_NAMED, uncut)}" if over else ""]
    return _strand("coming up", LIFE_MAX, [texts.COMING_UP, *lines]) if any(lines) else ()


def _wishes(facts: Facts, uncut: bool) -> str:
    held = [f"{w.key} {quoted(_said(w), uncut)}" for w in _open(facts.values.get(HOW_COACHED, ()))]
    return f"{texts.WITH_CLIENT} → client/about.md · wants to be coached: {' · '.join(held)}" if held else ""


def wishes(facts: Facts, uncut: bool) -> Tuple[Strand, ...]:
    return _strand("with the client", HOW_MAX, [_wishes(facts, uncut)])


def how(facts: Facts, uncut: bool) -> Tuple[Strand, ...]:
    engagement = facts.value(ENGAGEMENT)
    felt = f"engagement {quoted(_said(engagement), uncut)}" if engagement is not None else ""
    wanted = _wishes(facts, uncut)
    return _strand("with the client", HOW_MAX, [_joined([wanted or texts.WITH_CLIENT, felt])]) if wanted or felt else ()


# ----------------------------------------------------------------------------- a sitting open


def sitting(d: TypeDescriptor, facts: Facts, held: SittingRecord, uncut: bool) -> Tuple[Strand, ...]:
    named, standing = _named_things(d), facts.standing
    fields: Fields = {}
    name = str(held.line)
    if isinstance(held.line, SittingLine):
        name = held.line.line
        fields = (standing.fields_of(held.line) if standing is not None else None) or {}
    ids = _ids(named, fields)
    asked = standing is not None and bool(ids and named.answers)
    first = _joined([f"{texts.OPEN_SITTING} {held.envelope.id}", f"line {name}",
                     f"opened {held.opened_at.strftime('%H:%M')} UTC", *_words(fields, uncut, named.line_fields if asked else ())])
    answers = (f"  {_joined(_by_answer(named, facts, standing, ids, True))}"
               f"{_look_up(named, f'client/evidence/{facts.day:%Y-%m}.md')}" if standing is not None and asked else "")
    return Strand((first,)), *_strand("this sitting", LINE_MAX, [answers])
