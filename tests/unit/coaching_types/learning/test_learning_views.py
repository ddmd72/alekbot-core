"""What a Learning course shows of itself (`domain/coaching_types/learning/views.py`): its sections of the turn summary,
by the kind of run, inside the kernel's summary."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching.anchors import Anchor, Anchors
from src.domain.coaching.day_message import DayMessage
from src.domain.coaching.day_plan import DayRow
from src.domain.coaching.names import Outcome
from src.domain.coaching.summary import RunKind, SummaryInput, render_summary
from src.domain.coaching.switches import Switches
from tests.support.coaching_store_kit import at, value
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
        "the last sittings, the latest first: → client/sittings/2027-03.md",
        '  Sun 2027-03-07 · u1:l4 · partial · phrases "toy one, toy two" · homework "toy task" · '
        'items G01, F02 · can dos CD001',
        "  Thu 2027-03-04 · trial · done",
        "the course now:", "- stage: learning-sentences (since 2027-02-27)", "- return pace: on since 2027-03-06",
        "WORDS → client/words.md · 7 due today"]) in text
    assert text.count("toy wish one") == 1                              # the kernel's strand alone holds the wishes


def test_a_first_day_says_what_there_is_and_no_heading_stands_empty():
    text = _summary(facts()).text
    assert "WORDS → client/words.md · due today: not computed" in text and "the course now" not in text
    assert "stage" not in text and "return pace" not in text and "last sittings" not in text
    lifted = value("val-2", "learning:return_pace", {"value": "lifted"}, DAY)
    assert "return pace" not in _summary(facts(lifted, words_due=0)).text


def _closed_ago(days, held=None, **more):
    """Facts whose newest closed sitting is `days` ago, as its anchor says."""
    on = DAY - timedelta(days=days)
    anchor = Anchors(by_step={"sitting": Anchor(f"{on.isoformat()}:learning:lesson:1", on, at(on))})
    return replace(held or facts(**more), anchors={"sitting": anchor})


def test_after_weeks_away_the_chat_is_told_when_the_last_lesson_was_and_where_it_is():
    line = ("the last sittings: none in the last 14 days; the latest one was on 2027-02-15, and "
            "client/sittings/2027-02.md holds it")
    assert line in _summary(_closed_ago(21)).text and line not in _summary(_closed_ago(21), RunKind.CALL_REVIEW).text
    assert "none in the last" in _summary(_closed_ago(15)).text


def test_a_lesson_of_the_last_two_weeks_is_never_called_missing():
    assert "last sittings" not in _summary(_closed_ago(14)).text                # its record alone could not be shown
    listed = _summary(_closed_ago(1, facts(sittings=(YESTERDAY,)))).text
    assert "the last sittings, the latest first:" in listed and "none in the last" not in listed


def test_a_calls_review_gets_the_stage_the_words_due_and_the_open_wishes():
    text = _summary(facts(STAGE, PACE, WISH, OVER, sittings=(YESTERDAY,), words_due=7), RunKind.CALL_REVIEW).text
    assert text.endswith("\n".join([
        "the course now:", "- stage: learning-sentences (since 2027-02-27)", "- words due today: 7",
        'HOW → client/about.md · wants to be coached: wish-1 "toy wish one"']))
    assert "wants to be coached" not in _summary(facts(OVER), RunKind.CALL_REVIEW).text


def test_a_reminder_carries_the_wishes_and_no_section_of_the_course():
    text = _summary(facts(STAGE, PACE, WISH, sittings=(YESTERDAY,), words_due=7), RunKind.REMINDER).text
    assert "words due" not in text and "lessons" not in text and text.endswith('wants to be coached: wish-1 "toy wish one"')
    assert "WORDS" not in text and "due today" not in text and "last sittings" not in text


def test_the_daily_message_leaves_the_words_to_its_event_and_shows_the_last_lesson_and_the_wishes():
    held = replace(facts(STAGE, PACE, WISH, sittings=(YESTERDAY,), words_due=7), day_message=DayMessage(DayRow.PRACTICE))
    text = _summary(held, RunKind.DAY_MESSAGE).text
    assert "WORDS" not in text and "due today" not in text
    assert "the last sittings" in text and "wish-1" in text and "- stage: learning-sentences" in text


def test_two_full_lessons_fit_their_section_and_a_longer_text_is_cut_in_its_own_line():
    full = [lesson(DAY - timedelta(days=d), items=tuple(f"G{d}{n}" for n in range(6)), can_dos=("CD001", "CD002"),
                   phrases="toy " * 40, homework="toy " * 500) for d in (2, 1)]
    summary = _summary(facts(sittings=tuple(full), words_due=7))
    assert "the last sittings" not in summary.cut
    assert summary.text.count("homework \"toy toy") == 2
