"""What Learning's counted cards share (COACHING_PLATFORM_RFC §5.5.4, §5.6.1): how long a fact stands, and the learner's
answers by thing and by day. Pure.

**How long a fact stands.** A fact of the records may hold for years, and a card that never goes hides the others. So a
card's fact has a day it began on, and the card stands from it for a while only:

| Kind of fact | Stands | Constant |
|---|---|---|
| an event of the course, or what the answers show | on the day it began, then on lesson days, two weeks long | `STANDS` |
| something that has not happened for weeks | on lesson days, for a week each time the weeks are full again | `COMES_BACK` |
| the learner's own day, or a second lesson missed | three days, whatever they hold | `FRESH` |

A *lesson day* is a day with a lesson open, or one agreed for a lesson while none was held on it (`lesson_day`). So a
message that only answers the daily words, on a day between two lessons, brings none of the course's cards; nor does a
phrase saved on such a day, for which code opened a lesson nobody held (`SittingRecord.by_code_alone`): no card counts it.
A day inside a pause is none either.

**A break** is a pause, or more than `GONE` days without a lesson. Weeks of silence are counted from its end, and a fall is
said only of two results with no break between. On the first evenings after an absence (`returning`) no card judges: not
what the answers show, not a check, not a look back (`coach-pause-return` says why).

**The answers** are the verdicts and the errors of the look-back, which a chat's start reads already (`PointsRead`), by
thing (a course item, or a typical mistake that belongs to none: `by_item`) and skill, one result a day: a day with a miss is a day it was missed. What
was answered of a thing until the day the tutor let it go (`let_go`) is left out, which ends every card about it. Speech
is what a call's text holds and writing what the learner typed (`vocabulary.yaml`, `sources_by`).

Public interface:
    counted(kind, since=None, subject="", **fields) -> RankedCard       what a card kind of Learning's found
    STANDS, COMES_BACK, FRESH, GONE, LESSONS_BACK
    said_day(day) -> str                    a day as a fact says it
    held(sittings) -> those somebody held
    open_lesson(facts) -> Optional[SittingRecord]
    lesson_day(facts) -> bool
    back_on(facts) -> Optional[date]        the day the last break ended: a pause, or `GONE` days without a lesson
    broken_since(facts, day) -> bool        whether a break lies between `day` and today
    returning(facts) -> bool                away for more than `GONE` days, and not yet more than `LESSONS_BACK` lessons since
    course_start(facts) -> Optional[date]   its first lesson, or its first unit when the lessons read do not reach back
    whole(facts) -> bool                    whether what was read reaches back to the course's first day
    times(count, word) -> str               "1 day", "2 days"
    away(facts, day) -> str                 "today", "in 1 day", "in 3 days"
    undecided(facts, *names) -> the entries with a day and no outcome yet, each with its day, the earliest first
    let_go(facts) -> the day each thing was let go on, by thing
    stands(facts, since, days=STANDS) -> bool
    fresh(facts, since) -> bool
    round_day(facts, since, every) -> Optional[date]        the last day on which `every` days were full again
    evidence(facts, *kinds) -> Optional[records, oldest first]          None: not read
    Track(thing, skill, days)               .right, .wrong, .last, .missed_last
    by_item(facts, mistaken) -> Facts       a typical mistake counted under its course item
    tracks(facts) -> Tuple[Track, ...]
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Any, Dict, Final, Iterable, Mapping, Optional, Tuple

from ...coaching.api import (LOOKBACK_DAYS, EntryStatus, EvidenceRecord, Facts, RankedCard, SittingRecord, ValueRecord,
                             agreed_days, span_end)
from .learning_signal import SIGNAL_CARDS, SignalKind
from .vocabulary import ERROR, PACKAGE, VERDICT

STANDS: Final[int] = 14
COMES_BACK: Final[int] = 7
FRESH: Final[int] = 3
GONE: Final[int] = 28                   # longer without a lesson is an absence (`coach-pause-return`)
LESSONS_BACK: Final[int] = 2            # the lessons after which a return is concluded (the same text)


def counted(kind: SignalKind, since: Optional[date] = None, subject: str = "", /, **fields: Any) -> RankedCard:
    return RankedCard(f"{PACKAGE}:{kind.value}", SIGNAL_CARDS[kind], fields, subject, since)


def said_day(day: date) -> str:
    return f"{day.strftime('%a')} {day.isoformat()}"


def held(sittings: Iterable[SittingRecord]) -> Tuple[SittingRecord, ...]:
    return tuple(s for s in sittings if not s.by_code_alone)


def open_lesson(facts: Facts) -> Optional[SittingRecord]:
    now = facts.standing.open_sitting if facts.standing is not None else None
    return now if now is not None and not now.by_code_alone else None


def lesson_day(facts: Facts) -> bool:
    """A day a pause covers is none, whatever weekday was agreed."""
    return open_lesson(facts) is not None or bool(agreed_days(facts, facts.day, facts.day)) and not held(facts.sittings)


def times(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def away(facts: Facts, day: date) -> str:
    left = (day - facts.day).days
    return f"in {times(left, 'day')}" if left else "today"


def undecided(facts: Facts, *names: str) -> Tuple[Tuple[date, ValueRecord], ...]:
    return tuple(sorted(((v.fields["date"], v) for name in names for v in facts.values.get(name, ())
                         if isinstance(v.fields.get("date"), date) and v.status != EntryStatus.ENDED.value
                         and not str(v.fields.get("outcome") or "").strip()), key=lambda dated: dated[0]))


def _lesson_days(facts: Facts) -> Tuple[date, ...]:
    """The days with a lesson held or open, as far as read; else the day of the last one closed, however long ago. Of a
    course older than the look-back the first day read stands before them: the lesson before an absence as long as the
    look-back is not read any more, and the first one back must not pass for the course's first."""
    points = facts.standing.points if facts.standing is not None else None
    lessons = held((*facts.recent_sittings, *(points.sittings if points is not None else ())))
    days = {s.performed_on for s in lessons}
    if not days:
        return (facts.last_sitting_on,) if facts.last_sitting_on is not None else ()
    return tuple(sorted(days if points is None or whole(facts) else {points.since, *days}))


def _back_from_absence(facts: Facts) -> Optional[date]:
    """The first lesson after the last stretch of more than `GONE` days without one, today when none was held since. A
    project closed and opened again leaves no pause in the records; this stretch is all that tells of it."""
    days = _lesson_days(facts)
    later = (*days[1:], facts.day)
    return max((after for before, after in zip(days, later) if (after - before).days > GONE), default=None)


def back_on(facts: Facts) -> Optional[date]:
    ends = [min(span_end(s) or facts.day, facts.day) for s in facts.spans if s.start <= facts.day]
    absence = _back_from_absence(facts)
    return max([*ends, *([absence] if absence is not None else [])], default=None)


def broken_since(facts: Facts, day: date) -> bool:
    back = back_on(facts)
    return back is not None and back > day


def returning(facts: Facts) -> bool:
    """The first evenings back. What fails then looks worse than it is, and checks and a look back wait."""
    back = _back_from_absence(facts)
    return back is not None and sum(1 for day in _lesson_days(facts) if day >= back) <= LESSONS_BACK


def whole(facts: Facts) -> bool:
    points = facts.standing.points if facts.standing is not None else None
    return points is not None and points.since > facts.day - timedelta(days=LOOKBACK_DAYS)


def course_start(facts: Facts) -> Optional[date]:
    """A day that stays the same as the course goes on, so that weeks counted from it come round."""
    points = facts.standing.points if facts.standing is not None else None
    if points is None:
        return None
    if whole(facts):
        return min((s.performed_on for s in held(points.sittings)), default=None)
    return points.units[0].envelope.on if points.units else None


def stands(facts: Facts, since: date, days: int = STANDS) -> bool:
    gone = (facts.day - since).days
    return gone == 0 or (0 < gone < days and lesson_day(facts))


def fresh(facts: Facts, since: date) -> bool:
    return 0 <= (facts.day - since).days < FRESH


def round_day(facts: Facts, since: date, every: int) -> Optional[date]:
    """None on a day that is no lesson day: nothing happened on the day the weeks are full."""
    full = (facts.day - since).days // every
    return since + timedelta(days=full * every) if full > 0 and lesson_day(facts) else None


def evidence(facts: Facts, *kinds: str) -> Optional[Tuple[EvidenceRecord, ...]]:
    extra = facts.standing.extra if facts.standing is not None else None
    if extra is None or set(kinds) & set(extra.unread):
        return None
    return tuple(sorted((e for kind in kinds for e in extra.evidence.get(kind, ())),
                        key=lambda e: (e.envelope.on, e.envelope.at)))


@dataclass(frozen=True)
class Track:
    """The answers on one thing in one skill, a result a day, oldest first: True for a day without a miss."""

    thing: str
    skill: str
    days: Tuple[Tuple[date, bool], ...]

    @property
    def right(self) -> Tuple[date, ...]:
        return tuple(day for day, well in self.days if well)

    @property
    def wrong(self) -> Tuple[date, ...]:
        return tuple(day for day, well in self.days if not well)

    @property
    def last(self) -> date:
        return self.days[-1][0]

    @property
    def missed_last(self) -> bool:
        return not self.days[-1][1]


def let_go(facts: Facts) -> Dict[str, date]:
    """The day each thing was let go on, the latest when more than once."""
    found: Dict[str, date] = {}
    for v in facts.values.get("let_go", ()):
        if v.status != EntryStatus.ENDED.value:
            thing = str(v.fields.get("thing"))
            found[thing] = max(found.get(thing, v.envelope.on), v.envelope.on)
    return found


def by_item(facts: Facts, mistaken: Mapping[str, str]) -> Facts:
    """`facts` with every error that names a typical mistake alone counted under the course item the mistake belongs to
    (`mistaken`: `CourseThings.mistaken_items`), so that one form missed under two names is one thing. One that belongs to no
    item is followed as itself."""
    standing = facts.standing
    extra = standing.extra if standing is not None else None
    if standing is None or extra is None or not extra.evidence.get(ERROR):
        return facts

    def named(e: EvidenceRecord) -> EvidenceRecord:
        item = mistaken.get(str(e.fields.get("mistake") or ""))
        return replace(e, fields={**e.fields, "item": item}) if item and not e.fields.get("item") else e

    errors = tuple(map(named, extra.evidence[ERROR]))
    return replace(facts, standing=replace(standing, extra=replace(extra, evidence={**extra.evidence, ERROR: errors})))


def tracks(facts: Facts) -> Tuple[Track, ...]:
    found: Dict[Tuple[str, str], Dict[date, bool]] = {}
    gone = let_go(facts)
    for e in evidence(facts, VERDICT, ERROR) or ():
        thing = str(e.fields.get("item") or e.fields.get("mistake") or "")
        if not thing or e.envelope.on <= gone.get(thing, date.min):
            continue
        well = e.evidence_kind == VERDICT and e.fields.get("verdict") == "right"
        days = found.setdefault((thing, str(e.fields.get("skill") or "")), {})
        days[e.envelope.on] = days.get(e.envelope.on, True) and well
    return tuple(Track(thing, skill, tuple(days.items())) for (thing, skill), days in found.items())
