"""What a Learning course shows of itself (`domain/coaching_types/learning/views.py`): its sections of the turn summary,
by the kind of run, inside the kernel's summary."""
from datetime import timedelta

import pytest

from src.domain.coaching.names import Outcome
from src.domain.coaching.summary import RunKind, SummaryInput, render_summary
from src.domain.coaching.switches import Switches
from tests.support.coaching_store_kit import value
from tests.support.learning_kit import DAY, facts, lesson
from tests.support.shipped_coaching_types import shipped_descriptors

LEARNING = next(d for d in shipped_descriptors() if d.package == "learning")
STAGE = value("val-1", "learning:stage", {"value": "learning-sentences"}, DAY - timedelta(days=9))
PACE = value("val-2", "learning:return_pace", {"value": "on"}, DAY - timedelta(days=2))
WISH = value("val-3", "how_coached", {"value": "toy wish\none"}, DAY, key="wish-1", status="open")
OVER = value("val-4", "how_coached", {"value": "toy wish two"}, DAY, key="wish-2", status="ended")
YESTERDAY = lesson(DAY - timedelta(days=1), "u1:l4", Outcome.PARTIAL, items=("G01", "F02"), can_dos=("CD001",),
                   phrases="toy one, toy two", homework="toy task")
BEFORE = lesson(DAY - timedelta(days=4), "trial")


def _summary(held, kind=RunKind.CHAT):
    return render_summary(SummaryInput(descriptor=LEARNING, switches=Switches(), facts=held), kind)


def test_the_chat_opens_knowing_the_stage_the_words_due_and_the_last_two_lessons():
    text = _summary(facts(STAGE, PACE, WISH, sittings=(BEFORE, YESTERDAY), words_due=7)).text
    assert "\n".join([
        "the course now:", "- stage: learning-sentences (since 2027-02-27)", "- words due today: 7",
        "- return pace: on since 2027-03-06",
        "the last lessons, the latest first:",
        '- 2027-03-07 · u1:l4 · partial · taught G01, F02, CD001 · phrases "toy one, toy two" · homework "toy task"',
        "- 2027-03-04 · trial · done"]) in text
    assert "how the learner wants to be taught" not in text            # the kernel's own lines hold the wishes there


def test_a_first_day_says_what_there_is_and_no_heading_stands_empty():
    text = _summary(facts()).text
    assert "the course now:\n- words due today: not computed" in text
    assert "stage" not in text and "return pace" not in text and "last lessons" not in text
    lifted = value("val-2", "learning:return_pace", {"value": "lifted"}, DAY)
    assert "return pace" not in _summary(facts(lifted, words_due=0)).text


def test_a_calls_review_gets_the_stage_the_words_due_and_the_open_wishes():
    text = _summary(facts(STAGE, PACE, WISH, OVER, sittings=(YESTERDAY,), words_due=7), RunKind.CALL_REVIEW).text
    assert text.endswith("\n".join([
        "the course now:", "- stage: learning-sentences (since 2027-02-27)", "- words due today: 7",
        "how the learner wants to be taught:", '- wish-1: "toy wish one"']))
    assert "wants to be taught" not in _summary(facts(OVER), RunKind.CALL_REVIEW).text


@pytest.mark.parametrize("kind", [RunKind.DAY_MESSAGE, RunKind.REMINDER])
def test_the_daily_message_and_a_reminder_carry_no_section_of_the_course(kind):
    text = _summary(facts(STAGE, PACE, WISH, sittings=(YESTERDAY,), words_due=7), kind).text
    assert "words due" not in text and "lessons" not in text and "wish-1" not in text


def test_two_full_lessons_fit_their_section_and_a_longer_text_is_cut_in_its_own_line():
    full = [lesson(DAY - timedelta(days=d), items=tuple(f"G{d}{n}" for n in range(6)), can_dos=("CD001", "CD002"),
                   phrases="toy " * 40, homework="toy " * 500) for d in (2, 1)]
    summary = _summary(facts(sittings=tuple(full), words_due=7))
    assert "learning:last_lessons" not in summary.cut
    assert summary.text.count("homework \"toy toy") == 2
