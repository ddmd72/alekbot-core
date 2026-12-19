"""A Learning project's session (`domain/learning_session.py`, alek-ops `designs/learning_state_layer.md` §4): at most
one open, an open on the same item replaces its why and plan, the tutor never opens a lesson, the text caps, the last
learner turn moves forward only, the 7-day close and the lapse."""
from datetime import datetime, timedelta, timezone

import pytest

from src.domain.learning_session import (
    LESSON_KIND,
    PLAN_MAX_STEPS,
    SESSION_EXPIRY,
    OpenDecision,
    days_since_last_learner_turn,
    new_session,
    open_decision,
    session_after_learner_turn,
    session_expired,
    session_lapsed,
    session_text_problem,
)
from src.domain.lesson_pause import LessonPause

T0 = datetime(2026, 12, 18, 19, 0, tzinfo=timezone.utc)
PLAN = ["task with four question places", "explain", "noticing", "practice", "free task"]
SESSION = new_session("first meeting with a grammar form", "the garden group meeting on Monday needs questions", PLAN,
                      "G09c", T0)
LESSON = new_session(LESSON_KIND, "", [], "B06", T0)


def test_a_new_session_counts_its_first_step_from_the_run_that_opened_it():
    assert SESSION.last_learner_turn_at == T0 and SESSION.item == "G09c" and SESSION.plan == PLAN


@pytest.mark.parametrize("current, kind, item, by_code, decision", [
    (None, "a check", "G01", False, OpenDecision.OPEN),
    (None, "a check", None, False, OpenDecision.OPEN),
    (SESSION, "first meeting with a grammar form", "G09c", False, OpenDecision.REPLACE),   # same item: why and plan
    (LESSON, "phrase lesson", "B06", False, OpenDecision.REPLACE),          # the tutor plans the lesson code opened
    (SESSION, "a check", "G01", False, OpenDecision.REFUSED_ANOTHER_OPEN),
    (SESSION.model_copy(update={"item": None}), "a check", None, False, OpenDecision.REFUSED_ANOTHER_OPEN),
    (None, LESSON_KIND, "B06", False, OpenDecision.REFUSED_LESSON_KIND),
    (None, LESSON_KIND, "B06", True, OpenDecision.OPEN),                    # a lesson phrase opens the lesson
    (SESSION, LESSON_KIND, "B06", True, OpenDecision.REFUSED_ANOTHER_OPEN),  # another session open: no lesson opens
    (LESSON, LESSON_KIND, "B06", True, OpenDecision.ALREADY_OPEN),          # the next phrase of the open lesson
    (SESSION.model_copy(update={"item": "B06"}), LESSON_KIND, "B06", True, OpenDecision.ALREADY_OPEN),  # its block
], ids=["none-open", "none-open-no-item", "same-item", "plans-the-lesson", "another-item", "no-item-never-matches",
        "tutor-lesson", "code-lesson", "code-lesson-over-another", "next-phrase-of-the-lesson",
        "phrase-on-the-sessions-block"])
def test_at_most_one_session_is_open(current, kind, item, by_code, decision):
    assert open_decision(current, kind, item, by_code=by_code) is decision


@pytest.mark.parametrize("kind, why, plan, problem", [
    ("a check", "the garden shed plan needs numbers", ["ask", "answer"], None),
    ("k" * 60, "w" * 200, ["s" * 60] * PLAN_MAX_STEPS, None),
    ("k" * 61, "why", ["step"], "kind:"),
    (" ", "why", ["step"], "kind:"),
    ("a check", "w" * 201, ["step"], "why:"),
    ("a check", "", ["step"], "why:"),
    ("a check", "why", [], "plan:"),
    ("a check", "why", ["step"] * (PLAN_MAX_STEPS + 1), "plan:"),
    ("a check", "why", ["step", "s" * 61], "plan step 2:"),
    ("a check", "why", ["step", "  "], "plan step 2:"),
], ids=["fits", "at-the-caps", "kind-long", "kind-blank", "why-long", "why-empty", "no-plan", "plan-long",
        "step-long", "step-blank"])
def test_the_tutors_words_are_capped(kind, why, plan, problem):
    found = session_text_problem(kind, why, plan)
    assert (found is None) if problem is None else (found is not None and found.startswith(problem))


def test_the_last_learner_turn_moves_forward_only():
    later = T0 + timedelta(hours=2)
    assert session_after_learner_turn(SESSION, later) == SESSION.model_copy(update={"last_learner_turn_at": later})
    assert session_after_learner_turn(SESSION, T0) is None                       # the same mark: nothing to write
    assert session_after_learner_turn(SESSION, T0 - timedelta(minutes=1)) is None
    assert session_after_learner_turn(None, later) is None                       # no session open


@pytest.mark.parametrize("age, expired, days", [
    (timedelta(0), False, 0),
    (timedelta(hours=23, minutes=59), False, 0),
    (timedelta(days=6), False, 6),
    (timedelta(days=6, hours=23, minutes=59), False, 6),
    (SESSION_EXPIRY, True, 7),
    (timedelta(days=9), True, 9),
], ids=["now", "within-a-day", "six-days", "just-under-seven", "seven-days", "nine-days"])
def test_a_session_closes_after_seven_days_without_a_learner_turn(age, expired, days):
    assert session_expired(SESSION, T0 + age) is expired
    assert days_since_last_learner_turn(SESSION, T0 + age) == days


def test_a_naive_stored_mark_reads_as_utc_and_the_age_is_never_negative():
    naive = SESSION.model_copy(update={"last_learner_turn_at": T0.replace(tzinfo=None)})
    assert session_expired(naive, T0 + SESSION_EXPIRY) is True
    assert days_since_last_learner_turn(naive, T0 - timedelta(hours=1)) == 0


def test_the_lapse_is_the_lessons_rule_applied_to_any_open_session():
    pause = LessonPause(previous_owner_turn_at=T0, idle_delay=timedelta(hours=2))
    assert session_lapsed(SESSION, pause, T0 + timedelta(hours=2)) is True
    assert session_lapsed(SESSION, pause, T0 + timedelta(hours=1)) is False
    assert session_lapsed(SESSION, LessonPause(restarted=True), T0) is True       # the owner's own cut
    assert session_lapsed(None, LessonPause(restarted=True), T0) is False         # nothing open, nothing lapses


@pytest.mark.parametrize("kind", ["", LESSON_KIND, "a check"], ids=["no-kind", "kind-lesson", "another-kind"])
def test_an_open_on_the_open_sessions_item_replaces_whatever_kind_it_sent(kind):
    assert open_decision(LESSON, kind, "B06") is OpenDecision.REPLACE
    assert open_decision(SESSION, kind, "G09c") is OpenDecision.REPLACE


def test_kind_lesson_on_another_item_is_still_refused_to_the_tutor():
    assert open_decision(None, LESSON_KIND, "B06") is OpenDecision.REFUSED_LESSON_KIND
    assert open_decision(LESSON, LESSON_KIND, "B05") is OpenDecision.REFUSED_LESSON_KIND


def test_a_replace_needs_no_kind_but_keeps_the_caps_of_why_and_plan():
    assert session_text_problem("", "why", ["step"], replace=True) is None
    assert session_text_problem("k" * 100, "why", ["step"], replace=True) is None
    assert session_text_problem("", "w" * 201, ["step"], replace=True).startswith("why:")
    assert session_text_problem("", "why", [], replace=True).startswith("plan:")
    assert session_text_problem("", "why", ["step"]).startswith("kind:")
