"""What a Learning course's daily message practises (`domain/coaching_types/learning/practice.py`): the lines of each
row, and which lessons are the last two."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching.day_message import composed
from src.domain.coaching.day_plan import DayLine, DayPlan, DayRow
from src.domain.coaching.facts import TypeFacts
from src.domain.coaching.names import Outcome, SittingStatus
from src.domain.coaching_types.learning import practice
from src.domain.coaching_types.learning.practice import last_lessons
from src.domain.project_registry import read_registry
from tests.support.coaching_store_kit import at, sitting
from tests.support.learning_kit import DAY, WORDS, facts, lesson, word, words_file
from tests.support.shipped_coaching_types import shipped_descriptors

LEARNING = next(d for d in shipped_descriptors() if d.package == "learning")
IDS = tuple(f"W{n}" for n in range(20))


def _ago(days):
    return DAY - timedelta(days=days)


def _said(row, *lessons, due=(), smaller=False, lines=()):
    """The row's lines as the day task gets them: through the descriptor's own boxes."""
    held = facts(sittings=lessons, smaller=due[:1], word_ids_due=due, words_due=len(due), content_due=bool(due))
    return composed(LEARNING, held, DayPlan(row, lines=lines, smaller=smaller))


OLD, NEW = lesson(_ago(5), phrases="toy one,\n toy two"), lesson(_ago(1), phrases='toy "three"')
OLD_LINE = f'phrases of the lesson of {_ago(5).isoformat()}: "toy one, toy two"'
NEW_LINE = f'phrases of the lesson of {_ago(1).isoformat()}: "toy \\"three\\""'


def test_an_ordinary_day_gives_the_round_and_the_phrases_of_the_last_two_lessons():
    first, *phrases = _said(DayRow.PRACTICE, OLD, NEW, lesson(_ago(9), phrases="toy zero"), due=IDS)
    assert first.endswith(": " + ", ".join(IDS)) and phrases == [NEW_LINE, OLD_LINE]


def test_after_silent_days_the_message_is_one_word_alone():
    [line] = _said(DayRow.PRACTICE, OLD, NEW, due=IDS, smaller=True)
    assert line.startswith("smaller: ") and line.endswith(": W0")


def test_with_no_words_due_the_last_lessons_phrases_are_the_practice():
    assert _said(DayRow.PRACTICE, OLD, NEW, lesson(DAY)) == (practice.NONE_DUE_LINE, NEW_LINE)     # today's had none
    assert _said(DayRow.PRACTICE, OLD, smaller=True) == (practice.SMALLER_PHRASE_LINE, OLD_LINE)       # one of them


def test_with_nothing_to_practise_the_day_is_silent_unless_it_has_a_line_of_its_own():
    assert _said(DayRow.PRACTICE) == ()
    assert _said(DayRow.PRACTICE, lines=(DayLine.SITTING_OFFER,)) == (practice.DAY_LINES_ONLY,)


def test_a_pause_brings_at_most_five_words_and_nothing_on_a_day_with_none_due():
    [line] = _said(DayRow.PAUSE_PRACTICE, NEW, due=IDS)
    assert line.endswith(": W0, W1, W2, W3, W4")
    assert _said(DayRow.PAUSE_PRACTICE, NEW) == ()


@pytest.mark.parametrize("row", [DayRow.WELCOME, DayRow.COMEBACK])
def test_the_way_back_is_one_small_thing_and_always_says_something(row):
    assert _said(row, NEW, due=IDS) == (practice.SMALL_START_WORD.format(id="W0"),)
    assert _said(row, OLD, NEW) == (practice.SMALL_START_PHRASES, NEW_LINE)
    assert _said(row) == (practice.SMALL_START_BARE,)


@pytest.mark.parametrize("row", [DayRow.PAUSE_NOTE, DayRow.NOTHING])
def test_a_row_with_no_practice_has_no_lines(row):
    assert _said(row, NEW, due=IDS) == ()


def test_the_last_two_lessons_are_the_two_closed_last_whatever_their_outcome():
    second = replace(lesson(_ago(1), "trial", Outcome.PARTIAL), opened_at=at(_ago(1), 500))
    still_open = replace(lesson(DAY), status=SittingStatus.OPEN, closed_at=None)
    held = facts(sittings=(OLD, NEW, second, sitting(1, DAY), still_open))
    assert last_lessons(held) == (second, NEW)


def test_a_closed_sitting_of_another_box_is_no_lesson():
    round_ = replace(lesson(DAY, phrases="toy round"), box="learning:practice")
    assert last_lessons(facts(sittings=(OLD, round_))) == (OLD,)
    assert _said(DayRow.PRACTICE, OLD, round_) == (practice.NONE_DUE_LINE, OLD_LINE)


def test_a_lessons_long_phrases_are_cut_on_the_days_line():
    [_, line] = _said(DayRow.PRACTICE, lesson(_ago(1), phrases="toy " * 500))
    assert 300 < len(line) < 500


def test_no_word_is_cut_in_two_on_the_days_lines():
    long = " ".join(f"toyword{n}" for n in range(200))
    line = _said(DayRow.PRACTICE, lesson(_ago(1), phrases=long))[-1]
    assert line.rsplit('"', 2)[1].split(" ")[-1] in long.split()
    held = replace(facts(word_ids_due=("W1",), words_due=1, content_due=True),
                   type_facts=TypeFacts(typed={"word_ids_due": ("W1",)}, ledgers={"words": tuple(
                       {"id": r.record_id, **r.fields} for r in read_registry(words_file(word("W1", text=long)), WORDS))}))
    round_ = composed(LEARNING, held, DayPlan(DayRow.PRACTICE))[-1]
    assert round_.split('"')[1] == " ".join(f"toyword{n}" for n in range(6))


def _kept(line, use):
    """The words.md line with its `use` filled in."""
    fields = line.split(" · ")
    fields[1 + [f.name for f in WORDS.fields].index("use")] = use
    return " · ".join(fields)


def _after_a_lesson_of(*lines, words, row=DayRow.PRACTICE, due=()):
    held = facts(sittings=(lesson(_ago(1), phrases="toy said; toy heard", words=words),), word_ids_due=due,
                 words_due=len(due), content_due=bool(due))
    rows = tuple({"id": r.record_id, **(r.fields or {})} for r in read_registry(words_file(*lines), WORDS))
    held = replace(held, type_facts=replace(held.type_facts, ledgers={"words": rows}))
    return composed(LEARNING, held, DayPlan(row))[-1]


SAID, HEARD = _kept(word("W1", text="toy said"), "say"), _kept(word("W2", text="toy heard"), "recognise")
BOTH_LINE = f'phrases of the lesson of {_ago(1).isoformat()}: "toy said; toy heard"'


@pytest.mark.parametrize("row, due", [(DayRow.PRACTICE, ()), (DayRow.PRACTICE, ("W1",)), (DayRow.WELCOME, ())])
def test_a_phrase_the_learner_is_only_to_understand_is_named_as_one_wherever_the_lessons_phrases_stand(row, due):
    assert _after_a_lesson_of(SAID, HEARD, words=("W1", "W2"), row=row, due=due) == (
        BOTH_LINE + practice.LESSON_HEARD.format(phrases='"toy heard"'))


def test_a_lesson_with_phrases_to_say_alone_reads_as_it_did():
    other = _kept(word("W3", text="toy other"), "recognise")                       # kept, but of another lesson
    assert _after_a_lesson_of(SAID, word("W2", text="toy heard"), other, words=("W1", "W2")) == BOTH_LINE
