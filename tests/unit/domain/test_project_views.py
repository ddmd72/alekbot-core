"""The code views of a project's `state.md` and the Leitner step (PROJECT_CHANNELS_RFC §5.7): every date-derived text
is computed by code from items and records, never carried as model text."""
from datetime import date

import pytest

from src.domain.project_template import ProjectType
from src.domain.project_views import (
    NO_GAPS,
    NO_RECURRING_MISTAKES,
    NOTHING_DUE,
    DueEntry,
    LeitnerFields,
    PassportFacts,
    add_cadence,
    chronology_gaps,
    distance,
    due_entries,
    leitner_step,
    render_due,
    render_gaps,
    render_passport,
    render_recurring_mistakes,
)

ON = date(2026, 11, 2)


@pytest.mark.parametrize("start, count, unit, expected", [
    (date(2026, 11, 2), 3, "d", date(2026, 11, 5)),
    (date(2026, 11, 2), 2, "w", date(2026, 11, 16)),
    (date(2026, 11, 2), 1, "m", date(2026, 12, 2)),
    (date(2026, 11, 2), 2, "m", date(2027, 1, 2)),
    (date(2026, 1, 31), 1, "m", date(2026, 2, 28)),  # clamped to the month's end
    (date(2026, 12, 15), 13, "m", date(2028, 1, 15)),
])
def test_a_cadence_moves_a_date_by_days_weeks_or_calendar_months(start, count, unit, expected):
    assert add_cadence(start, count, unit) == expected


def test_goal_due_lists_open_milestones_near_or_past_their_target_by_date():
    milestones = [
        ("MS1", {"milestone": "Milestone one", "target": "2026-11-20", "status": "open"}),   # far: 18 days
        ("MS2", {"milestone": "Milestone two", "target": "2026-11-16", "status": "open"}),   # near: 14 days
        ("MS3", {"milestone": "Milestone three", "target": "2026-10-30", "status": "open"}),  # overdue
        ("MS4", {"milestone": "Milestone four", "target": "2026-10-01", "status": "done"}),  # closed
        ("MS5", {"milestone": "Milestone five", "target": "", "status": "open"}),            # no date
    ]
    assert due_entries(ProjectType.GOAL, milestones, [], ON) == [
        DueEntry("MS3", "Milestone three", date(2026, 10, 30)), DueEntry("MS2", "Milestone two", date(2026, 11, 16))]


def test_goal_due_lists_waits_from_their_chase_day_on_beside_the_milestones():
    milestones = [("MS1", {"milestone": "Milestone one", "target": "2026-11-10", "status": "open"})]
    waits = [
        ("WF1", {"who": "owner", "what": "Send draft one", "since": "2026-10-20", "next_check": "2026-11-02"}),   # today
        ("WF2", {"who": "Person one", "what": "Reply one", "since": "2026-10-01", "next_check": "2026-10-28"}),  # passed
        ("WF3", {"who": "Person two", "what": "Reply two", "since": "2026-10-30", "next_check": "2026-11-03"}),  # tomorrow
        ("WF4", {"who": "Person three", "what": "Reply three", "since": "2026-10-30", "next_check": ""}),       # no day
    ]
    assert due_entries(ProjectType.GOAL, milestones, [], ON, waits=waits) == [
        DueEntry("WF2", "Person one: Reply one", date(2026, 10, 28)),
        DueEntry("WF1", "owner: Send draft one", date(2026, 11, 2)),
        DueEntry("MS1", "Milestone one", date(2026, 11, 10))]
    assert render_due(due_entries(ProjectType.GOAL, [], [], ON, waits=waits[:1]), ON) == \
        "WF1 · owner: Send draft one · 2026-11-02 · today"


def test_case_due_lists_open_deadlines_within_the_window():
    deadlines = [("DL1", {"date": "2026-11-10", "what": "Deadline one", "status": "open"}),
                 ("DL2", {"date": "2026-12-30", "what": "Deadline two", "status": "open"}),
                 ("DL3", {"date": "2026-11-03", "what": "Deadline three", "status": "dropped"})]
    assert due_entries(ProjectType.CASE, deadlines, [], ON) == [DueEntry("DL1", "Deadline one", date(2026, 11, 10))]


def test_area_due_lists_checks_whose_cadence_has_come_round_and_checks_never_done():
    checks = [
        ("RC1", {"what": "Check one", "cadence": "1w", "last_done": "2026-10-20"}),  # due 10-27: overdue
        ("RC2", {"what": "Check two", "cadence": "1m", "last_done": "2026-10-20"}),  # due 11-20: not yet
        ("RC3", {"what": "Check three", "cadence": "2d", "last_done": ""}),          # never done: due now
        ("RC4", {"what": "Check four", "cadence": "", "last_done": "2026-10-01"}),   # no cadence: skipped
        ("RC5", {"what": "Check five", "cadence": "1d", "last_done": "2026-13-01"}),  # unreadable date: skipped
        ("RC6", {"what": "Check six", "cadence": "3d", "last_done": "2026-10-30"}),  # due today
    ]
    assert due_entries(ProjectType.AREA, checks, [], ON) == [
        DueEntry("RC1", "Check one", date(2026, 10, 27)), DueEntry("RC3", "Check three", ON),
        DueEntry("RC6", "Check six", ON)]


def test_review_items_due_within_the_window_join_any_type_and_work_has_none_of_its_own():
    reviews = [("Q1", {"item": "Item one", "due": "2026-11-04"}), ("Q2", {"item": "Item two", "due": "2026-11-05"}),
               ("Q3", {"item": "Item three", "due": ""})]
    items = [("PT1", {"unit": "Unit one"})]
    assert due_entries(ProjectType.WORK, items, reviews, ON, review_window_days=2) == [
        DueEntry("Q1", "Item one", date(2026, 11, 4))]
    assert due_entries(None, [], reviews, ON) == []


@pytest.mark.parametrize("when, expected", [
    (date(2026, 11, 2), "today"), (date(2026, 11, 3), "in 1 day"), (date(2026, 11, 5), "in 3 days"),
    (date(2026, 11, 1), "1 day overdue"), (date(2026, 10, 30), "3 days overdue")])
def test_distance_says_how_far_a_date_is(when, expected):
    assert distance(when, ON) == expected


def test_the_due_view_is_one_line_per_entry_or_one_line_of_none():
    entries = [DueEntry("MS3", "Milestone three", date(2026, 10, 30)), DueEntry("Q1", "", date(2026, 11, 2))]
    assert render_due(entries, ON) == ("MS3 · Milestone three · 2026-10-30 · 3 days overdue\n"
                                       "Q1 · - · 2026-11-02 · today")
    assert render_due([], ON) == NOTHING_DUE


def test_the_passport_shows_the_project_status_counts_and_the_nearest_date():
    facts = PassportFacts(name="Demo project", project_type=ProjectType.GOAL, status="active", fold_date=ON,
                          item_counts=[("Milestones", 2), ("Risks", 0), ("Decisions in force", 1)],
                          due=[DueEntry("MS2", "Milestone two", date(2026, 11, 5))])
    assert render_passport(facts) == ("name: Demo project\ntype: goal\nstatus: active\nlast fold: 2026-11-02\n"
                                      "open items: 3 (Milestones 2, Decisions in force 1)\n"
                                      "due: 1, nearest 2026-11-05 (in 3 days)")


def test_a_passport_with_nothing_known_says_so():
    facts = PassportFacts(name="Demo project", project_type=None, status=None, fold_date=ON, item_counts=[], due=[])
    assert render_passport(facts) == ("name: Demo project\ntype: -\nstatus: -\nlast fold: 2026-11-02\n"
                                      "open items: 0\ndue: nothing")


def test_gaps_are_stretches_of_more_than_the_threshold_between_event_dates():
    events = [("EV1", {"event_date": "2026-06-01"}), ("EV2", {"event_date": "2026-07-01"}),  # 30 days: no gap
              ("EV3", {"event_date": "2026-09-01"}), ("EV4", {"event_date": "2026-09-01"}),
              ("EV5", {"event_date": "bad"}), ("EV6", {"event_date": "2026-10-15"})]
    gaps = chronology_gaps(events)
    assert gaps == [(date(2026, 7, 1), date(2026, 9, 1)), (date(2026, 9, 1), date(2026, 10, 15))]
    assert render_gaps(gaps) == ("2026-07-01 to 2026-09-01: no events for 62 days\n"
                                 "2026-09-01 to 2026-10-15: no events for 44 days")
    assert render_gaps([]) == NO_GAPS


def test_recurring_mistakes_list_open_repeats_and_review_items_past_the_lapse_count():
    mistakes = [
        ("M1", {"what": "Mistake one", "times_seen": "3", "status": "open", "prevention_rule": "Rule one"}),
        ("M2", {"what": "Mistake two", "times_seen": "1", "status": "open"}),
        ("M3", {"what": "Mistake three", "times_seen": "4", "status": "fixed"}),
        ("M4", {"what": "", "times_seen": "2", "status": "open", "prevention_rule": ""}),
        ("M5", {"what": "Mistake five", "times_seen": "x", "status": "open"}),
    ]
    reviews = [("Q1", {"item": "Item one", "lapses": "4"}), ("Q2", {"item": "Item two", "lapses": "3"}),
               ("Q3", {"item": "", "lapses": ""})]
    assert render_recurring_mistakes(mistakes, reviews, leech_lapses=4) == (
        "M1 · Mistake one · seen 3 · Rule one\nM4 · - · seen 2\nQ1 · Item one · lapses 4 · rework")
    assert render_recurring_mistakes([], reviews, leech_lapses=5) == NO_RECURRING_MISTAKES


@pytest.mark.parametrize("box, lapses, result, expected", [
    (1, 0, "pass", LeitnerFields(2, date(2026, 11, 5), 0)),
    (4, 1, "pass", LeitnerFields(5, date(2026, 12, 2), 1)),
    (5, 1, "pass", LeitnerFields(5, date(2026, 12, 2), 1)),    # the top box keeps it
    (3, 2, "partial", LeitnerFields(3, date(2026, 11, 9), 2)),  # partial: same box, no lapse
    (4, 2, "fail", LeitnerFields(1, date(2026, 11, 3), 3)),     # fail: box 1, one more lapse
])
def test_the_leitner_step_moves_the_box_sets_the_due_date_and_counts_lapses(box, lapses, result, expected):
    assert leitner_step(box, lapses, result, ON) == expected


@pytest.mark.parametrize("box, result, message", [(0, "pass", "box 0 is outside"), (6, "pass", "box 6 is outside"),
                                                  (1, "skipped", "review result 'skipped'")])
def test_the_leitner_step_refuses_a_box_or_result_it_does_not_know(box, result, message):
    with pytest.raises(ValueError, match=message):
        leitner_step(box, 0, result, ON)
