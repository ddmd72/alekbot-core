"""The code views of a project's `state.md` and the Leitner step (PROJECT_CHANNELS_RFC §5.7). Pure: stdlib only.

Anything derived from dates or counts is computed by code, never carried as model text: the Passport, the Due view
per type, Case's Gaps and Learning's Recurring mistakes, and the box, due date and lapses of a review item. The fold
(`project_fold.apply_fold`) reads the items and registry records, calls these functions and writes their text into
the sections marked as views; nothing here parses a file. A record or item is `(id, {field: value})`, an empty field
an empty string.

Choices the RFC leaves to code, fixed here: a milestone is near within `GOAL_NEAR_DAYS` of its target, a deadline
within `CASE_NEAR_DAYS`; a recurring check is due on its last date plus its cadence (`2w`, `1m`: calendar months),
or at once when never done; an item whose status is in `CLOSED_ITEM_STATUSES` is never due. A Goal's Waiting for
entry is due from its chase day (`next_check`) on, with no lead time: the owner's own commitments and the waits to
chase come up on their day, in the same view as the milestones. Leitner: boxes 1 to
`len(LEITNER_INTERVALS_DAYS)`; a pass moves up one box, a partial keeps the box, a fail goes back to box 1 and counts
a lapse; the next due date is the review date plus the new box's interval. A chronology gap is a stretch of more than
`CASE_GAP_DAYS` between two consecutive event dates. A view with nothing to show holds one line saying so.

The module holds several small types of one concept (the code views) on purpose, waiving the one-public-class rule.
"""
import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from typing import List, Mapping, Optional, Sequence, Tuple

from .project_template import ProjectType, cadence_parts, parse_iso_date

Record = Tuple[str, Mapping[str, str]]

LEITNER_INTERVALS_DAYS: Tuple[int, ...] = (1, 3, 7, 14, 30)
REVIEW_RESULTS = ("pass", "partial", "fail")
GOAL_NEAR_DAYS = 14
CASE_NEAR_DAYS = 14
CASE_GAP_DAYS = 30
DEFAULT_REVIEW_WINDOW_DAYS = 0
DEFAULT_LEECH_LAPSES = 4
CLOSED_ITEM_STATUSES = ("done", "dropped", "closed")
REPEATED_MISTAKE_TIMES = 2

NOTHING_DUE = "Nothing due."
NO_GAPS = f"No gap of more than {CASE_GAP_DAYS} days between events."
NO_RECURRING_MISTAKES = "No recurring mistakes and no item marked for rework."


@dataclass(frozen=True)
class DueEntry:
    """One thing near or past its date: the item or record id, what it is, and the date."""

    item_id: str
    what: str
    when: date


@dataclass(frozen=True)
class LeitnerFields:
    """The code-owned fields of a review item after one review."""

    box: int
    due: date
    lapses: int


@dataclass(frozen=True)
class PassportFacts:
    """What the Passport shows: the project, its type and proposed status, the fold date, item counts per itemised
    section (heading, count) and the Due entries."""

    name: str
    project_type: Optional[ProjectType]
    status: Optional[str]
    fold_date: date
    item_counts: Sequence[Tuple[str, int]]
    due: Sequence[DueEntry]


def add_cadence(day: date, count: int, unit: str) -> date:
    """`day` plus a cadence: days (`d`), weeks (`w`) or calendar months (`m`, the day clamped to the month's end)."""
    if unit == "d":
        return day + timedelta(days=count)
    if unit == "w":
        return day + timedelta(weeks=count)
    months = day.month - 1 + count
    year, month = day.year + months // 12, months % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def due_entries(project_type: Optional[ProjectType], items: Sequence[Record], reviews: Sequence[Record], on: date, *,
                review_window_days: int = DEFAULT_REVIEW_WINDOW_DAYS, waits: Sequence[Record] = ()) -> List[DueEntry]:
    """The Due view's entries on `on`, by date: the type's items (Goal milestones near or past their target, Case
    deadlines near or past, Area recurring checks due or overdue; Work has none), the waits whose chase day has come
    (`waits`: a Goal's Waiting for, `who · what · since · next_check`; one without a chase day is never listed) and the
    review items due within the window. `items` are the type's source section's items; unreadable dates are skipped
    (the fold checks them)."""
    entries: List[DueEntry] = []
    for item_id, fields in waits:
        when = parse_iso_date(fields.get("next_check", ""))
        if when is not None and when <= on:
            who, what = fields.get("who", ""), fields.get("what", "")
            entries.append(DueEntry(item_id, f"{who}: {what}" if who and what else who or what, when))
    if project_type is ProjectType.GOAL:
        entries += _dated(items, "milestone", "target", on + timedelta(days=GOAL_NEAR_DAYS))
    elif project_type is ProjectType.CASE:
        entries += _dated(items, "what", "date", on + timedelta(days=CASE_NEAR_DAYS))
    elif project_type is ProjectType.AREA:
        for item_id, fields in items:
            when = _next_check(fields, on)
            if when is not None and when <= on:
                entries.append(DueEntry(item_id, fields.get("what", ""), when))
    limit = on + timedelta(days=review_window_days)
    for item_id, fields in reviews:
        when = parse_iso_date(fields.get("due", ""))
        if when is not None and when <= limit:
            entries.append(DueEntry(item_id, fields.get("item", ""), when))
    return sorted(entries, key=lambda entry: (entry.when, entry.item_id))


def _dated(items: Sequence[Record], what: str, date_field: str, limit: date) -> List[DueEntry]:
    found: List[DueEntry] = []
    for item_id, fields in items:
        when = parse_iso_date(fields.get(date_field, ""))
        if when is not None and when <= limit and fields.get("status", "") not in CLOSED_ITEM_STATUSES:
            found.append(DueEntry(item_id, fields.get(what, ""), when))
    return found


def _next_check(fields: Mapping[str, str], on: date) -> Optional[date]:
    cadence = cadence_parts(fields.get("cadence", ""))
    if cadence is None:
        return None
    last = fields.get("last_done", "")
    if not last:
        return on
    last_day = parse_iso_date(last)
    return add_cadence(last_day, *cadence) if last_day is not None else None


def distance(when: date, on: date) -> str:
    """`today`, `in N days` or `N days overdue`."""
    days = (when - on).days
    if days == 0:
        return "today"
    unit = "day" if abs(days) == 1 else "days"
    return f"in {days} {unit}" if days > 0 else f"{-days} {unit} overdue"


def render_due(entries: Sequence[DueEntry], on: date) -> str:
    """The Due section: one line per entry (`MS1 · Milestone one · 2026-11-05 · in 3 days`), or one line of none."""
    if not entries:
        return NOTHING_DUE
    return "\n".join(f"{e.item_id} · {e.what or '-'} · {e.when.isoformat()} · {distance(e.when, on)}"
                     for e in entries)


def render_passport(facts: PassportFacts) -> str:
    """The Passport section: name, type, status, last fold, open items per section, what is due and the nearest date."""
    total = sum(count for _, count in facts.item_counts)
    counts = ", ".join(f"{heading} {count}" for heading, count in facts.item_counts if count)
    lines = [
        f"name: {facts.name}",
        f"type: {facts.project_type.value if facts.project_type else '-'}",
        f"status: {facts.status or '-'}",
        f"last fold: {facts.fold_date.isoformat()}",
        f"open items: {total}" + (f" ({counts})" if counts else ""),
    ]
    if facts.due:
        nearest = facts.due[0].when
        lines.append(f"due: {len(facts.due)}, nearest {nearest.isoformat()} ({distance(nearest, facts.fold_date)})")
    else:
        lines.append("due: nothing")
    return "\n".join(lines)


def chronology_gaps(events: Sequence[Record], min_days: int = CASE_GAP_DAYS) -> List[Tuple[date, date]]:
    """The stretches of more than `min_days` between consecutive event dates of a chronology."""
    days = sorted({d for _, fields in events if (d := parse_iso_date(fields.get("event_date", ""))) is not None})
    return [(a, b) for a, b in zip(days, days[1:]) if (b - a).days > min_days]


def render_gaps(gaps: Sequence[Tuple[date, date]]) -> str:
    """The Gaps section: one line per gap, or one line of none."""
    if not gaps:
        return NO_GAPS
    return "\n".join(f"{a.isoformat()} to {b.isoformat()}: no events for {(b - a).days} days" for a, b in gaps)


def render_recurring_mistakes(mistakes: Sequence[Record], reviews: Sequence[Record], *,
                              leech_lapses: int = DEFAULT_LEECH_LAPSES) -> str:
    """The Recurring mistakes section: open mistakes seen `REPEATED_MISTAKE_TIMES` times or more, then review items
    with `leech_lapses` lapses or more, marked for rework (an Anki leech is taken out and reworked, not shown again)."""
    lines: List[str] = []
    for mistake_id, fields in mistakes:
        times = _int(fields.get("times_seen", ""))
        if fields.get("status") == "open" and times is not None and times >= REPEATED_MISTAKE_TIMES:
            rule = fields.get("prevention_rule", "")
            lines.append(f"{mistake_id} · {fields.get('what') or '-'} · seen {times}" + (f" · {rule}" if rule else ""))
    for item_id, fields in reviews:
        lapses = _int(fields.get("lapses", ""))
        if lapses is not None and lapses >= leech_lapses:
            lines.append(f"{item_id} · {fields.get('item') or '-'} · lapses {lapses} · rework")
    return "\n".join(lines) if lines else NO_RECURRING_MISTAKES


def _int(text: str) -> Optional[int]:
    return int(text) if text.isascii() and text.isdigit() else None


def leitner_step(box: int, lapses: int, result: str, reviewed_on: date) -> LeitnerFields:
    """One review's effect: a pass moves the item up a box (the top box keeps it), a partial keeps it, a fail sends it
    to box 1 and counts a lapse; due = the review date plus the new box's interval. Raises ValueError on a result
    other than pass, partial or fail, or a box outside 1..len(LEITNER_INTERVALS_DAYS)."""
    top = len(LEITNER_INTERVALS_DAYS)
    if not 1 <= box <= top:
        raise ValueError(f"box {box} is outside 1..{top}")
    if result == "pass":
        box = min(box + 1, top)
    elif result == "fail":
        box, lapses = 1, lapses + 1
    elif result != "partial":
        raise ValueError(f"review result {result!r} is not one of {list(REVIEW_RESULTS)}")
    return LeitnerFields(box=box, due=reviewed_on + timedelta(days=LEITNER_INTERVALS_DAYS[box - 1]), lapses=lapses)
