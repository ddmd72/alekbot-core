"""What rests while a course is in its intake (`StepUse.rests`, `steps.py`): the words due, the checks of forms, the phrases
on hold and the practice of the day's message. The same facts are read in the intake and out of it. Every value is a
marker."""
from dataclasses import replace

import pytest

from src.domain.coaching.day_message import composed, day_event, day_message_of
from src.domain.coaching.day_plan import DayLine, DayPlan, DayRow, SittingDay
from src.domain.coaching.extension.steps import Rests
from src.domain.coaching.run_kind import RunKind
from src.domain.coaching.step_at_work import rests_now
from src.domain.coaching.summary import SummaryInput, render_summary
from src.domain.coaching.switches import Switches
from src.domain.coaching.validation import TypeAssets, descriptor_problems
from src.domain.coaching_types.learning.practice import ASSESSMENT_LINE
from src.domain.coaching_types.learning.views import SECTIONS
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import value
from tests.support.learning_kit import word
from tests.unit.coaching_types.learning.test_learning_records import LEARNING
from tests.unit.coaching_types.learning.test_learning_strands import _facts, _label

SHOWN = ("WORDS → client/words.md", "checks due, 1:", "SIZE OF THE LAST LESSONS", "Three or four new phrases")
RESTING = ("learning:words", "learning:words_due", "learning:forms", "learning:lesson_forms", "learning:on_hold", "learning:size")


def _course(bound, **typed):
    held = _facts(word("W1"), labels=(_label("val-7", "G01:writing", -1),))
    values = {**held.values, "bound_for": (value("val-1", "bound_for", {"value": bound}),)}
    return replace(held, values=values, type_facts=replace(held.type_facts, typed={"words_due": 1, "word_ids_due": ("W1",), **typed}))


def _summary(facts, kind=RunKind.CHAT):
    return render_summary(SummaryInput(descriptor=LEARNING, switches=Switches(), facts=facts), kind).text


def test_the_state_says_nothing_of_words_due_or_checks_in_the_intake_and_says_it_outside():
    inside, outside = _summary(_course("intake")), _summary(_course("unit_plan"))
    assert all(said in outside for said in SHOWN) and not any(said in inside for said in SHOWN)
    assert "words due today: 1" in _summary(_course("unit_plan"), RunKind.CALL_REVIEW)
    assert "words due today" not in _summary(_course("intake"), RunKind.CALL_REVIEW)


def test_the_length_agreed_brings_no_new_phrases_into_an_intake_that_held_no_meeting_yet():
    def begun(bound):
        course = _course(bound)
        length = (value("val-3", "learning:lesson_length", {"minutes": 25}),)
        return _summary(replace(course, recent_sittings=(), values={**course.values, "learning:lesson_length": length}))
    for said in ("LESSON LENGTH · agreed length: 25 minutes", "three or four new phrases"):
        assert said in begun("unit_plan") and said not in begun("intake")


@pytest.mark.parametrize("bound", ["intake", "unit_plan"])
def test_a_section_that_is_no_call_to_practise_stays_in_the_intake(bound):
    course = _course(bound)
    stage = (value("val-2", "learning:stage", {"value": "learning-words"}),)
    assert "the course now:\n- stage: learning-words" in _summary(replace(course, values={**course.values, "learning:stage": stage}))


def test_what_rests_is_declared_for_the_intake_alone_and_each_name_is_a_section():
    assert rests_now(LEARNING, _course("intake")).sections == RESTING and set(RESTING) <= {s.id for s in SECTIONS}
    assert [u.step for u in LEARNING.steps.uses if u.rests != Rests()] == ["intake"]
    assert rests_now(LEARNING, _facts()) == Rests()                 # bound for nothing yet


@pytest.mark.parametrize("row", [DayRow.PRACTICE, DayRow.PAUSE_PRACTICE, DayRow.WELCOME, DayRow.COMEBACK])
def test_the_days_message_of_an_intake_holds_no_practice_and_keeps_its_own_lines(row):
    invited = DayPlan(row, lines=(DayLine.SITTING_OFFER,))
    lines = composed(LEARNING, _course("intake"), invited)
    assert lines == (ASSESSMENT_LINE,)
    _, event = day_event(invited, lines, SittingDay())
    assert not any("W1" in line for line in event) and day_message_of(event).lines == (DayLine.SITTING_OFFER,)
    # With no line of its own a practice day is silent, while a welcome or a comeback is said, and names no word or phrase.
    alone = composed(LEARNING, _course("intake"), DayPlan(row))
    greets = row in (DayRow.WELCOME, DayRow.COMEBACK)
    assert alone == ((ASSESSMENT_LINE,) if greets else ())
    _, event = day_event(DayPlan(row), alone, SittingDay())
    assert not any(said in line for line in event for said in ("W1", "toy W1", "phrases of the lesson", "small start"))
    if row is DayRow.WELCOME:                        # outside the intake it names one; the comeback's: test_intake_silence.py
        assert any("W1" in line for line in composed(LEARNING, _course("unit_plan"), DayPlan(row)))


def test_outside_the_intake_the_practice_is_what_it_was():
    lines = composed(LEARNING, _course("unit_plan"), DayPlan(DayRow.PRACTICE, lines=(DayLine.SITTING_OFFER,)))
    assert ASSESSMENT_LINE not in lines and any("W1" in line for line in lines)


def test_a_step_that_lets_an_unknown_section_rest_is_refused_at_startup():
    clean = toy.descriptor()
    uses = tuple(replace(u, rests=Rests(("toy:gone",))) if u.step == "intake" else u for u in clean.steps.uses)
    problems = descriptor_problems(replace(clean, steps=replace(clean.steps, uses=uses)), TypeAssets(toy.SKILLS, toy.TEXTS))
    assert any("undeclared section 'toy:gone' rests" in p for p in problems)


@pytest.mark.parametrize("stage", [(), (value("val-2", "learning:stage", {"value": "learning-words"}),)])
def test_the_words_due_of_a_calls_review_stand_under_their_heading_with_a_stage_on_record_or_none(stage):
    course = _course("unit_plan")
    lines = _summary(replace(course, values={**course.values, **({"learning:stage": stage} if stage else {})}), RunKind.CALL_REVIEW).split("\n")
    at = lines.index("the course now:")
    assert lines.count("the course now:") == 1 and lines[at + 1 + len(stage)] == "- words due today: 1"
    assert "the course now:" not in _summary(_course("intake"), RunKind.CALL_REVIEW)
