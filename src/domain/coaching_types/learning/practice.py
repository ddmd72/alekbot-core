"""What a Learning course's daily message practises (COACHING_PLATFORM_RFC §5.4.6, §5.5.5, §5.6.3): the content of
the day plan's row, as the lines of the event the day's run reads (`day_message.day_event`). Pure.

The kernel chooses the row and says what each means; these lines say what it holds:

| Row | Content |
|---|---|
| practice, words due | how the words go (how many are due and how many some days ago, what was answered on the last day any was), the round's words, most overdue first, and the phrases of the last two lessons |
| practice, the learner quiet (`smaller`) | one word alone, an easy one, another each day (`word_lists.py`) |
| practice, the learner quiet, no words due | one easy phrase of a recent lesson alone, the two lessons by turns |
| practice, no words due | that none is due, what was answered on the last day any was, and the phrases of the last two lessons, to be recalled |
| practice with none of these but a day line | that the day lines are the message, so an offer is not lost with them |
| pause practice | at most 5 words, most overdue first; nothing on a day with none due |
| welcome, comeback | one small thing: a word (the most overdue; for the comeback the quiet days' next one), or the last lesson's phrases, or that nothing is due |
| any, while the course is in its intake | nothing: the kernel lets the practice rest (`Rests`, `steps.py`), and on a day with a line of its own, a welcome or a comeback `ASSESSMENT_LINE` says so |
| pause note | nothing: the note a long open pause gets comes with the return's own part |

A word goes by its id, as the ledger is written, its text, quoted as data, and the way it is asked (`WAYS`), from the
rows the facts were made of; by its id alone when they hold no rows. The phrases of a lesson go as text, from its
record, quoted as data, with those the learner is only to understand named after them, since nobody asks to have these
said. A pause, a welcome, a comeback and the lighter round name no count, so nothing in them says how much waited; each
names the page that holds the words' meanings, as the ordinary day's does. No line says how long the words will take,
nor how many a day were agreed: no record holds either.

`last_lessons` is what "the last two lessons" means everywhere in this package: the lessons closed in the recent
sittings (two weeks back), the newest first.

Public interface:
    LESSON (the lesson box's id), LESSONS_SHOWN
    last_lessons(facts, count=LESSONS_SHOWN) -> tuple[SittingRecord, ...]
    compose(facts, plan) -> tuple[str, ...]          the practice box's `compose`
"""
from __future__ import annotations

from datetime import date
from typing import Final, List, Sequence, Tuple

from ...code_signal import cut_at_word, signal_value
from ...coaching.api import DayPlan, DayRow, Facts, SittingRecord
from .learner_record_write import USE_FIELD, WORD_FIELD
from .pages import WORDS_LEDGER, WORDS_PAGE
from .word_lists import PAUSE_ROUND, word_records, words_going
from .word_schedule import USE_RECOGNISE, Direction, DueWord, clock_from_fields, direction_for

LESSON: Final[str] = "learning:lesson"        # the lesson box's id
LESSONS_SHOWN: Final[int] = 2
_WORD_CAP: Final[int] = 60            # characters of one quoted word
_PHRASES_CAP: Final[int] = 400        # characters of one lesson's phrases on its line: three phrases with their meanings

WAYS: Final[Tuple[Tuple[Direction, str], ...]] = ((Direction.MEANING_TO_WORD, ">"), (Direction.WORD_TO_MEANING, "<"))
WAYS_LINE: Final[str] = ("each word below is asked the way its sign says: > from its meaning, they say it; < shown, they "
                         "say what it means")
GOING_LINE: Final[str] = "WORDS → client/" + WORDS_PAGE + " · {parts}"
ROUND_LINE: Final[str] = "words due today, the most overdue first: {ids}"
SMALLER_LINE: Final[str] = ("smaller: today's round is this one word and nothing else, the easiest of those due and another each day; its "
                           "meaning is in client/" + WORDS_PAGE + ": {ids}")
SMALLER_PHRASE_LINE: Final[str] = ("smaller: no words are due, so today is one phrase of the lesson below and nothing else, an easy "
                                  "one and not yesterday's")
PAUSE_LINE: Final[str] = ("pause round: these few words are all of it, the most overdue first, their meanings in client/"
                         + WORDS_PAGE + ": {ids}")
NONE_DUE_LINE: Final[str] = ("no words due: today's practice is recalling a few of the phrases below; one recalled keeps "
                             "its day, one missed comes back tomorrow")
LESSON_LINE: Final[str] = "phrases of the lesson of {day}: {phrases}"
LESSON_HEARD: Final[str] = "; of these the learner is to understand, shown and not asked for: {phrases}"
DAY_LINES_ONLY: Final[str] = ("no practice today: no words are due and no recent lesson has phrases; the lines below "
                              "are the message")
ASSESSMENT_LINE: Final[str] = (
    "no practice today: the course is still finding out what the learner can do, so no word and no phrase is asked; a "
    "welcome or a comeback is said by itself, and the lines below, where there are any, are the message")
SMALL_START_WORD: Final[str] = ("one small start: the word {id} and nothing else; its meaning is in client/"
                               + WORDS_PAGE)
SMALL_START_PHRASES: Final[str] = "one small start: one phrase of the last lesson, below, and nothing else"
SMALL_START_BARE: Final[str] = ("one small start: nothing is due, so one easy thing to say or write, tied to what they "
                                "want the language for")


def last_lessons(facts: Facts, count: int = LESSONS_SHOWN) -> Tuple[SittingRecord, ...]:
    """The lessons closed last, newest first (module docstring)."""
    held = [s for s in facts.recent_sittings if s.box == LESSON and s.closed_at is not None]
    return tuple(sorted(held, key=lambda s: (s.performed_on, s.opened_at), reverse=True)[:count])


def _quoted(text: str, cap: int) -> str:
    """A value as data, no word of it cut in two: the learner is asked by these lines."""
    return signal_value(cut_at_word(text, cap), cap)


def _heard(facts: Facts, lesson: SittingRecord) -> str:
    """Which of the lesson's phrases are kept to be recognised: its record holds them as text, all alike."""
    ids = set(lesson.record.get("words") or ())
    heard = [_quoted(r.fields.get(WORD_FIELD, ""), _WORD_CAP)
             for r in word_records(facts.type_facts.ledgers.get(WORDS_LEDGER, ()))
             if r.record_id in ids and r.fields and r.fields.get(USE_FIELD, "").strip().lower() == USE_RECOGNISE]
    return LESSON_HEARD.format(phrases=", ".join(heard)) if heard else ""


def _lesson_lines(facts: Facts, count: int = LESSONS_SHOWN) -> List[str]:
    lines = []
    for lesson in last_lessons(facts, count):
        phrases = str(lesson.record.get("phrases") or "").strip()
        if phrases:
            lines.append(LESSON_LINE.format(day=lesson.performed_on.isoformat(),
                                            phrases=_quoted(phrases, _PHRASES_CAP)) + _heard(facts, lesson))
    return lines


def _day(day: date) -> str:
    return f"{day.strftime('%a')} {day.isoformat()}"


def _named(word: DueWord) -> str:
    return f"{word.record_id} {_quoted(word.word, _WORD_CAP)}"


def _going(facts: Facts) -> Tuple[str, ...]:
    """How the words go, for an ordinary day; nothing when no word is kept or the rows were not read."""
    going = words_going(word_records(facts.type_facts.ledgers.get(WORDS_LEDGER, ())), facts.day)
    if not going.kept:
        return ()
    parts = [f"{len(going.due)} due today"]
    if going.before is not None and going.before_on is not None:
        parts.append(f"{going.before} on {_day(going.before_on)}")
    if going.last_on is not None:
        missed = f"; missed: {', '.join(map(_named, going.last_missed))}" if going.last_missed else ""
        parts.append(f"last answered on {_day(going.last_on)}: {going.last_right + len(going.last_missed)}, "
                     f"{going.last_right} right{missed}")
    return (GOING_LINE.format(parts=" · ".join(parts)),)


def _words(facts: Facts, ids: Sequence[str]) -> str:
    """The words of `ids` as the run asks them (module docstring)."""
    signs = dict(WAYS)
    held = {r.record_id: r.fields or {} for r in word_records(facts.type_facts.ledgers.get(WORDS_LEDGER, ()))}
    said = []
    for id_ in ids:
        fields = held.get(id_, {})
        clock = clock_from_fields(fields) if fields else None
        said.append(id_ if clock is None else " ".join((
            _named(DueWord(id_, fields.get(WORD_FIELD, ""), clock)), signs[direction_for(clock, fields.get(USE_FIELD, ""))])))
    return ", ".join(said)


def _ways(facts: Facts) -> Tuple[str, ...]:
    """What the signs mean, where words stand with one."""
    return (WAYS_LINE,) if facts.type_facts.ledgers.get(WORDS_LEDGER) else ()


def _small_start(facts: Facts, due: Tuple[str, ...]) -> Tuple[str, ...]:
    if due:
        return (*_ways(facts), SMALL_START_WORD.format(id=_words(facts, due[:1])))
    phrases = _lesson_lines(facts, 1)
    return (SMALL_START_PHRASES, *phrases) if phrases else (SMALL_START_BARE,)


def compose(facts: Facts, plan: DayPlan) -> Tuple[str, ...]:
    """The lines of `plan`'s row (module docstring); none when it holds no practice."""
    due: Tuple[str, ...] = tuple(facts.type_facts.typed.get("word_ids_due") or ())
    if plan.row is DayRow.PAUSE_PRACTICE:
        return (*_ways(facts), PAUSE_LINE.format(ids=_words(facts, due[:PAUSE_ROUND]))) if due else ()
    if plan.row is DayRow.WELCOME:
        return _small_start(facts, due)
    if plan.row is DayRow.COMEBACK:
        return _small_start(facts, facts.type_facts.smaller)
    if plan.row is not DayRow.PRACTICE:
        return ()
    if due and plan.smaller:
        return (*_ways(facts), SMALLER_LINE.format(ids=_words(facts, facts.type_facts.smaller)))
    lessons = _lesson_lines(facts)
    if due:
        return (*_going(facts), *_ways(facts), ROUND_LINE.format(ids=_words(facts, due)), *lessons)
    if lessons and plan.smaller:
        return (SMALLER_PHRASE_LINE, lessons[facts.day.toordinal() % len(lessons)])
    if lessons:
        return (*_going(facts), NONE_DUE_LINE, *lessons)
    return (DAY_LINES_ONLY,) if plan.lines else ()
