"""What a Learning course's daily message practises (COACHING_PLATFORM_RFC §5.4.6, §5.5.5, §5.6.3): the content of
the day plan's row, as the lines of the event the day's run reads (`day_message.day_event`). Pure.

The kernel chooses the row and says what each means; these lines say what it holds:

| Row | Content |
|---|---|
| practice, words due | the round's words by id, most overdue first, and the phrases of the last two lessons |
| practice, the learner quiet (`smaller`) | the 15 most overdue words alone |
| practice, no words due | the phrases of the last two lessons, to be recalled |
| practice with none of these but a day line | that the day lines are the message, so an offer is not lost with them |
| pause practice | at most 5 words, most overdue first; nothing on a day with none due |
| welcome, comeback | one small thing: the most overdue word, or the last lesson's phrases, or that nothing is due |
| pause note | nothing: the note a long open pause gets comes with the return's own part |

Words go by id, since the facts hold no words and the run asks `due_today` for them and for the way each is asked. The
phrases of a lesson go as text, from its record, quoted as data. A pause, a welcome and a comeback name no count, so
nothing in them says how much waited.

`last_lessons` is what "the last two lessons" means everywhere in this package: the lessons closed in the recent
sittings (two weeks back), the newest first.

Public interface:
    LESSON (the lesson box's id), LESSONS_SHOWN
    last_lessons(facts, count=LESSONS_SHOWN) -> tuple[SittingRecord, ...]
    compose(facts, plan) -> tuple[str, ...]          the practice box's `compose`
"""
from __future__ import annotations

from typing import Final, List, Tuple

from ...code_signal import signal_value
from ...coaching.api import DayPlan, DayRow, Facts, SittingRecord
from .word_lists import PAUSE_ROUND

LESSON: Final[str] = "learning:lesson"        # the lesson box's id
LESSONS_SHOWN: Final[int] = 2
_PHRASES_CAP: Final[int] = 400        # characters of one lesson's phrases on its line: three phrases with their meanings

ROUND_LINE: Final[str] = "words due today, the most overdue first: {ids}"
SMALLER_LINE: Final[str] = "smaller: today's round is these words and no others, the most overdue first: {ids}"
PAUSE_LINE: Final[str] = "pause round: these few words are all of it, the most overdue first: {ids}"
NONE_DUE_LINE: Final[str] = ("no words due: today's practice is recalling a few of the phrases below; one recalled keeps "
                             "its day, one missed comes back tomorrow")
LESSON_LINE: Final[str] = "phrases of the lesson of {day}: {phrases}"
DAY_LINES_ONLY: Final[str] = ("no practice today: no words are due and no recent lesson has phrases; the lines below "
                              "are the message")
SMALL_START_WORD: Final[str] = "one small start: the word {id} and nothing else"
SMALL_START_PHRASES: Final[str] = "one small start: one phrase of the last lesson, below, and nothing else"
SMALL_START_BARE: Final[str] = ("one small start: nothing is due, so one easy thing to say or write, tied to what they "
                                "want the language for")


def last_lessons(facts: Facts, count: int = LESSONS_SHOWN) -> Tuple[SittingRecord, ...]:
    """The lessons closed last, newest first (module docstring)."""
    held = [s for s in facts.recent_sittings if s.box == LESSON and s.closed_at is not None]
    return tuple(sorted(held, key=lambda s: (s.performed_on, s.opened_at), reverse=True)[:count])


def _lesson_lines(facts: Facts, count: int = LESSONS_SHOWN) -> List[str]:
    lines = []
    for lesson in last_lessons(facts, count):
        phrases = str(lesson.record.get("phrases") or "").strip()
        if phrases:
            lines.append(LESSON_LINE.format(day=lesson.performed_on.isoformat(),
                                            phrases=signal_value(phrases, _PHRASES_CAP)))
    return lines


def _small_start(facts: Facts, due: Tuple[str, ...]) -> Tuple[str, ...]:
    if due:
        return (SMALL_START_WORD.format(id=due[0]),)
    phrases = _lesson_lines(facts, 1)
    return (SMALL_START_PHRASES, *phrases) if phrases else (SMALL_START_BARE,)


def compose(facts: Facts, plan: DayPlan) -> Tuple[str, ...]:
    """The lines of `plan`'s row (module docstring); none when it holds no practice."""
    due: Tuple[str, ...] = tuple(facts.type_facts.typed.get("word_ids_due") or ())
    if plan.row is DayRow.PAUSE_PRACTICE:
        return (PAUSE_LINE.format(ids=", ".join(due[:PAUSE_ROUND])),) if due else ()
    if plan.row in (DayRow.WELCOME, DayRow.COMEBACK):
        return _small_start(facts, due)
    if plan.row is not DayRow.PRACTICE:
        return ()
    if due and plan.smaller:
        return (SMALLER_LINE.format(ids=", ".join(facts.type_facts.smaller)),)
    lessons = _lesson_lines(facts)
    if due:
        return (ROUND_LINE.format(ids=", ".join(due)), *lessons)
    if lessons:
        return (NONE_DUE_LINE, *lessons)
    return (DAY_LINES_ONLY,) if plan.lines else ()
