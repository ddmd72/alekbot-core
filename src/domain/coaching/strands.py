"""How a programme goes, strand by strand: what a chat's summary says under each message, and what the run that writes the
day's message reads (COACHING_PLATFORM_RFC §5.3.4). Pure.

The coach decides, on every message, what comes next: whether a line begun twice needs another approach, whether a day
in the client's life is near, whether an agreed day was let pass. Where the programme stands does not tell it; how each
strand goes does. So each strand gives numbers, which way they move and what is stuck, as facts, never as an
instruction, and names the page that holds more: opening one costs a round the client waits for.

**No sitting open: the strands whole, in this order.**

| Strand | Whose | What it says |
|---|---|---|
| programme | the kernel | in a chat, that the project was closed and opened again, with both days, for two weeks after (`project_closing.py`); the unit with its plan's page (none running: the one concluded last, and its result), the sittings held in it, the agreed days of two weeks with none; the lines done, by their words over every version of the plan, and the lines passed over; in a chat, of a type whose programme plan is read (`open_points.py`), how long the whole programme plan is: its sittings, those still ahead and the day they end on at the agreed days, a figure for the coach's own weighing; the next line whole, on how many days it was begun and how each thing it names was answered; the line after it |
| the open points | the kernel | of a type that declares them (`open_points.py`): what the plans named and no sitting reached, those a line ahead needs first, each with why it is open and how often it was carried; those of the units before as a count |
| the last sittings | the kernel | the last two: the day, the line, how it ended, how many parts of its plan were finished and which came to what (`sitting_state.py`), what its record holds |
| the type's sections | the type | what only its subject has, in the order of its declaration (`SummarySection.outside`) |
| life | the kernel | the near dates with the days and the agreed sitting days left, the past ones whose outcome nobody recorded, a moved sitting, a pause to come |
| how | the kernel | how the client wants to be coached, each wish whole or, with no room left, not at all, the newest first, and their engagement |
| asked for | the kernel | what a next sitting can take its scene or its words from: the open requests, whole or by their ids, the situations with no date (a dated one stands in life) and, short, the interests, the newest first |

**A sitting open: only what touches its line.** What the coach planned for it, whole, when its record holds a plan
(`sitting_plan.py`), or that it has none though its type keeps one; the line whole; where the sitting stands, part by
part as the coach last said it, with "no answer recorded" at a finished part none of whose ids was answered in the sitting (`sitting_state.py`), and, of a plan whose parts say their turns, how many each had and how many are left; how each thing the line
names, or a part of the plan works on, was answered today or before, but for the client's own goals, requests, situations and
events, which no answer is of, and what the type answers in a ledger of its own (`NamedThings.own_ledger`); the open points its plan works on, each there and not among the answers until it is answered in this sitting; the key and the parts due in the coach's answer; the
type's sections that ask to stand there (`SummarySection.inside`); how the client wants to be coached. The rest is one
page away and would pull at the sitting: of what the client asked for its plan took what it needs.

**The day's message** gets the same strands, but for what is asked for, which serves the plan of a sitting and that run
plans none, for the line after the next one, and for the lists of ids in the last sittings' records. A small one (the way
back, a pause, a client gone quiet: `DayMessage.small`) gets the dates ahead and how the client wants to be coached alone:
what was missed or left would weigh on it. With a sitting still open it gets the sitting without its plan and how that stands: they are the working
memory of the replies that run it (`plan` False).

**What a type declares**: the things its lines name (`boxes.NamedThings`, of the box that makes sittings). A type that
declares nothing gets every strand, with no word on how each thing was answered.

**What the type says beside a line** (`Views.beside_line`) stands with it wherever a strand names it: the next line, the
open one, those done and those of the last sittings.

**What is answered** is the closing rule's own reckoning (`NamedThings.toward`, over `Standing.toward`): what was given in
a sitting that counts toward the line. Any other answer given since the line was begun stands apart, since a close asks
for it again. With no sitting open, one of today that no sitting took is named as counting once a sitting of this line is
opened: until then an addition to a closed evening does not reach it, and a sitting of another line may take it. The
rest, given in another line's sitting or on a day with none, is named as not counted. Of an answer of an earlier day that
lies in no sitting, a line below says so with its day, while a report of that day would still bring it to the line
(`sittings.left_behind`): an opening may have been refused and forgotten. A line not begun shows its answers when one of
these two is among them, and no other: without that an answer given would be lost in silence.
That reckoning is of one line, and a thing missed ten times elsewhere may have no answer in it. So wherever it stands it is
worded as what goes toward finishing this line and what is still to come (`texts.TOWARD_LINE`, `STILL_TO_COME`),
never as "no answer", which reads as "never tried". **What the client has shown of
each thing, wherever**, is the type's to say (`Views.line_state`): in a chat in which a sitting may be opened it stands right
under the next line, above the reckoning.

**How a thing was answered** is what its latest answer says since the line was begun: right, or missed, by the type's
rule of the evidence kind (`boxes.Answer`); "answered" alone for a kind that has no such rule. The evidence is read back
to that day. Inside a sitting "today" is of this sitting alone; an earlier one of the day is named as that. What a sitting's record names and no evidence read
answers is said to be answered with its result not read, never to be right.

**One line over the versions of a plan** goes by its words (`line_versions.py`): a sitting is named by the line's words and,
while the plan in force holds that line, by the id it has there now.

**What is not here, because no record holds it**: why a sitting stopped, unless the coach said so at its close (then it
stands with what the record holds); what of a line was never taught, as against never tried; an outcome of a date that was asked about and not written down.

A next line, the line of an open sitting, its plan and how that stands are shown whole and never cut: the coach runs
all of it. Whatever the client or the coach wrote is quoted as data (whole and unquoted on `client/now.md`, `uncut`). The strands' titles are in
`summary_texts.py`, their short words here, beside what they say.

Public interface:
    Strand(lines, id, budget)                        id "": never cut
    programme(...), points(...), last_sittings(...), life(...), how(...)     a strand each, none for nothing to say
    asked_for(...)                                              what the client asked to work on
    sitting(..., plan=True)                                     the open sitting, its plan first
    reviewed(...)                                               the sitting of a call's day, its plan and how that stands,
                                                                for the review of the call, whose read holds no answers
    last_held(...)                                              the last sitting, whatever its day, its plan and how that stands,
                                                                for the fold, which has no sitting open
    wishes(...)                                                 the wishes alone, for the review of a call and a reminder
    state_reads(d, back=0) -> the reads of a chat beside the facts: the type's (`views.state`) and those of the
                              answers, the latter at least `back` days back
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Any, Collection, Dict, Final, Iterable, List, Mapping, Optional, Sequence, Set, Tuple, Union

from ..code_signal import signal_value
from .descriptor import TypeDescriptor
from . import summary_texts as texts
from .extension.boxes import NEXT_LINE_FIELD, NamedThings, SittingView
from .extension.views import OF_NEXT_LINE, PageRead, PageSource
from .extension.vocabulary import FieldKind
from .facts import RECENT_DAYS, Facts
from .names import (AGREED_DATES, AVAILABILITY, ENGAGEMENT, EVENTS, GOALS_ATTR, HOW_COACHED, INTERESTS,
                    PROJECT_CLOSED, REQUESTS, SITUATIONS, UNIT,
                    UNIT_RESULT,
                    EntryStatus, GoalOutcome, KernelCloser, Outcome, SittingStatus)
from .open_points import DECIDE_AT, OpenPoint, open_points, point_words, unit_words
from .pages import plan_page_name
from .records import EvidenceRecord, SittingLine, SittingRecord, ValueRecord
from .sitting_day import SITTINGS_PART, agreed_a_week, agreed_day_after, agreed_days
from .sitting_plan import plan_words
from .sitting_state import state_line, state_rows, stated_sitting, turns_line
from .standing import Standing
from .unit_end import entry_at
from .value_words import clock_words, quoted, whole_words

Fields = Mapping[str, Any]

LAST_SITTINGS: Final[int] = 2
POINTS_MAX: Final[int] = 1100                # characters
PROGRAMME_MAX, LINE_MAX, LAST_SITTINGS_MAX, LIFE_MAX, HOW_MAX = 1400, 1200, 1400, 1200, 800     # characters
ASKED_MAX: Final[int] = 900                  # characters
_NAME_CAP: Final[int] = 120                 # a line named, not worked on: enough to know it by
_OVER_NAMED: Final[int] = 3
_NOT_READ: Final[str] = "not computed"
_PART_CAP: Final[int] = 60                  # a part of a plan named again, its number beside it or its plan a page away
_LACKS_NAMED: Final[int] = 4
_POINTS_NAMED: Final[int] = 6
_ASKED_NAMED, _LIKED_NAMED, _LIKED_CAP = 3, 4, 40       # of the requests and of the situations; of the interests, short
_TEXT_CAP: Final[int] = 240                 # a text of a sitting's record: a task set, the phrases as they were seen
_CUT_OFF: Final[Mapping[str, str]] = {KernelCloser.DAY_END.value: "cut off by the day's end",
                                      KernelCloser.PAUSE.value: "cut off by a pause"}


@dataclass(frozen=True)
class Strand:
    """The lines of one strand, or of a part of it; without an id it is never cut. One of the client's own words is a single
    line: its opening and `pieces` joined by `joiner`, and a cut leaves out whole pieces, since half a wish reads as another.
    `adds_room`: the summary grows by its length (`summary.py`, "Bounds")."""

    lines: Tuple[str, ...]
    id: str = ""
    budget: int = 0
    opening: str = ""
    pieces: Tuple[str, ...] = ()
    joiner: str = ""
    adds_room: bool = False


def _day(day: date) -> str:
    return f"{day.strftime('%a')} {day.isoformat()}"


def _clip(text: str, cap: int, uncut: bool) -> str:
    return quoted(text, uncut=True) if uncut else signal_value(text, cap)


def _name(text: str, uncut: bool) -> str:
    return _clip(text, _NAME_CAP, uncut)


def _some(shown: Sequence[str], cap: int, uncut: bool) -> str:
    """The first `cap` of them, and how many more there are."""
    cap = len(shown) if uncut else cap
    return " · ".join([*shown[:cap], *([f"{len(shown) - cap} more"] if len(shown) > cap else [])])


def _whole_or_named(entries: Iterable[ValueRecord], room: int, uncut: bool) -> str:
    """The client's words, each entry whole; what does not fit `room` characters is named by its id, to be read on the
    page its line opens with."""
    shown = [(v.key or "", f"{v.key} {whole_words(_said(v), uncut)}") for v in entries]
    everything = " · ".join(words for _, words in shown)
    if uncut or len(everything) <= room:
        return everything
    room -= len(texts.on_the_page([key for key, _ in shown]))
    kept, left = [], []
    for key, words in shown:
        if len(words) + 3 <= room:
            kept.append(words)
            room -= len(words) + 3
        else:
            left.append(key)
    return " · ".join([*kept, texts.on_the_page(left)])


def _joined(parts: Iterable[str]) -> str:
    return " · ".join(p for p in parts if p)


def _strand(id_: str, budget: int, lines: Iterable[str]) -> Tuple[Strand, ...]:
    held = tuple(line for line in lines if line)
    return (Strand(held, id_, budget),) if held else ()


def _row(id_: str, budget: int, opening: str, pieces: Sequence[str], joiner: str) -> Tuple[Strand, ...]:
    return (Strand((opening + joiner.join(pieces),), id_, budget, opening, tuple(pieces), joiner),) if pieces else ()


def _open(values: Iterable[ValueRecord]) -> List[ValueRecord]:
    return [v for v in values if v.status != EntryStatus.ENDED.value]


def _said(value: ValueRecord) -> str:
    """The words of an entry, whichever field its attribute keeps them in."""
    return str(next((value.fields[n] for n in ("text", "value", "what") if value.fields.get(n)), ""))


# ----------------------------------------------------------------------------- the line at hand


def _of_the_sitting(read: PageRead, line: Fields, touched: Tuple[str, ...]) -> PageRead:
    """A read of what falls due as one of the open sitting's own keys: its line's and its plan's."""
    if read.line_keys is None and (read.plan_keys is None or not touched):
        return read
    keys = (*(read.line_keys(line) if read.line_keys is not None else ()),
            *(read.plan_keys(touched) if read.plan_keys is not None else ()))
    return replace(read, source=PageSource.ATTRIBUTE, keys=tuple(dict.fromkeys(keys)))


def state_reads(d: TypeDescriptor, back: int = 0, open_line: Optional[Fields] = None,
                touched: Optional[Tuple[str, ...]] = None, next_line: Optional[Fields] = None) -> Tuple[PageRead, ...]:
    """What a chat reads of the type's own beside the facts: its sections' reads, and the evidence that answers a named
    thing, each kind once; that evidence at least `back` days back, to the day the line at hand was begun. With a sitting
    open, `open_line` is its line's fields ({}: none), and a read with `line_keys` is of the line's own keys, one with
    `plan_keys` of those of the ids `touched`, which its plan works on. `next_line`, in a run that says how its things stand:
    its fields; the reads for that (`OF_NEXT_LINE`) are left out without it and with a sitting open, and one of
    `line_values`, which is of the keys it makes, also when it makes none."""
    own = {r.name for r in d.views.state.reads if r.source is PageSource.EVIDENCE}
    answers = {a.kind for a in d.named.answers}
    of_next = [replace(r, keys=r.line_keys(next_line) if r.line_keys is not None else None) for r in d.views.state.reads
               if r.source in OF_NEXT_LINE] if open_line is None and next_line is not None else []
    asked = (*(r if open_line is None else _of_the_sitting(r, open_line, touched or ())
               for r in d.views.state.reads if r.source not in OF_NEXT_LINE), *(r for r in of_next if r.keys != ()),
             *(PageRead(PageSource.EVIDENCE, a.kind, days=RECENT_DAYS)
               for a in d.named.answers if a.kind not in own))
    return tuple(replace(r, days=max(r.days, back)) if r.source is PageSource.EVIDENCE and r.name in answers else r
                 for r in asked)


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
    return sorted(found, key=lambda e: (e.envelope.on, e.envelope.at, len(e.envelope.id), e.envelope.id))


def _toward(d: TypeDescriptor, facts: Facts, standing: Optional[Standing],
            line: Union[SittingLine, str, None]) -> Optional[SittingView]:
    """What counts toward `line`, the one at hand; None when what answers it was not read."""
    if standing is None or standing.extra is None or d.sitting_box is None or line is None or (
            {a.kind for a in d.named.answers} & set(standing.extra.unread)):
        return None
    return standing.toward(line, d.sitting_box, facts.day)


def _by_answer(d: TypeDescriptor, facts: Facts, standing: Standing, ids: Sequence[str], inside: bool,
               line: Union[SittingLine, str, None]) -> str:
    """`ids`, the things of `line`, the one at hand, by whether each is answered toward it and how (module docstring);
    `inside` a sitting an answer given in it is told from an earlier one."""
    named, box, view = d.named, d.sitting_box, _toward(d, facts, standing, line)
    if view is None or box is None:
        return f"answers: {_NOT_READ}"
    rules = {a.kind: a for a in named.answers}
    known, here = named.toward(view), named.here(view)
    own = {e.id for e in (*view.evidence, *view.before)}
    waiting = _waiting(d, facts, standing)
    since = standing.begun[0].performed_on if standing.begun else facts.day
    latest: Dict[str, EvidenceRecord] = {}
    told: Set[str] = set(_left_behind(d, facts, standing, known))       # answered since then, wherever
    for e in _evidence(standing, rules):
        if e.envelope.on < since:
            continue
        answered = named.answered(e.evidence_kind, e.line_fields)
        told.update(answered)
        if not inside or e.envelope.on < facts.day or e.envelope.id in own:
            latest.update((id_, e) for id_ in answered)
    how = {True: "right", False: "missed", None: "answered"}
    whens = (" today", " in an earlier sitting today", " on an earlier day") if inside else ("",)
    unread = "answered, result not read"
    groups: Dict[str, List[str]] = {}
    for id_ in ids:
        last = latest.get(id_)
        if id_ not in known:
            name = texts.ANSWERED_LOOSE if id_ in waiting else texts.ANSWERED_ELSEWHERE if id_ in told else texts.STILL_TO_COME
        elif last is None:
            name = unread
        else:
            when = whens[0 if not inside or id_ in here else 1 if last.envelope.on == facts.day else 2]
            name = how[rules[last.evidence_kind].success(last.fields)] + when
        groups.setdefault(name, []).append(id_)
    order = (*(word + when for when in whens for word in how.values()), unread, texts.ANSWERED_LOOSE,
             texts.ANSWERED_ELSEWHERE, texts.STILL_TO_COME)
    return texts.TOWARD_LINE + _joined(f"{name}: {', '.join(groups[name])}" for name in order if name in groups)


def _waiting(d: TypeDescriptor, facts: Facts, standing: Standing) -> Set[str]:
    """The things answered today in no sitting, while none is open."""
    loose = standing.loose(d.sitting_box, facts.day) if d.sitting_box is not None else ()
    return {i for e in loose for i in d.named.answered(e.kind, e.fields)}


def _left_behind(d: TypeDescriptor, facts: Facts, standing: Standing, known: Collection[str]) -> Dict[str, date]:
    """The things answered on an earlier day in no sitting, which a report of that day would still bring to the line at
    hand, each with the latest such day; none of those answered toward it (`known`)."""
    found = standing.left_behind(d.sitting_box, facts.day) if d.sitting_box is not None else ()
    return {i: on for on, e in found for i in d.named.answered(e.kind, e.fields) if i not in known}


def _untaken(d: TypeDescriptor, facts: Facts, standing: Optional[Standing], ids: Sequence[str]) -> Tuple[bool, str]:
    """Whether any of `ids`, the things of the line at hand, has an answer that lies in no sitting and could still count
    toward it, and what is said of those of earlier days."""
    view = _toward(d, facts, standing, standing.line if standing is not None else None)
    if standing is None or view is None:
        return False, ""
    left = _left_behind(d, facts, standing, d.named.toward(view))
    days: Dict[date, List[str]] = {}
    for id_ in (i for i in ids if i in left):
        days.setdefault(left[id_], []).append(id_)
    said = texts.answered_left_behind([f"{', '.join(days[on])} on {_day(on)}" for on in sorted(days)]) if days else ""
    return bool(days or _waiting(d, facts, standing) & set(ids)), said


def _look_up(named: NamedThings, *before: str) -> str:
    """Where the answers are (`before`), and where an id is looked up."""
    ids = [f"grep the id in {named.look_up}"] if named.pages else []
    return f" → {'; '.join([*before, *ids])}" if before or ids else ""


# ----------------------------------------------------------------------------- the programme


def _plan_page(standing: Optional[Standing]) -> str:
    return f" → client/plans/{plan_page_name(standing.plan)}" if standing and standing.plan else ""


def _concluded(facts: Facts, standing: Optional[Standing]) -> str:
    """With no unit running, the one concluded last and what came of it; nothing before the first unit."""
    unit, result = facts.value(UNIT), facts.value(UNIT_RESULT)
    if unit is None or result is None or result.fields.get("unit") != unit.fields.get("id"):
        return ""
    part = f" ({quoted(result.fields['part'])})" if result.fields.get("part") else ""
    return (f"no unit is running: unit {unit.fields.get('id')} was concluded on {_day(result.envelope.on)}, "
            f"{result.fields.get('result')}{part}{_plan_page(standing)}")


def programme(d: TypeDescriptor, facts: Facts, next_line: Optional[Tuple[str, Fields]], in_progress: bool,
              text: Tuple[str, ...], uncut: bool, chat: bool = True, opens: bool = False) -> Tuple[Strand, ...]:
    """`opens`: whether a sitting may be opened on the next line now, so that how its things stand is said. `text`: the lines after the next line and its answers, on where the text of a sitting is; the line after the next
    one is a chat's alone, and so is the project's close: the day's message is written with nobody there to answer."""
    standing = facts.standing
    unit = facts.value(UNIT) if in_progress else None
    head: List[str] = []
    below: List[str] = []
    if unit is None:
        head.append(_concluded(facts, standing))
    else:
        attempt = int(unit.fields.get("attempt") or 1)
        head.append(f"unit {unit.fields.get('id')}{f', attempt {attempt}' if attempt > 1 else ''}{_plan_page(standing)}")
    if standing is not None:
        if unit is not None:
            first = max([standing.since, *(p.envelope.on for p in standing.versions[:1])])
            head.append(f"sittings held in it since {first.isoformat()}: {len(standing.held)}")
        if standing.missed:
            head.append(f"agreed days with no sitting in {RECENT_DAYS} days: {', '.join(map(_day, standing.missed))}")
    if standing is not None and unit is not None:
        done, over = standing.done_lines, standing.passed_over
        read = "" if standing.whole else f" since {standing.since.isoformat()}"
        below = [f"  done{read}: {' · '.join(_beside(d, facts, line, _name(w, uncut)) for line, w in done)}" if done else "",
                 "  passed over, not done: " + " · ".join(_named(i, f, uncut) for i, f in over) if over else ""]
    top = _strand("programme", PROGRAMME_MAX, [_joined([texts.PROGRAMME, *head]) if any(head) else "",
                                               _length(d, facts, in_progress) if chat and any(head) else "", *below])
    return (*(_closed(facts) if chat else ()), *top, *(_next(d, facts, standing, next_line, text, uncut, chat, opens) if next_line is not None else ()))


def _closed(facts: Facts) -> Tuple[Strand, ...]:
    """That the project was closed and is opened again, for the recent days after it (`project_closing.py`)."""
    value = facts.value(PROJECT_CLOSED)
    if value is None or value.fields["opened_on"] < facts.day - timedelta(days=RECENT_DAYS):
        return ()
    return (Strand((texts.project_closed(_day(value.fields["closed_on"]), _day(value.fields["opened_on"])),)),)


def _sizes(outline: Sequence[Fields]) -> List[int]:
    """The sittings each unit asks for; 0 where its entry gives no number."""
    given = [entry.get("size") for entry in outline]
    return [int(s) if isinstance(s, (int, float)) and not isinstance(s, bool) and s > 0 else 0 for s in given]


def _length(d: TypeDescriptor, facts: Facts, in_progress: bool) -> str:
    """How long the programme plan is against the agreed days (module docstring); "" when it gives no sizes. The sittings
    ahead are those of the units after the one opened last, and what is left of that one while it runs; not said when that
    one is no unit of this plan, as before a new frame's first unit."""
    standing, word = facts.standing, d.vocabulary.plan_fields.size_unit
    plan = standing.points.programme if standing is not None and standing.points is not None else None
    sizes = _sizes(plan.outline) if plan is not None else []
    if standing is None or standing.points is None or plan is None or not sum(sizes) or not word:
        return ""

    def many(count: int) -> str:
        return f"{count} {word}{'' if count == 1 else 's'}"

    unsized = sizes.count(0)
    said = [f"  the whole programme plan, for your own weighing: {len(sizes)} units, {many(sum(sizes))}"
            + (f", {unsized} of the units with no size" if unsized else "")]
    unit = facts.value(UNIT)
    at = entry_at(plan, unit, {p.envelope.id: p for p in standing.points.programmes}) if unit is not None else None
    if at is not None:
        ahead = sum(sizes[at + 1:]) + (max(sizes[at] - len(standing.held), 0) if in_progress else 0)
        week, end = agreed_a_week(facts), agreed_day_after(facts, ahead)
        said.append(f"{many(ahead)} still ahead" + (
            f", at {week} agreed day{'' if week == 1 else 's'} a week until about {end.isoformat()}" if end is not None else ""))
    return " · ".join(said)


def _next(d: TypeDescriptor, facts: Facts, standing: Optional[Standing], line: Tuple[str, Fields],
          text: Tuple[str, ...], uncut: bool, chat: bool, opens: bool) -> Tuple[Strand, ...]:
    named = d.named
    begun = [_day(on) for on in dict.fromkeys(s.performed_on for s in standing.begun)] if standing is not None else []
    said = f"begun on {len(begun)} day{'s' if len(begun) > 1 else ''}: {', '.join(begun)}" if begun else ""
    ids = named.ids(line[1])
    # Of a line that waits for another day the fields for the line at hand would be read on every turn until it comes.
    later = not uncut and facts.day in {s.performed_on for s in facts.sittings if not s.by_code_alone}
    kept = tuple(d.vocabulary.plan_fields.line_at_hand) if later else ()
    first = _joined([f"{texts.NEXT_LINE} {line[0]}", *_words(line[1], uncut, kept), said,
                     d.views.beside_line(facts, standing.line) if standing is not None and standing.line is not None else ""])
    more = []
    untaken, left_behind = _untaken(d, facts, standing, ids) if ids and named.answers else (False, "")
    state = d.views.line_state(facts, line[1], uncut) if opens and ids else ""
    if standing is not None and (begun or untaken) and ids and named.answers:
        more.append(f"  {_by_answer(d, facts, standing, ids, False, standing.line)}{_look_up(named)}")
        more.append(f"  {left_behind}" if left_behind else "")
    elif ids:
        first += _look_up(named)
    if chat and standing is not None and standing.after is not None:
        more.append("  " + _joined([f"then: {_named(*standing.after, uncut)}",
                                    ", ".join(named.ids(standing.after[1]))]))
    return Strand((first,)), *((Strand((state,), adds_room=True),) if state else ()), *_strand("the next line", LINE_MAX, more), *((Strand(text),) if text else ())


# ----------------------------------------------------------------------------- the open points


def _rows(shown: Sequence[OpenPoint], since: date, uncut: bool) -> List[str]:
    cap = len(shown) if uncut else _POINTS_NAMED
    return [*(f"  {p.thing}: {', '.join(point_words(p, since))}" for p in shown[:cap]),
            f"  {len(shown) - cap} more" if len(shown) > cap else ""]


def points(d: TypeDescriptor, facts: Facts, next_line: Optional[str], uncut: bool) -> Tuple[Strand, ...]:
    """What was planned and not reached (`open_points.py`), with no sitting open."""
    if d.open_points is None or facts.standing is None:
        return ()
    found = open_points(d, facts, next_line)
    if found is None:
        return _strand("open points", POINTS_MAX, [texts.OPEN_POINTS_UNREAD])
    if not found.here and not found.earlier and not found.left_out:
        return ()
    earlier: Dict[str, int] = {}
    for p in found.earlier:
        unit = unit_words(p.unit, p.attempt, found.running)
        earlier[unit] = earlier.get(unit, 0) + 1
    day, own = found.since.isoformat(), next((o for o in found.left_out if (o.unit, o.attempt) == found.running), None)
    before = len(found.left_out) - (own is not None)
    counts = [*([texts.open_points_this_unit(day, f"client/plans/{plan_page_name(own.plan)}", bool(found.here))]
                if own is not None else [f"this unit {len(found.here) or texts.NONE}"] if found.running is not None else []),
              *(f"unit {unit}: {count}" for unit, count in earlier.items()),
              *([texts.open_points_left_out(before, day)] if before else [])]
    long = [p for p in (*found.here, *found.earlier) if p.carried >= DECIDE_AT]
    planned, passed_by, needed = (_some([p.thing for p in chosen], _POINTS_NAMED, uncut) for chosen in (
        [p for p in long if p.in_plan], [p for p in long if not p.in_plan], [p for p in long if p.needed_by]))
    return _strand("open points", POINTS_MAX, [
        texts.open_points_header(" · ".join(counts)),
        *_rows([*(p for p in found.earlier if p.needed_by), *found.here], found.since, uncut),
        f"  {texts.open_points_long(planned, passed_by, needed)}" if long else ""])


def _taken_up(d: TypeDescriptor, facts: Facts, held: SittingRecord, next_line: Optional[str],
              uncut: bool) -> Tuple[Tuple[str, ...], Tuple[Strand, ...]]:
    """The open points the open sitting's plan works on, by id, and their strand. One answered in this sitting stands
    with its answers and not here, so nothing is said twice."""
    standing = facts.standing
    if d.open_points is None or standing is None:
        return (), ()
    found, view = open_points(d, facts, next_line), _toward(d, facts, standing, held.line)
    if found is None:
        return (), _strand("open points", POINTS_MAX, [texts.OPEN_POINTS_UNREAD])
    told = d.named.here(view) if view is not None else frozenset()
    shown = [p for p in (*found.here, *found.earlier) if p.thing in (standing.touched or ()) and p.thing not in told]
    return tuple(p.thing for p in shown), _strand("open points", POINTS_MAX, [
        texts.open_points_inside(_word(d, held)), *_rows(shown, found.since, uncut)]) if shown else ()


# ----------------------------------------------------------------------------- the last sittings


def _record(d: TypeDescriptor, held: SittingRecord, uncut: bool, ids: bool) -> List[str]:
    """What a sitting's record holds, in the order its box declares the fields, but for how it ended (`_ended`) and what
    its type says itself (`Box.by_code`); its lists of ids only with `ids`."""
    shown = []
    for spec in (f for b in d.boxes if b.id == held.box for f in b.record_fields
                 if f.name not in (NEXT_LINE_FIELD, b.ending_field, *b.by_code) and (ids or f.kind is not FieldKind.IDS)):
        value = held.record.get(spec.name)
        if value not in (None, "", (), []):
            text = (", ".join(map(str, value)) if isinstance(value, (list, tuple))
                    else _clip(str(value), _TEXT_CAP, uncut) if spec.kind is FieldKind.TEXT else str(value))
            shown.append(f"{spec.name.replace('_', ' ')} {text}")
    return shown


def _ended(held: SittingRecord) -> str:
    """How a sitting ended, once: what cut it off says that it is partial."""
    if held.outcome in (None, Outcome.UNKNOWN):
        return "outcome unknown"
    cut_off = _CUT_OFF.get(held.closed_by or "") if held.outcome is Outcome.PARTIAL else None
    return cut_off or held.outcome.value


def _went(held: SittingRecord, uncut: bool) -> str:
    """How the parts of its plan stood at the end; "" for a sitting with none."""
    return state_line(held.plan, held.state, 0 if uncut else _PART_CAP) if held.plan is not None else ""


def _line_of(held: SittingRecord, standing: Optional[Standing], uncut: bool) -> str:
    """The line a sitting ran, by its words and the id it has now (module docstring); the id alone for the line at hand,
    whose words stand above; the id it had when its version of the plan was not read."""
    if not isinstance(held.line, SittingLine):
        return str(held.line)
    fields = standing.fields_of(held.line) if standing is not None else None
    if standing is None or fields is None:
        return held.line.line
    now, words = standing.id_now(held.line), str(fields.get("what") or "")
    if now is not None and standing.line is not None and now == standing.id_now(standing.line):
        return now
    return " ".join(p for p in (now or "", _name(words, uncut) if words else "",
                                "" if now else "(more than one line has these words)" if standing.held_now(held.line)
                                else "(not in the plan in force)") if p)


def _beside(d: TypeDescriptor, facts: Facts, line: Union[SittingLine, str], name: str) -> str:
    """`name` of a plan line with what the type says beside it (`Views.beside_line`)."""
    note = d.views.beside_line(facts, line) if isinstance(line, SittingLine) else ""
    return f"{name} ({note})" if note else name


def last_sittings(d: TypeDescriptor, facts: Facts, uncut: bool, ids: bool = True) -> Tuple[Strand, ...]:
    standing = facts.standing
    first = facts.day - timedelta(days=RECENT_DAYS) if standing is None else standing.since
    held = sorted((s for s in (facts.recent_sittings if standing is None else standing.sittings)
                   if s.status is SittingStatus.CLOSED and s.closed_at is not None),
                  key=lambda s: (s.performed_on, s.closed_at), reverse=True)[:LAST_SITTINGS]
    if held:
        pages = dict.fromkeys(f"client/sittings/{s.performed_on:%Y-%m}.md" for s in held)
        rows = [_joined([f"  {_day(s.performed_on)}", _beside(d, facts, s.line, _line_of(s, standing, uncut)), _ended(s), _went(s, uncut),
                         *_record(d, s, uncut, ids)])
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
    held = any(s.performed_on == facts.day and not s.by_code_alone for s in facts.sittings)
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


def life(facts: Facts, uncut: bool, ahead_only: bool = False) -> Tuple[Strand, ...]:
    dated = sorted(((v.fields["date"], attribute, v.key or "", quoted(_said(v), uncut))
                    for attribute in (GOALS_ATTR, SITUATIONS, EVENTS) for v in _open(facts.values.get(attribute, ()))
                    if isinstance(v.fields.get("date"), date)
                    and v.fields.get("outcome") in (None, "", GoalOutcome.OPEN.value)))
    ahead = [f"- {when.isoformat()} {attribute} {key} ({_ahead(facts, when)}): {words}"
             for when, attribute, key, words in dated if when >= facts.day]
    over = [f"{_day(when)} {key} {words}" for when, _, key, words in reversed(dated) if when < facts.day]
    lines = [*ahead, *_moves(facts),
             f"- over, no outcome recorded: {_some(over, _OVER_NAMED, uncut)}" if over and not ahead_only else ""]
    return _strand("coming up", LIFE_MAX, [texts.COMING_UP, *lines]) if any(lines) else ()


def _wanted(facts: Facts) -> List[ValueRecord]:
    """The open wishes on how to be coached, the newest first: when they outgrow the line it is the oldest that go."""
    return sorted(_open(facts.values.get(HOW_COACHED, ())), key=lambda v: (v.envelope.on, v.envelope.at), reverse=True)


def _with_client(wanted: Sequence[ValueRecord], beside: Sequence[str], uncut: bool) -> Tuple[Strand, ...]:
    """How the client wants to be coached, each wish whole, and `beside`, what else the line says."""
    opening = f"{texts.WITH_CLIENT} → client/about.md · wants to be coached: " if wanted else f"{texts.WITH_CLIENT} · "
    said = [f"{w.key} {whole_words(_said(w), uncut)}" for w in wanted]
    return _row("with the client", HOW_MAX, opening, [*said, *beside], " · ")


def wishes(facts: Facts, uncut: bool) -> Tuple[Strand, ...]:
    return _with_client(_wanted(facts), (), uncut)


def how(facts: Facts, uncut: bool) -> Tuple[Strand, ...]:
    engagement = facts.value(ENGAGEMENT)
    felt = [f"engagement {quoted(_said(engagement), uncut)}"] if engagement is not None else []
    return _with_client(_wanted(facts), felt, uncut)


def asked_for(facts: Facts, uncut: bool) -> Tuple[Strand, ...]:
    """What the client asked to work on and has no day in `life`: one line, the newest first of each; an entry that ended
    or has its outcome is gone. A request is shown whole, or by its id alone when the others leave no room for it."""
    def held(attribute: str) -> List[ValueRecord]:
        return sorted((v for v in _open(facts.values.get(attribute, ())) if _said(v) and not v.fields.get("outcome")),
                      key=lambda v: (v.envelope.on, v.envelope.at), reverse=True)
    requests = held(REQUESTS)
    undated = [v for v in held(SITUATIONS) if not isinstance(v.fields.get("date"), date)]
    groups = []
    if undated:
        groups.append("situations with no day: " + _some([f"{v.key} {_name(_said(v), uncut)}" for v in undated],
                                                         _ASKED_NAMED, uncut))
    if liked := [f"{v.key} {_clip(_said(v), _LIKED_CAP, uncut)}" for v in held(INTERESTS)]:
        groups.append("interests: " + _some(liked, _LIKED_NAMED, uncut))
    if requests:
        named = requests if uncut else requests[:_ASKED_NAMED]
        more = f" · {len(requests) - len(named)} more" if len(requests) > len(named) else ""
        room = ASKED_MAX - 1 - len("; ".join([f"{texts.ASKED_FOR} · requests: {more}", *groups]))
        groups.insert(0, f"requests: {_whole_or_named(named, room, uncut)}{more}")
    return _row("asked for", ASKED_MAX, f"{texts.ASKED_FOR} · ", groups, "; ")


# ----------------------------------------------------------------------------- a sitting open


def _word(d: TypeDescriptor, held: SittingRecord) -> str:
    declared = next((b.plan for b in d.boxes if b.id == held.box), None)
    return declared.word if declared is not None else "sitting"


def _line_name(held: SittingRecord) -> str:
    return held.line.line if isinstance(held.line, SittingLine) else str(held.line)


def _plan(d: TypeDescriptor, held: SittingRecord, uncut: bool, zone: str) -> Tuple[Strand, ...]:
    """The sitting's plan, whole; of one that has none though its type keeps them, that it has none: code opened it, and the
    coach may still give it one."""
    if held.plan is None:
        keeps = any(b.plan is not None for b in d.boxes if b.id == held.box)
        return (Strand((texts.sitting_unplanned(_word(d, held), _line_name(held)),)),) if keeps else ()
    head = texts.sitting_plan_header(_word(d, held), _line_name(held), clock_words(held.plan.at, zone))
    return (Strand((head, *plan_words(held.plan, lambda text: whole_words(text, uncut),
                                      lambda at: clock_words(at, zone)))),)


def _stands(d: TypeDescriptor, held: SittingRecord, lacks: Mapping[str, str], uncut: bool, zone: str) -> Tuple[Strand, ...]:
    """How the parts of its plan stand, as the coach said it last; `lacks` as `state_rows` takes it."""
    if held.plan is None:
        return ()
    state = held.state
    at, missed = (clock_words(when, zone) if when is not None else ""
                  for when in ((state.at, state.missed) if state is not None else (None, None)))
    head = texts.sitting_state_header(_word(d, held), at, missed, state.unread if state is not None else ())
    return (Strand((head, *(state_rows(held.plan, state, lacks, 0 if uncut else _PART_CAP) if at else ()))),)


def _due(held: SittingRecord, uncut: bool) -> Tuple[Strand, ...]:
    """The key and the parts due, with the words that read when the last value did not, or not whole; a page (`uncut`) is
    no answer, so it asks for none."""
    if held.plan is None or uncut:
        return ()
    unread = held.state is not None and (held.state.missed is not None or bool(held.state.unread))
    return (Strand((texts.sitting_state_due([p.id for p in held.plan.parts_now], unread),)),)


def _answerable(named: NamedThings, facts: Facts, ids: Iterable[str]) -> Tuple[str, ...]:
    """`ids` without those no evidence answers: the client's own entries, and what the type answers in its own ledger."""
    entries = {v.key for name in (GOALS_ATTR, SITUATIONS, EVENTS, REQUESTS) for v in facts.values.get(name, ())}
    return tuple(i for i in dict.fromkeys(ids) if i not in entries
                 and not (named.own_ledger is not None and named.own_ledger(i)))


def _lacks(d: TypeDescriptor, facts: Facts, held: SittingRecord, uncut: bool) -> Dict[str, str]:
    """Of each part of its plan, the ids it works on when none of them was answered in the sitting."""
    view = _toward(d, facts, facts.standing, held.line) if held.plan is not None and d.named.answers else None
    if view is None or held.plan is None:
        return {}
    here = d.named.here(view)
    asked = {p.id: _answerable(d.named, facts, p.ids) for p in held.plan.parts_now}
    return {part: ", ".join([*ids[:len(ids) if uncut else _LACKS_NAMED],
                             *([f"{len(ids) - _LACKS_NAMED} more"] if len(ids) > _LACKS_NAMED and not uncut else [])])
            for part, ids in asked.items() if ids and not here & set(ids)}


def sitting(d: TypeDescriptor, facts: Facts, held: SittingRecord, next_line: Optional[str], uncut: bool,
            zone: str, plan: bool = True) -> Tuple[Strand, ...]:
    named, standing = d.named, facts.standing
    fields: Fields = {}
    if isinstance(held.line, SittingLine):
        fields = (standing.fields_of(held.line) if standing is not None else None) or {}
    ids = tuple(dict.fromkeys((*named.ids(fields),
                               *(_answerable(named, facts, held.plan.touches) if held.plan is not None else ()))))
    open_ids, taken_up = _taken_up(d, facts, held, next_line, uncut)
    ids = tuple(i for i in ids if i not in open_ids)
    asked = standing is not None and bool(ids and named.answers)
    first = _joined([f"{texts.OPEN_SITTING} {held.envelope.id}", f"line {_line_name(held)}",
                     f"opened {clock_words(held.opened_at, zone)}", *_words(fields, uncut, named.line_fields if asked else ()),
                     d.views.beside_line(facts, held.line) if isinstance(held.line, SittingLine) else ""])
    answers = (f"  {_by_answer(d, facts, standing, ids, True, held.line)}"
               f"{_look_up(named, f'client/evidence/{facts.day:%Y-%m}.md')}" if standing is not None and asked else "")
    left_behind = _untaken(d, facts, standing, [i for i in ids if i in named.ids(fields)])[1] if asked else ""
    stated = (_plan(d, held, uncut, zone), _stands(d, held, _lacks(d, facts, held, uncut), uncut, zone),
              _due(held, uncut)) if plan else ((), (), ())
    turns = (turns_line(held.plan, held.state, held.message_parts)
             if plan and held.plan is not None and not uncut else "")
    return (*stated[0], Strand((first,)), *stated[1], *((Strand((turns,)),) if turns else ()),
            *_strand("this sitting", LINE_MAX, [answers, f"  {left_behind}" if left_behind else ""]), *taken_up, *stated[2])


def reviewed(d: TypeDescriptor, facts: Facts, uncut: bool, zone: str) -> Tuple[Strand, ...]:
    """The sitting of the call's day with a plan, open or closed; nothing on a day without one. The review's read holds no
    answers, and a line says so. It is asked how the parts stand of an open one alone (`sitting_state.py`)."""
    held = stated_sitting(facts.sittings, facts.day)
    if held is None:
        return ()
    ended = [f"closed {clock_words(held.closed_at, zone)}", _ended(held)] if held.closed_at is not None else ["open"]
    first = _joined([f"{texts.DAY_SITTING} {held.envelope.id}", f"line {_line_name(held)}", *ended])
    return (*_plan(d, held, uncut, zone), Strand((first, texts.DAY_ANSWERS_UNREAD)), *_stands(d, held, {}, uncut, zone),
            *(_due(held, uncut) if held.closed_at is None else ()))


def last_held(d: TypeDescriptor, held: SittingRecord, uncut: bool, zone: str) -> Tuple[Strand, ...]:
    """A sitting that has ended, with its plan and how the parts stood. The day stands first: the plan's own heading names
    a time alone, and the sitting may be of another day than the reader's."""
    closed = f"closed {clock_words(held.closed_at, zone)}" if held.closed_at is not None else "not closed"
    first = _joined([f"{texts.LAST_SITTING.format(word=_word(d, held).upper())} {held.envelope.id}", _day(held.performed_on),
                     f"line {_line_name(held)}", f"opened {clock_words(held.opened_at, zone)}", closed, _ended(held)])
    return (Strand((first,)), *(_plan(d, held, uncut, zone) if held.plan is not None else ()),
            *_stands(d, held, {}, uncut, zone))
