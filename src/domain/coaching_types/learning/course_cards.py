"""The cards of where a course stands: a unit planned, opened and closed, a lesson begun and ending, the days agreed and
missed, the learner's own dates (`cards.py` has the table: when each stands, and when it is over). Pure.

What the records hold is what a card says. A final task stands in a unit plan's prose, so code does not know whether it
is chosen: it knows that a unit is over and no plan stands for the one after it, which is the hour of both choices, the
theme and the task. How well a unit went is the result the tutor recorded. A lesson nears its end when the tutor's own
word on its parts leaves one open or none; code knows no hour for it.

Public interface: each takes the `Facts` and gives what `CardKind.evaluate` may give, of its own `SignalKind`
    unit_managed, unit_failed, theme_open, last_task_open, unit_opens, lesson_begins, homework_waits, lesson_ends, new_form,
    new_words,
    time_to_judge, no_gain, first_weeks, look_back, no_rhythm, talk_ahead, day_passed, life_quiet, lessons_missed,
    nudge_unanswered, known_there_only
    NewForm(things)                  `new_form` over what the packs know
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Dict, Final, FrozenSet, List, Mapping, Optional, Tuple

from ...code_signal import signal_value
from ...coaching.api import (RAN_FIELD, CheckProgress, DayRow, Facts, PartStands, PlanPart, RankedCard, SittingLine,
                             SittingRecord, ValueRecord, agreed_days, covers)
from .card_facts import (COMES_BACK, FRESH, GONE, away, back_on, counted, course_start, evidence, fresh, lesson_day, let_go, open_lesson,
                         returning, round_day, said_day, stands, times, undecided, whole)
from .card_facts import held as held_of
from .item_clock import on_hold
from .learning_signal import MAX_FACTS_PER_KIND, SIGNAL_CARDS, SignalKind
from .learning_signal_finders import known_words
from .lesson_rule import CUT_SHORT, CourseThings, item_labels
from .pages import WORDS_LEDGER
from .call_evidence import before_review
from .strands import WORKED, call_reviewed, homework_words, owing_lesson, waiting_homework
from .topic_map import BLOCK_FIELD
from .vocabulary import CAN_DO_ATTEMPT, CHECK_TASK, ERROR, ITEM_LABEL, TASK_STEP, VERDICT
from .word_lists import word_records
from .word_schedule import DueWord, WordResult

FIRST_LESSONS: Final[Tuple[int, int]] = (3, 5)  # the lessons at which nobody has asked yet how it suits
UNITS_TO_REVIEW: Final[int] = 2                 # what the review's own text counts (`coach-review`)
DAYS_TO_REVIEW: Final[int] = 56
QUIET_LIFE: Final[int] = 21                     # days without a word of the learner's own life
MISSED: Final[int] = 2                          # agreed lessons in a row
LESSONS_GO_ON: Final[int] = 2                   # within the last two weeks
PARTS_TO_END: Final[int] = 2                    # a lesson's plan with fewer has no end of its own
PARTS_LEFT: Final[int] = 1                      # of a plan nearly gone through
RIGHT_BEFORE: Final[int] = 2                    # rounds a word was right in before a talk showed it wrong
TALK_NEAR: Final[Tuple[int, int]] = (14, 7)     # days before a real talk: a card comes up once from each on
TALK_APART: Final[int] = 4                      # the first time has four days at least, else the last week's is the only one
_FORM, _PHRASE = "G", "F"                       # how the packs' ids of grammar and of phrase blocks begin (`pack.py`)
_OWN_LIFE: Final[Tuple[str, ...]] = ("situations", "events", "requests", "material")


# ----------------------------------------------------------------------------- the unit


def _unit(value: Optional[ValueRecord], id_field: str) -> Tuple[str, int]:
    return (str(value.fields.get(id_field) or ""), int(value.fields.get("attempt") or 1)) if value is not None else ("", 0)


def _unit_over(facts: Facts, result: str) -> Optional[ValueRecord]:
    """The result in force of the unit opened last, when it is `result`; None once another unit, or another attempt, is
    open."""
    held = facts.value("unit_result")
    if held is None or held.fields.get("result") != result or _unit(held, "unit") != _unit(facts.value("unit"), "id"):
        return None
    return held


def unit_managed(facts: Facts) -> Optional[RankedCard]:
    over = _unit_over(facts, "met")
    return counted(SignalKind.UNIT_MANAGED, over.envelope.on, unit=over.fields.get("unit"), on=said_day(over.envelope.on)
                   ) if over is not None and stands(facts, over.envelope.on) else None


def unit_failed(facts: Facts) -> Optional[RankedCard]:
    over = _unit_over(facts, "not_met")
    return counted(SignalKind.UNIT_FAILED, over.envelope.on, unit=over.fields.get("unit"), on=said_day(over.envelope.on),
                   part=signal_value(str(over.fields.get("part") or "not named"))
                   ) if over is not None and stands(facts, over.envelope.on) else None


def _unplanned(facts: Facts, kind: SignalKind) -> Optional[RankedCard]:
    """The unit ahead has no plan: the last one was met, or the course has its plan, a first or a new one, and no unit
    was opened since."""
    bound, unit, over = facts.value("bound_for"), facts.value("unit"), facts.value("unit_result")
    if bound is None or bound.fields.get("value") != "unit_plan":
        return None
    if unit is not None and (over is None or _unit(over, "unit") != _unit(unit, "id")):
        return None                                                                 # a unit is under way
    course = facts.value("programme_plan")
    if course is not None and (over is None or (course.envelope.on, course.envelope.at) > (over.envelope.on, over.envelope.at)):
        since, what = course.envelope.on, f"the course has its plan since {said_day(course.envelope.on)}"
    elif over is not None and over.fields.get("result") == "met":
        since, what = over.envelope.on, f"unit {over.fields.get('unit')} was closed on {said_day(over.envelope.on)}"
    else:
        return None
    return counted(kind, since, what=what) if stands(facts, since) else None


def theme_open(facts: Facts) -> Optional[RankedCard]:
    return _unplanned(facts, SignalKind.THEME_OPEN)


def last_task_open(facts: Facts) -> Optional[RankedCard]:
    return _unplanned(facts, SignalKind.LAST_TASK_OPEN)


def unit_opens(facts: Facts) -> Optional[RankedCard]:
    unit, standing = facts.value("unit"), facts.standing
    if unit is None or standing is None or (standing.unit, standing.attempt) != _unit(unit, "id") or (
            standing.attempt != 1 or held_of(standing.held) or not stands(facts, unit.envelope.on)):
        return None
    return counted(SignalKind.UNIT_OPENS, facts.day if open_lesson(facts) is not None else unit.envelope.on,
                   unit=standing.unit, on=said_day(unit.envelope.on))


# ----------------------------------------------------------------------------- the lesson


def _open_today(facts: Facts) -> Optional[SittingRecord]:
    now = open_lesson(facts)
    return now if now is not None and now.performed_on == facts.day else None


def _unfinished(lesson: SittingRecord) -> Tuple[PlanPart, ...]:
    """Its plan's parts that were not gone through; () without a plan, or while nothing was said of them."""
    if lesson.plan is None or lesson.state is None:
        return ()
    stood = {p.id: p.stands for p in lesson.state.parts}
    return tuple(p for p in lesson.plan.parts_now if stood.get(p.id) is not PartStands.FINISHED)


def _begun(lesson: SittingRecord) -> bool:
    """Whether a part of it is finished, or it has no plan to tell by."""
    return lesson.plan is None or lesson.state is not None and any(
        p.stands is PartStands.FINISHED for p in lesson.state.parts)


def _broke_off(facts: Facts, lesson: SittingRecord) -> bool:
    """Whether it stopped on the line that is still at hand (`Standing.begun`), by the tutor's word or by code: one the
    day's end or a pause closed had no end of its own, unless every part of its plan was said to be finished, or everything of the line has
    its answer (`ran` is kept then): then only the close was forgotten."""
    gone_through = lesson.plan is not None and lesson.state is not None and not _unfinished(lesson)
    return facts.standing is not None and lesson in facts.standing.begun and (
        lesson.record.get(RAN_FIELD) == CUT_SHORT or lesson.closed_by_code and not gone_through and not lesson.record.get(RAN_FIELD))


def _answered(facts: Facts, lesson: SittingRecord) -> bool:
    """Whether an answer was recorded since it was opened: then it is under way, though no part of it is finished yet. What a
    reading of an earlier call marked meanwhile is no answer given in it."""
    return any(e.envelope.at >= lesson.opened_at and not before_review(e) for e in evidence(facts, *WORKED) or ())


def lesson_begins(facts: Facts) -> Optional[RankedCard]:
    """Not of a lesson that broke off and is taken up again, nor of one under way: what fits a learner who comes back to
    either is another card's, ranked on the learner's own message (`picks-up-after-breaking-off`)."""
    standing, held = facts.standing, _open_today(facts)
    if standing is None or not lesson_day(facts) or held is not None and (_begun(held) or _answered(facts, held)):
        return None
    last = max((s for s in held_of(standing.sittings) if s.closed_at is not None),
               key=lambda s: (s.performed_on, s.seq), default=None)
    if last is None or (facts.day - last.performed_on).days > GONE or _broke_off(facts, last):
        return None
    parts = _unfinished(last)
    about = str((standing.fields_of(last.line) or {}).get("what") or "") if isinstance(last.line, SittingLine) else ""
    left = (f"left unfinished: {', '.join(signal_value(p.name) for p in parts[:3])}" if parts else
            f"worked on {signal_value(about)}" if about else "")
    return counted(SignalKind.LESSON_BEGINS, facts.day, on=said_day(last.performed_on), left=left, now=(
        "a lesson is open and none of its parts is finished yet" if held is not None else
        "today is agreed for a lesson and none was held yet")) if left else None


def homework_waits(facts: Facts) -> Optional[RankedCard]:
    """The call a lesson of an earlier day still owes, else the homework an older lesson set, which had no call; the
    section's own rule says whether that one waits (`strands.waiting_homework`). How the call stands, whether it was rung
    or is being read, stands beside the voice tutor and not here (`strands.voice_tutor`)."""
    if not lesson_day(facts):
        return None
    owing = owing_lesson(facts)
    asked = owing or waiting_homework(facts)
    if asked is None or asked.performed_on >= facts.day:
        return None
    on = said_day(asked.performed_on)
    return counted(SignalKind.HOMEWORK_WAITS, facts.day, what=f"the call of the lesson of {on}, its homework, is not in yet"
                   if owing is not None else f"homework set on {on}, {homework_words(asked)}: nothing recorded of it yet")


def lesson_ends(facts: Facts) -> Optional[RankedCard]:
    held = _open_today(facts)
    if held is None or held.plan is None or held.state is None or not _begun(held):
        return None
    parts, left = len(held.plan.parts_now), _unfinished(held)
    if parts < PARTS_TO_END or len(left) > PARTS_LEFT:
        return None
    return counted(SignalKind.LESSON_ENDS, facts.day, done=parts - len(left), parts=parts,
                   left=f"left is {signal_value(left[0].name)}" if left else "none is left")


def _gone_through(lesson: SittingRecord, item: str) -> bool:
    """Whether the parts that name `item` are finished; one that no part names, whether the lesson nears its end."""
    if lesson.plan is None or lesson.state is None or not _begun(lesson):
        return False
    left = _unfinished(lesson)
    return not any(item in p.ids for p in left) if item in lesson.plan.touches else len(left) <= PARTS_LEFT


def _untried(facts: Facts, letter: str) -> Tuple[str, ...]:
    """The items of the open lesson's line, of one kind, with neither an answer in the look-back nor a label. With a
    lesson open the labels read are its line's own, all of them. In a course older than the look-back an item that
    another unit's plan names is none: its answers may be too old to be read."""
    held, standing = _open_today(facts), facts.standing
    given = evidence(facts, VERDICT, ERROR, CAN_DO_ATTEMPT, TASK_STEP, CHECK_TASK)
    extra = standing.extra if standing is not None else None
    if held is None or standing is None or extra is None or given is None or ITEM_LABEL in extra.unread or (
            not isinstance(held.line, SittingLine)):
        return ()
    items = [str(i) for i in (standing.fields_of(held.line) or {}).get("items") or () if str(i).startswith(letter)]
    met = {str(e.fields.get("item")) for e in given}
    if standing.points is not None and not whole(facts):
        met |= {str(i) for plan in standing.points.plans if plan.for_ != standing.unit
                for line in plan.outline for i in line.get("items") or ()}
    labels = {v.key for v in extra.values.get(ITEM_LABEL, ())}
    return tuple(i for i in items if i not in met and not labels & set(item_labels(i)) and not _gone_through(held, i))


def _worked_on_before(facts: Facts) -> FrozenSet[str]:
    """The items that a part of an earlier lesson names which was begun or gone through, by the tutor's own word on it."""
    standing = facts.standing
    if standing is None or standing.points is None:
        return frozenset()
    return frozenset(
        i for lesson in held_of(standing.points.sittings) if lesson.closed_at is not None and lesson.plan and lesson.state
        for part in lesson.plan.parts_ever for i in part.ids
        if any(p.id == part.id and p.stands is not PartStands.NOT_REACHED for p in lesson.state.parts))


def new_form(facts: Facts, belongs_to: Optional[Mapping[str, str]] = None) -> Optional[RankedCard]:
    """Practice leaves no answer on the item, only its typical mistakes by their own ids (`coach-lesson`). One of the
    open lesson says that the form was worked on in it; `belongs_to` names the item of each. Nothing says when in a
    lesson a form was taught, so the card comes once in one: it stays in the talk beside its turn, and only a fold, which
    takes it from there, lets it come again."""
    held = _open_today(facts)
    came = facts.hints_given.get(SIGNAL_CARDS[SignalKind.NEW_FORM])
    if held is None or came is not None and came >= held.opened_at:
        return None
    missed = {(belongs_to or {}).get(str(e.fields.get("mistake"))) for e in evidence(facts, ERROR) or ()
              if e.envelope.at >= held.opened_at}
    new = [i for i in _untried(facts, _FORM) if i not in missed | _worked_on_before(facts)]
    return counted(SignalKind.NEW_FORM, facts.day, items=", ".join(new[:5])) if new else None


@dataclass(frozen=True)
class NewForm:
    """`new_form`, with what the packs know of the mistakes. A class, so that two descriptors built from one package are
    equal."""

    things: CourseThings

    def __call__(self, facts: Facts) -> Optional[RankedCard]:
        return new_form(facts, self.things.mistaken_items(facts))


def new_words(facts: Facts) -> Optional[RankedCard]:
    """Over as soon as a phrase is added in the lesson, though the phrases of its line have no answer yet. One without a
    block mends a mistake (`coach-lesson`) and is none of the line's."""
    new, held = _untried(facts, _PHRASE), _open_today(facts)
    mended = {str(row["id"]) for row in facts.type_facts.ledgers.get(WORDS_LEDGER, ()) if not row.get(BLOCK_FIELD)}
    return counted(SignalKind.NEW_WORDS, facts.day, items=", ".join(new[:5])
                   ) if new and held is not None and not set(held.record.get("words") or ()) - mended else None


# ----------------------------------------------------------------------------- the checks, and the course as a whole


def time_to_judge(facts: Facts) -> Tuple[RankedCard, ...]:
    """On lesson days alone, since a check is made in one; over when the label is written on the check's day or later: one
    that says known and names no new day leaves none, any other leaves it due (`merge.day_answered`)."""
    extra = facts.standing.extra if facts.standing is not None else None
    if extra is None or ITEM_LABEL in extra.unread or not lesson_day(facts) or returning(facts):
        return ()
    gone = let_go(facts)
    due = [(v.fields["next_check"], v.key or "") for v in extra.values.get(ITEM_LABEL, ())
           if isinstance(v.fields.get("next_check"), date) and not v.fields.get("excused")
           and gone.get((v.key or "").partition(":")[0], date.min) < v.envelope.on < v.fields["next_check"]
           and stands(facts, v.fields["next_check"])]
    return tuple(counted(SignalKind.TIME_TO_JUDGE, day, key, item=" (".join(key.split(":")) + ")", on=said_day(day))
                 for day, key in sorted(due, reverse=True)[:MAX_FACTS_PER_KIND])


def no_gain(facts: Facts) -> Optional[RankedCard]:
    """The tutor sends the course to `plateau` at the second check in a row without gain, and nowhere else."""
    check, bound = facts.value("check_progress"), facts.value("bound_for")
    if check is None or bound is None or bound.fields.get("value") != "plateau" or (
            check.fields.get("value") != CheckProgress.NO_GAIN.value or not stands(facts, check.envelope.on)):
        return None
    return counted(SignalKind.NO_GAIN, check.envelope.on, on=said_day(check.envelope.on))


def _course_lessons(facts: Facts) -> Optional[Tuple[SittingRecord, ...]]:
    """Every lesson of the course on a line, oldest first; None when the course may be older than the look-back."""
    points = facts.standing.points if facts.standing is not None else None
    if points is None or not whole(facts):
        return None
    return tuple(s for s in held_of(points.sittings) if isinstance(s.line, SittingLine))


def first_weeks(facts: Facts) -> Optional[RankedCard]:
    """On the evenings of the third lesson to the fifth; over with the first word recorded of how it suits them."""
    lessons = _course_lessons(facts)
    if not lessons or lessons[-1].performed_on != facts.day or not FIRST_LESSONS[0] <= len(lessons) <= FIRST_LESSONS[1]:
        return None
    first = lessons[0].performed_on
    if any(v.envelope.at > lessons[0].opened_at for name in ("how_coached", "engagement") for v in facts.values.get(name, ())):
        return None
    return counted(SignalKind.FIRST_WEEKS, facts.day, count=len(lessons), on=said_day(first))


def _closed_units(facts: Facts, after: Optional[ValueRecord]) -> List[date]:
    """The days on which the units opened after `after` were closed, a unit gone at again once: each on the day the next
    one opened, the last on the day of its result."""
    points = facts.standing.points if facts.standing is not None else None
    opened: Dict[Tuple[str, int], ValueRecord] = {}
    for unit in points.units if points is not None else ():
        opened.setdefault(_unit(unit, "id"), unit)
    log, result = list(opened.items()), facts.value("unit_result")
    ends = [unit.envelope.on for _, unit in log[1:]]
    if log and result is not None and _unit(result, "unit") == log[-1][0]:
        ends.append(result.envelope.on)
    again = [now[0][0] == then[0][0] for now, then in zip(log, log[1:])] + [False]
    return [end for (_, unit), end, more in zip(log, ends, again) if not more and (
            after is None or (unit.envelope.on, unit.envelope.at) > (after.envelope.on, after.envelope.at))]


def look_back(facts: Facts) -> Optional[RankedCard]:
    """Counted from the last time the course was gone over (`last_replan`) or got a new plan, as it does with a new level;
    else from its first unit. Over with the next."""
    points, over, course = facts.standing.points if facts.standing is not None else None, facts.value(
        "last_replan"), facts.value("programme_plan")
    first = next(iter(points.units), None) if points is not None else None
    changes = [(v.envelope.on, v.envelope.at, v) for v in (over, course)
               if v is not None and (v is over or first is not None and (v.envelope.on, v.envelope.at) > (
                   first.envelope.on, first.envelope.at))]       # the plan of the course's beginning is no change
    last = max(changes, key=lambda c: c[:2])[2] if changes else None
    start = last or first
    if start is None or returning(facts):
        return None
    closed, weeks = _closed_units(facts, last), round_day(facts, start.envelope.on, DAYS_TO_REVIEW)
    days = [*([closed[-1]] if len(closed) >= UNITS_TO_REVIEW else []), *([weeks] if weeks is not None else [])]
    if not days or not stands(facts, max(days), COMES_BACK):
        return None
    gone_over = last is over and over is not None and over.fields.get("mode") == "review"
    return counted(SignalKind.LOOK_BACK, max(days), units=len(closed),
                   weeks=times((facts.day - start.envelope.on).days // 7, "week"), on=said_day(start.envelope.on),
                   start="its first unit opened" if last is None else "the course was last gone over" if gone_over
                   else "its plan was last changed")


def no_rhythm(facts: Facts) -> Optional[RankedCard]:
    course, lessons = facts.value("programme_plan"), _course_lessons(facts)
    if course is None or lessons is None or facts.value("rhythm") is not None or (
            facts.value("availability", "sittings") is not None):
        return None
    opening = _open_today(facts) is not None and len(lessons) <= FIRST_LESSONS[0]
    if not opening and (lessons or not fresh(facts, course.envelope.on)):
        return None
    return counted(SignalKind.NO_RHYTHM, facts.day if opening else course.envelope.on, on=said_day(course.envelope.on))


# ----------------------------------------------------------------------------- the learner's own days


def _talk_time(facts: Facts, on: date, told: date) -> Optional[date]:
    """The first day of the time that runs today for a talk on `on`, when the card stands today; else None. A time begins
    at its number of days before the talk, after the day it was told of, and on no day of a pause. It stands on its lesson
    days, or its first `FRESH` days, those of a pause not counted, when no lesson is agreed in it; until a lesson was held in it."""
    left = (on - facts.day).days
    mark = next((days for days in sorted(TALK_NEAR) if 0 < left <= days), None)
    if mark is None:
        return None
    end = on - timedelta(days=max((days for days in TALK_NEAR if days < mark), default=0))
    first = max(on - timedelta(days=mark), told + timedelta(days=1))
    days = [d for d in (first + timedelta(days=n) for n in range((facts.day - first).days + 1))
            if not any(covers(span, d) for span in facts.spans)]
    if not days or days[-1] != facts.day or end != on and (end - days[0]).days < TALK_APART or any(
            s.performed_on >= days[0] for s in held_of(facts.recent_sittings) if s.closed_at is not None):
        return None
    stands_now = lesson_day(facts) or len(days) <= FRESH and not agreed_days(facts, days[0], end - timedelta(days=1))
    return days[0] if stands_now else None


def talk_ahead(facts: Facts) -> Tuple[RankedCard, ...]:
    """Once from two weeks before a situation's day, and once more in its last week (`_talk_time`). That it will be spoken
    is not on record: the card's `Rank` leaves it to the reader of the words."""
    today_held = bool(held_of(facts.sittings))
    agreed, found = facts.value("availability", "sittings") is not None, []
    for on, v in undecided(facts, "situations"):
        first = _talk_time(facts, on, v.envelope.on)
        if first is None:
            continue
        before = len(agreed_days(facts, facts.day + timedelta(days=today_held), on - timedelta(days=1)))
        found.append(counted(
            SignalKind.REAL_TALK_AHEAD, first, v.key or "", what=signal_value(str(v.fields.get("text") or "")),
            when="; ".join(p for p in (f"{said_day(on)}, {away(facts, on)}", f"agreed lessons before it: {before}" if agreed
                                       else "", call_reviewed(facts)) if p)))
    return tuple(found[:MAX_FACTS_PER_KIND])


def day_passed(facts: Facts) -> Tuple[RankedCard, ...]:
    """Three days long, since asked again and again it is an inspection; over when an outcome is recorded. One written
    down after its day was told of already."""
    if facts.day_message is not None and facts.day_message.small:
        return ()
    gone = [(on, v) for on, v in undecided(facts, "situations", "events")
            if v.envelope.on <= on and fresh(facts, on + timedelta(days=1))]
    gone.sort(key=lambda g: g[0], reverse=True)
    return tuple(counted(SignalKind.DAY_PASSED, on + timedelta(days=1), v.key or "", on=said_day(on),
                         what=signal_value(str(v.fields.get("text") or ""))) for on, v in gone[:MAX_FACTS_PER_KIND])


def life_quiet(facts: Facts) -> Optional[RankedCard]:
    """While lessons go on, and counted from the end of the last break. A dated thing still ahead is their life, whenever
    it was told."""
    told, start = [v for name in _OWN_LIFE for v in facts.values.get(name, ())], course_start(facts)
    if start is None or len(held_of(facts.recent_sittings)) < LESSONS_GO_ON or returning(facts) or any(
            isinstance(on := v.fields.get("date"), date) and on >= facts.day for v in told):
        return None
    last = max((v.envelope.on for v in told), default=start)
    quiet = max(last, back_on(facts) or last)
    since = round_day(facts, quiet, QUIET_LIFE)
    return counted(SignalKind.LIFE_QUIET, since, on=said_day(quiet)
                   ) if since is not None and stands(facts, since, COMES_BACK) else None


def _words(facts: Facts) -> List[DueWord]:
    return known_words(word_records(facts.type_facts.ledgers.get(WORDS_LEDGER, ())))


def lessons_missed(facts: Facts) -> Optional[RankedCard]:
    """For three days once the second of them went by, not anew with each one after it; not while nothing at all is
    answered on those days, nor once `GONE` days went by without a lesson, counted before the first from the day the
    lesson days were agreed."""
    standing = facts.standing
    if standing is None or open_lesson(facts) is not None or held_of(facts.sittings) or (
            facts.day_message is not None and facts.day_message.small):
        return None
    lessons = held_of((*facts.recent_sittings, *(standing.points.sittings if standing.points is not None else ())))
    last = max((s.performed_on for s in lessons), default=facts.last_sitting_on)
    missed, agreed = [d for d in standing.missed if last is None or d > last], facts.value("availability", "sittings")
    begun = last if last is not None else agreed.envelope.on if agreed is not None else facts.day
    if len(missed) < MISSED or (facts.day - begun).days > GONE:
        return None
    since = missed[MISSED - 1] + timedelta(days=1)
    if not fresh(facts, since):
        return None
    answered = {e.day for w in _words(facts) for e in w.clock.history if missed[0] <= e.day <= missed[-1]}
    return counted(SignalKind.LESSONS_MISSED, since, count=len(missed),
                   on=", ".join(said_day(d) for d in missed[-3:]), days=times(len(answered), "day")) if answered else None


def nudge_unanswered(facts: Facts) -> Optional[RankedCard]:
    said = facts.day_message
    return counted(SignalKind.NUDGE_UNANSWERED) if (
        said is not None and said.row is DayRow.PRACTICE and said.smaller) else None


def known_there_only(facts: Facts) -> Tuple[RankedCard, ...]:
    """A word right in its rounds and then put right in a talk (`item_clock.on_hold`); over when it is said right in a
    call, or missed in a round."""
    found: List[Tuple[date, DueWord, int]] = []
    for word in _words(facts):
        clock, put_right = word.clock, word.clock.corrected
        if put_right is None or clock.dropped is not None or not on_hold(clock) or not stands(facts, put_right):
            continue
        before = [e.result for e in clock.history if e.day <= put_right]
        rounds = next((n for n, r in enumerate(reversed(before)) if r is WordResult.FAIL), len(before))
        if rounds >= RIGHT_BEFORE and clock.history[-1].result is WordResult.PASS:
            found.append((put_right, word, rounds))
    found.sort(key=lambda f: f[0], reverse=True)
    return tuple(counted(SignalKind.KNOWN_THERE_ONLY, on, w.record_id, word=f"{w.record_id} {signal_value(w.word)}",
                         rounds=rounds, on=said_day(on)) for on, w, rounds in found[:MAX_FACTS_PER_KIND])
