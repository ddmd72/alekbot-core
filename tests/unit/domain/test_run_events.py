"""Which code events a project run starts with (`domain/run_events.py`): each trigger fires exactly when the owner's
rule says (2026-12-07) and not otherwise."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from src.domain.external_task_entry import REMINDER_RUN_ORIGIN
from src.domain.playbook import WORKER_RESULT_RUN_ORIGIN, PlaybookEvent
from src.domain.run_events import RunEventFacts, events_for_run

NOW = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)
E = PlaybookEvent

# An owner's message in a project of generation 2 that the owner wrote in yesterday, with nothing from outside: no event.
PLAIN = RunEventFacts(run_origin="chat", owner_turn=True, generation=2, after_fold=False, now=NOW,
                      owner_turn_stored=True, last_owner_turn_at=NOW - timedelta(days=1), outside_items=0)
NEW = replace(PLAIN, generation=0, owner_turn_stored=False, last_owner_turn_at=None)


@pytest.mark.parametrize("facts, expected", [
    (PLAIN, ()),
    # project opened: the first owner run of generation 0 with no owner turn ever stored
    (NEW, (E.PROJECT_OPENED,)),
    (replace(NEW, owner_turn=False, run_origin=REMINDER_RUN_ORIGIN), ()),          # a reminder runs first
    (replace(NEW, owner_turn=False, run_origin=WORKER_RESULT_RUN_ORIGIN), (E.WORKER_RESULT,)),
    (replace(NEW, owner_turn_stored=True, last_owner_turn_at=NOW - timedelta(hours=1)), ()),  # the second owner turn
    (replace(NEW, owner_turn_stored=None), ()),                                     # storage not read
    (replace(NEW, generation=1, after_fold=True), (E.FOLD,)),                       # past generation 0: never opened
    # owner returns: the previous owner turn 14 days or more ago
    (replace(PLAIN, last_owner_turn_at=NOW - timedelta(days=14)), (E.OWNER_RETURNS,)),
    (replace(PLAIN, last_owner_turn_at=NOW - timedelta(days=40)), (E.OWNER_RETURNS,)),
    (replace(PLAIN, last_owner_turn_at=NOW - timedelta(days=13)), ()),
    (replace(PLAIN, last_owner_turn_at=NOW - timedelta(days=14) + timedelta(seconds=1)), ()),
    (replace(PLAIN, last_owner_turn_at=None), ()),                                  # no mark stored
    (replace(PLAIN, last_owner_turn_at=NOW - timedelta(days=30), owner_turn=False,
             run_origin=REMINDER_RUN_ORIGIN), ()),                                  # a reminder is no return
    (replace(PLAIN, last_owner_turn_at=(NOW - timedelta(days=14)).replace(tzinfo=None)),
     (E.OWNER_RETURNS,)),                                                           # a naive stored mark reads as UTC
    # many items: five or more outside items in the run
    (replace(PLAIN, outside_items=4), ()),
    (replace(PLAIN, outside_items=5), (E.MANY_ITEMS,)),
    (replace(PLAIN, owner_turn=False, run_origin="background:daily_email_review", outside_items=12), (E.MANY_ITEMS,)),
    # several at once, each once, in the enum's order
    (replace(NEW, outside_items=6), (E.PROJECT_OPENED, E.MANY_ITEMS)),
    (replace(PLAIN, run_origin=WORKER_RESULT_RUN_ORIGIN, owner_turn=False, after_fold=True, outside_items=5),
     (E.WORKER_RESULT, E.FOLD, E.MANY_ITEMS)),
])
def test_the_events_of_a_run(facts, expected):
    assert events_for_run(facts) == expected


def test_the_thresholds_are_the_callers():
    facts = replace(PLAIN, last_owner_turn_at=NOW - timedelta(days=3), outside_items=2)
    assert events_for_run(facts) == ()
    assert events_for_run(facts, owner_return_gap=timedelta(days=3), many_items_min=2) == (E.OWNER_RETURNS,
                                                                                           E.MANY_ITEMS)


@pytest.mark.parametrize("project_type, default, expected", [
    ("learning", 14, 7),
    ("learning", 3, 7),          # the general knob sets only the default
    ("goal", 14, 14),
    ("area", 14, 14),
    ("work", 10, 10),
    ("case", 14, 14),
    ("unknown", 14, 14),
])
def test_the_owner_return_gap_is_the_types_own_where_it_has_one(project_type, default, expected):
    from src.domain.run_events import owner_return_gap_days
    assert owner_return_gap_days(project_type, default) == expected


def test_a_learners_return_after_a_week_fires_once():
    # Learning's own gap (7 days): the learner's first message after a week of silence is the return; the next one is
    # measured from that message, whose start the store keeps as the last owner turn, so it fires nothing.
    from src.domain.run_events import OWNER_RETURN_GAP_DAYS_BY_TYPE, owner_return_gap_days
    from src.domain.moment_vocabulary import ContourType
    gap = timedelta(days=owner_return_gap_days("learning", 14))
    assert gap == timedelta(days=7) == timedelta(days=OWNER_RETURN_GAP_DAYS_BY_TYPE[ContourType.LEARNING])
    back = replace(PLAIN, last_owner_turn_at=NOW - timedelta(days=7))
    assert events_for_run(back, owner_return_gap=gap) == (E.OWNER_RETURNS,)
    after = replace(PLAIN, now=NOW + timedelta(minutes=5), last_owner_turn_at=NOW)
    assert events_for_run(after, owner_return_gap=gap) == ()
    assert events_for_run(replace(PLAIN, last_owner_turn_at=NOW - timedelta(days=6)), owner_return_gap=gap) == ()


# A Learning run's return is measured by the learner's silent days (`quiet_days`, the silence ladder's count from the
# last owner turn or call), never by the time since the last owner turn.
LEARNER = replace(PLAIN, last_owner_turn_at=None, quiet_days=0)
WEEK = timedelta(days=7)


@pytest.mark.parametrize("quiet, fires", [(0, False), (1, False), (6, False), (7, True), (30, True)])
def test_a_learners_return_counts_silent_learner_days(quiet, fires):
    assert events_for_run(replace(LEARNER, quiet_days=quiet), owner_return_gap=WEEK) == (
        (E.OWNER_RETURNS,) if fires else ())


def test_a_learner_who_kept_calling_is_not_returning_however_long_since_they_wrote():
    # The last owner turn was 30 days ago, but a call yesterday makes one silent day: the owner turn's time is not read.
    kept_calling = replace(LEARNER, last_owner_turn_at=NOW - timedelta(days=30), quiet_days=1)
    assert events_for_run(kept_calling, owner_return_gap=WEEK) == ()


def test_a_learners_silence_is_no_return_on_a_run_the_learner_did_not_start():
    clock = replace(LEARNER, owner_turn=False, run_origin="background:learning_clock", quiet_days=7)
    assert events_for_run(clock, owner_return_gap=WEEK) == ()


def test_the_learning_gap_is_the_silence_ladders_week():
    from src.domain.learning_silence import QUIET_DAYS
    from src.domain.moment_vocabulary import ContourType
    from src.domain.run_events import OWNER_RETURN_GAP_DAYS_BY_TYPE
    assert OWNER_RETURN_GAP_DAYS_BY_TYPE[ContourType.LEARNING] == QUIET_DAYS


# ------------------------------------------------------------------------------------------------ the lesson
# While the project's open session is a lesson (the session record, `learning_state_layer.md` §4), every Learning owner
# turn carries one lesson event, unranked; nothing on a background run or when the session was not read.

LESSON_NOW = datetime(2026, 12, 17, 18, 0, tzinfo=timezone.utc)
LESSON_TURN = RunEventFacts(run_origin="chat", owner_turn=True, generation=3, after_fold=False, now=LESSON_NOW,
                            owner_turn_stored=True, lesson_open=True)


@pytest.mark.parametrize("facts, expected", [
    (LESSON_TURN, (E.LESSON_OPEN,)),
    # no lesson session open (none, another kind, or the sheet was sent): no card
    (replace(LESSON_TURN, lesson_open=False), ()),
    # the session record was not read (another type, a failed read): no card on a guess
    (replace(LESSON_TURN, lesson_open=None), ()),
    # a background run (the learning clock, a reminder) carries no lesson card
    (replace(LESSON_TURN, owner_turn=False, run_origin=REMINDER_RUN_ORIGIN), ()),
])
def test_the_lesson_event_of_a_run(facts, expected):
    assert tuple(e for e in events_for_run(facts) if e is E.LESSON_OPEN) == expected


def test_the_lesson_event_rides_with_the_other_run_start_events():
    assert events_for_run(replace(LESSON_TURN, generation=4, after_fold=True)) == (E.FOLD, E.LESSON_OPEN)


# ------------------------------------------------------------------------------------------------ the run's own gap
# The gap a run's start hands in (COACHING_PLATFORM_RFC §5.7 hook 1, `RunStart.return_gap_days`) is the run's, whatever
# the type's table or the general knob says.

@pytest.mark.parametrize("project_type, default, given, expected", [
    ("goal", 14, 3, 3),
    ("learning", 14, 10, 10),         # the run's own gap outranks the type's table
    ("area", 14, 0, 0),
    ("goal", 14, None, 14),           # none handed in: as before
    ("learning", 14, None, 7),
])
def test_a_return_gap_the_run_hands_in_is_the_runs_own(project_type, default, given, expected):
    from src.domain.run_events import owner_return_gap_days
    assert owner_return_gap_days(project_type, default, return_gap_days=given) == expected
