"""The cards of a Learning course whose moment code counts (COACHING_PLATFORM_RFC §5.5.4, §5.6.1). Pure.

No reader of the talk could be sure of these moments: the day's message opens with no message of the learner's, a word
missed for the fifth time was missed the first four on other evenings, and a unit was closed in another conversation. So
the records say when they come, and the host ranks each beside every other card of the turn (`coaching/cards.py`).

**A fact stands for a while only**, whatever the records go on holding (`card_facts.py`). *Lesson days*: the day it
began, and the days with a lesson open or agreed and not yet held, for two weeks; *weekly*: the same for one week, and
again when the weeks it counts are full once more; *three days*: three days from its beginning. "Tonight": while what the
row says holds, which is within one day.

| Kind | Run | Pending while | Stands | Over when |
|---|---|---|---|---|
| `unit-task-failed` | the chat | the last unit was closed `not_met` | lesson days | another unit or attempt opens |
| `unit-managed` | the chat | the last unit was closed `met` | lesson days | the next unit opens |
| `choosing-the-theme`, `choosing-the-last-task` | the chat | a unit is to be planned (`bound_for`) and none stands planned: the last one was met, or the course got a plan, its first or a new one, and no unit was opened since | lesson days | a unit's plan comes into force |
| `unit-opens` | the chat | a unit is open for the first time and no lesson of it was closed | lesson days | its first lesson is closed |
| `lesson-ends` | the chat | of the open lesson's plan, two parts or more, at most one is not finished | tonight | the lesson is closed, or a part is added |
| `lesson-begins` | the chat | a lesson is open with no part finished, or agreed for today and none was held; the last one, of today or of the last four weeks, left a part or worked on a line; that one did not break off on this line, by the tutor's word or because the day's end or a pause closed it with a part not finished | tonight | an answer is recorded in it or a part is finished, or the lesson is closed |
| `homework-waits` | the chat | a lesson is open, or agreed for today and none was held; the lesson held last, on an earlier day, owes its call, or, for lessons without one, nothing is recorded of the homework an earlier one of the last two set | tonight | the call is in, something is recorded of the homework, or the lesson is closed |
| `new-form-begins` | the chat | the open lesson's line names grammar with neither an answer nor a label, which in a course older than the look-back no other unit's plan named and no begun part of an earlier lesson worked on | tonight, once a lesson | an answer on it is recorded, or in this lesson a typical mistake that belongs to it, or the parts that work on it are finished, or the card came in this lesson and stands in the talk still |
| `new-words-begin` | the chat | the same of a phrase block | tonight | a phrase of a block is added, an answer on it is recorded, or the parts that work on it are finished |
| `rhythm-not-agreed` | the chat | the course has its plan, and neither a rhythm nor lesson days are recorded | three days, then in the first three lessons | either is recorded |
| `no-gain-for-weeks` | the chat | the last check showed no gain and sent the course to `plateau` | lesson days | the course is bound elsewhere |
| `check-came-out-worse` | the chat | a check task gave clearly less than the time before; or three things right the time before were missed today; with no break between | lesson days; today | the task is done again, or the days are over |
| `real-talk-ahead` | the chat | a situation told of on an earlier day, with no outcome recorded, is two weeks off or less; again in its last week, and then alone when less than four days are left before that week; never in a pause, after which its time begins | each of the two times: the lesson days until a lesson is held, or, with none agreed before that time ends, its first three days | a lesson was held since that time began, its day comes, or an outcome is recorded |
| `day-passed-no-word` | the chat; an ordinary day's message | the day of a situation or an event told of before it is over, with no outcome recorded | three days | its outcome is recorded |
| `word-keeps-failing` | the chat; an ordinary day's message | a word in the rounds crosses the leech rule and fails now, those missed last first (`learning_signal_finders.failing_now`) | as long as it holds | a measure is recorded on it, it is parked or dropped, or its last `NOW_WINDOW` answers are right |
| `right-on-paper-not-in-speech`, `form-does-not-come`, `now-right-now-wrong`, `mistake-only-in-the-transcript` | the chat | one thing's answers show the pattern (`answer_cards.py`) | lesson days, from the last miss or turn | its answers show it no more (of one now right, now wrong: it was right twice running), or it is let go |
| `knows-it-only-there` | the chat | a word right in its last two rounds or more was put right in a talk | lesson days | it is said right in a call, or missed in a round |
| `needs-less-help-than-before` | the chat | a can-do at first not managed even with help, two weeks ago or more, is since then managed with help | lesson days | it is managed alone, or not even with help again |
| `sound-stays-wrong` | the chat | a sound was missed in speech on three days within eight weeks, last time too | lesson days | it is said right, or let go |
| `stuck-at-getting-by` | the chat | three things or more are missed again two months after their first miss, and in four weeks with no break and no change of level no new one came | lesson days | a new thing is answered, a level moves, or the old ones come right for four weeks |
| `time-to-judge` | the chat | the day set for the check of an item has come | lesson days | its label is written that day or later, or the item is let go |
| `long-unseen` | the chat | an item right the last time has had no answer for six weeks; while lessons are read once more (`lessons_read`), one that a unit's plan names | the lesson days among three | it is answered |
| `first-weeks-over` | the chat | it is the evening of the third lesson to the fifth, and nothing is recorded of how it suits them | tonight | a word of it is recorded, or the sixth lesson comes |
| `looking-back-together` | the chat | two units, a repeated one counted once, were opened and closed, or eight weeks went by, since the course was last gone over or got a new plan | weekly | a review or a change is written (`last_replan`), or a new plan comes into force |
| `words-but-no-lessons` | the chat; an ordinary day's message | two agreed lessons or more in a row were not held, and words were answered on those days | three days from the second of them, once for a row of them | a lesson is held, or four weeks went by without one |
| `writes-but-does-not-speak` | the chat | nothing spoken is recorded for three weeks, or for as long as is read, and writing is on three days of the last three weeks | weekly, for as long as the silence lasts | something spoken is recorded |
| `life-goes-quiet` | the chat | for three weeks no situation, date, request or material of the learner's was recorded and none lies ahead, while lessons went on | weekly | one is recorded |
| `nudge-unanswered` | the day's message | it is the smaller one, to a learner who has been silent for some days | that day | they write, or the way back begins |
| `daily-words-in-a-new-dress` | the day's message | it is an ordinary day's, not the smaller one of a learner whose last rounds went unanswered, and words are due | that day | no word is due, or the day is over |
| `nothing-due-today` | the day's message | it is an ordinary day's, no word is due, and today is no agreed lesson day | that day | a word falls due, a lesson is moved to today, or the day is over |
| `lesson-offer` | the day's message | it carries the invitation to today's lesson, which the day plan gives while none was held | that day | a lesson is held or moved, or the day is over |

The day's row and lines are those its event was written with (`Facts.day_message`), so a card never speaks of another
day than the message does. A day inside a pause is no lesson day, weeks of silence are counted from the end of a break,
and on the first evenings after an absence no card judges what came of it (`card_facts.py`, "A break"). On the way back
and in a pause none is pending but the invitation: those messages are one small thing. What was not read gives no card.

**Of those that stand at once** the kernel hands the host a few kinds, those whose facts began last
(`coaching/cards.foremost`); so each card says since when. In a run without the learner's message the best of them comes
beside the other hints. On the learner's message the cards of those kinds are ranked by their titles, among the
cards of the message itself; the card of a kind that is not handed over is not asked. A kind of the day's message alone
is never handed over there, so its card has no title. The planning cards, the lesson's and the course's cost no read, and no more do those of the
answers: a chat's start reads them already (`strands.READS`).

`learning_signal.SIGNAL_CARDS` is the table of the kinds and their files; `course_cards.py` and `answer_cards.py` count
them; this module says in which runs and with what sentence.

Public interface:
    CARDS -> the card kinds, by the order of `SIGNAL_CARDS`
    cards(things, lessons_read=False) -> the same, those that need it completed with what the packs know; `lessons_read`: whether
                                 lessons are read once more after their fold
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Callable, Final, Mapping, Optional, Tuple

from ...coaching.api import CardKind, CardsFound, DayLine, DayRow, Facts, RankedCard, RunKind, agreed_on
from . import answer_cards as answers
from . import course_cards as course
from .card_facts import by_item, counted
from .learning_signal import SIGNAL_CARDS, SignalKind
from .learning_signal_finders import find_signals, known_words, last_miss
from .lesson_rule import CourseThings
from .pages import WORDS_LEDGER
from .vocabulary import PACKAGE
from .word_lists import word_records

_CHAT: Final[Tuple[RunKind, ...]] = (RunKind.CHAT,)
_DAY: Final[Tuple[RunKind, ...]] = (RunKind.DAY_MESSAGE,)
_BOTH: Final[Tuple[RunKind, ...]] = (RunKind.CHAT, RunKind.DAY_MESSAGE)


def _found(kind: SignalKind, held: bool) -> Optional[RankedCard]:
    return counted(kind) if held else None


def _ordinary_day(facts: Facts) -> bool:
    return facts.day_message is not None and facts.day_message.row is DayRow.PRACTICE


def _words_due(facts: Facts) -> Optional[int]:
    due = facts.type_facts.typed.get("words_due")
    return int(due) if due is not None else None


def _daily_words(facts: Facts) -> Optional[RankedCard]:
    said = facts.day_message
    return _found(SignalKind.DAILY_WORDS, said is not None and not said.small and bool(_words_due(facts)))


def _nothing_due(facts: Facts) -> Optional[RankedCard]:
    return _found(SignalKind.NOTHING_DUE, _ordinary_day(facts) and _words_due(facts) == 0
                  and not agreed_on(facts, facts.day))


def _lesson_offer(facts: Facts) -> Optional[RankedCard]:
    said = facts.day_message
    return _found(SignalKind.LESSON_OFFER, said is not None and DayLine.SITTING_OFFER in said.lines)


def _failing_words(facts: Facts) -> Tuple[RankedCard, ...]:
    if facts.day_message is not None and not _ordinary_day(facts):
        return ()
    kind = SignalKind.WORD_LEECH
    records = word_records(facts.type_facts.ledgers.get(WORDS_LEDGER, ()))
    missed = {w.record_id: last_miss(w.clock) for w in known_words(records)}
    return tuple(counted(kind, missed[found.subject], found.subject, word=found.fact)
                 for found in find_signals(records, facts.day))


# Each kind: when it is counted, the runs, the fact's sentence.
_COUNTED: Final[Mapping[SignalKind, Tuple[Callable[[Facts], CardsFound], Tuple[RunKind, ...], str]]] = {
    SignalKind.UNIT_FAILED: (course.unit_failed, _CHAT, "unit {unit} was closed on {on} as not met; what failed: {part}"),
    SignalKind.UNIT_MANAGED: (course.unit_managed, _CHAT, "unit {unit} was closed on {on}, its final task met"),
    SignalKind.THEME_OPEN: (course.theme_open, _CHAT, "{what}, and no unit after that has a plan yet"),
    SignalKind.LAST_TASK_OPEN: (course.last_task_open, _CHAT,
                                "{what}, and the next unit, with the task it is to end in, is still to be planned"),
    SignalKind.UNIT_OPENS: (course.unit_opens, _CHAT,
                            "unit {unit} opened on {on}, and none of its lessons has been held to the end yet"),
    SignalKind.LESSON_ENDS: (course.lesson_ends, _CHAT, "{done} of the {parts} parts of the open lesson's plan are finished; {left}"),
    SignalKind.LESSON_BEGINS: (course.lesson_begins, _CHAT, "{now}; the last lesson, on {on}, {left}"),
    SignalKind.HOMEWORK_WAITS: (course.homework_waits, _CHAT, "{what}"),
    SignalKind.NEW_FORM: (course.new_form, _CHAT,
                          "the open lesson's line names grammar with no recorded answer of the learner's yet: {items}"),
    SignalKind.NEW_WORDS: (course.new_words, _CHAT,
                           "the open lesson's line names phrases with no recorded answer yet, and no word was added in it: {items}"),
    SignalKind.NO_RHYTHM: (course.no_rhythm, _CHAT,
                           "the course has its plan since {on}, and neither a rhythm nor lesson days are recorded"),
    SignalKind.NO_GAIN: (course.no_gain, _CHAT,
                         "the check closed on {on} showed no gain, the second in a row by the tutor's own count"),
    SignalKind.CAME_OUT_WORSE: (answers.came_out_worse, _CHAT, "{what}"),
    SignalKind.REAL_TALK_AHEAD: (course.talk_ahead, _CHAT, "{what} is on {when}"),
    SignalKind.DAY_PASSED: (course.day_passed, _BOTH, "{what} was dated {on}, and no outcome of it is recorded"),
    SignalKind.WORD_LEECH: (_failing_words, _BOTH, "{word}"),
    SignalKind.RIGHT_ON_PAPER: (answers.right_on_paper, _CHAT,
                                "{item} was right in writing on {right}, last time too, and missed in speech on {wrong} of the "
                                "last eight weeks, last time too"),
    SignalKind.DOES_NOT_COME: (answers.does_not_come, _CHAT,
                               "{item} was missed on {wrong} since {since}, last time too, and right on {right}"),
    SignalKind.NOW_AND_THEN: (answers.now_and_then, _CHAT,
                              "in the last four weeks {item} ({skill}) was right on {right} and missed on {wrong}, in turn"),
    SignalKind.KNOWN_THERE_ONLY: (course.known_there_only, _CHAT,
                                  "{word} was right in its last {rounds} rounds and had to be put right in a talk on {on}"),
    SignalKind.ONLY_IN_TRANSCRIPT: (answers.only_in_transcript, _CHAT,
                                    "{item} was missed in the written record of a call, kept on {on}, and in typing it was "
                                    "right on {right} and never missed"),
    SignalKind.LESS_HELP: (answers.less_help, _CHAT,
                           "{can_do} ({skill}) was not managed even with help on {before}, and was managed with help on {now}"),
    SignalKind.SOUND: (answers.sound_stays_wrong, _CHAT,
                       "sound {item} was missed in speech on {calls} days of the last eight weeks, last time too"),
    SignalKind.STANDING_STILL: (answers.standing_still, _CHAT,
                                "missed again two months and more after the first time: {items}; and nothing new was answered in "
                                "the last four weeks"),
    SignalKind.TIME_TO_JUDGE: (course.time_to_judge, _CHAT, "the check of {item} was set for {on} and is not recorded yet"),
    SignalKind.LONG_UNSEEN: (answers.long_unseen, _CHAT,
                             "{item} was right the last time, on {on}, and has had no recorded answer since, six weeks now"),
    SignalKind.FIRST_WEEKS: (course.first_weeks, _CHAT,
                             "this is lesson {count} of the course, and since the first, on {on}, nothing is recorded of how it "
                             "suits the learner"),
    SignalKind.LOOK_BACK: (course.look_back, _CHAT,
                           "since {on}, when {start}, {weeks} went by; units opened and closed since: {units}"),
    SignalKind.LESSONS_MISSED: (course.lessons_missed, _BOTH,
                                "{count} agreed lessons in a row were not held ({on}), and words were answered on {days} "
                                "from the first of them to the last"),
    SignalKind.DOES_NOT_SPEAK: (answers.does_not_speak, _CHAT,
                                "nothing spoken is recorded {start}, and in the last three weeks writing is recorded on "
                                "{days}"),
    SignalKind.LIFE_QUIET: (course.life_quiet, _CHAT,
                            "no situation, date, request or material of the learner's is recorded since {on}, and lessons went on"),
    SignalKind.NUDGE_UNANSWERED: (course.nudge_unanswered, _DAY,
                                  "the daily message is due, and the learner has written nothing for three whole days or more"),
    SignalKind.DAILY_WORDS: (_daily_words, _DAY, "the daily message is due, and words are waiting for today"),
    SignalKind.NOTHING_DUE: (_nothing_due, _DAY, "the daily message is due, and no words are waiting for today"),
    SignalKind.LESSON_OFFER: (_lesson_offer, _DAY,
                              "today is an agreed lesson day, and the daily message carries the invitation"),
}

CARDS: Final[Tuple[CardKind, ...]] = tuple(
    CardKind(f"{PACKAGE}:{kind.value}", evaluate, SIGNAL_CARDS[kind], fact, runs)
    for kind in SIGNAL_CARDS for evaluate, runs, fact in (_COUNTED[kind],))


# The kinds that follow one thing over its answers, a typical mistake under its item (`card_facts.by_item`).
_BY_THING: Final[Tuple[SignalKind, ...]] = (
    SignalKind.RIGHT_ON_PAPER, SignalKind.DOES_NOT_COME, SignalKind.NOW_AND_THEN, SignalKind.ONLY_IN_TRANSCRIPT, SignalKind.SOUND,
    SignalKind.STANDING_STILL, SignalKind.CAME_OUT_WORSE, SignalKind.LONG_UNSEEN)


@dataclass(frozen=True)
class ByItem:
    """A kind counted with each typical mistake under its course item. A class, for the reason `CourseThings` is one."""

    evaluate: Callable[[Facts], CardsFound]
    things: CourseThings

    def __call__(self, facts: Facts) -> CardsFound:
        return self.evaluate(by_item(facts, self.things.mistaken_items(facts)))


def cards(things: CourseThings, lessons_read: bool = False) -> Tuple[CardKind, ...]:
    unseen, kinds = f"{PACKAGE}:{SignalKind.LONG_UNSEEN.value}", CARDS
    if lessons_read:
        kinds = tuple(replace(kind, evaluate=answers.planned_unseen) if kind.id == unseen else kind for kind in CARDS)
    new_form, by_thing = f"{PACKAGE}:{SignalKind.NEW_FORM.value}", {f"{PACKAGE}:{kind.value}" for kind in _BY_THING}
    return tuple(replace(kind, evaluate=course.NewForm(things)) if kind.id == new_form
                 else replace(kind, evaluate=ByItem(kind.evaluate, things)) if kind.id in by_thing else kind for kind in kinds)
