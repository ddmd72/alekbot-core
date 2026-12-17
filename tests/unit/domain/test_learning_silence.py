"""The silence ladder of a Learning project (`domain/learning_silence.py`, method P18): the last active day from the
stored owner turn and the kept calls, the round's cut after two full silent days, the comeback line on the day the
silence reaches a week and nothing past it."""
from datetime import date, datetime, timezone

import pytest

from src.domain.call_text_markdown import call_project_file_day, call_project_filename
from src.domain.learning_silence import (CUT_ROUND_CAP, QUIET_DAYS, ClockStep, call_days, clock_step, last_active_day,
                                         quiet_days, round_cap)
from src.domain.tutor_call_review_texts import TUTOR_CALL_ORIGIN, call_file_path
from src.domain.word_schedule import ROUND_CAP
from src.domain.workspace import WorkspaceEntry

SLUG = "vokabeln"
DAY = date(2026, 12, 10)


def _entry(path: str, origin: str = TUTOR_CALL_ORIGIN, live: bool = True) -> WorkspaceEntry:
    return WorkspaceEntry(path=path, generation=1, size=10, updated=datetime(2026, 12, 9, tzinfo=timezone.utc),
                          origin=origin, live=live)


@pytest.mark.parametrize("quiet, cap", [(0, ROUND_CAP), (1, ROUND_CAP), (2, ROUND_CAP), (3, CUT_ROUND_CAP),
                                        (6, CUT_ROUND_CAP)])
def test_the_round_is_cut_after_two_full_silent_days(quiet, cap):
    # D - L = 2 is one full silent day (the day between): 20; D - L = 3 is two full silent days: 15.
    assert round_cap(date.fromordinal(DAY.toordinal() - quiet), DAY) == cap


def test_no_known_activity_runs_no_ladder():
    assert round_cap(None, DAY) == ROUND_CAP and clock_step(None, DAY) is ClockStep.ROUND
    assert quiet_days(None, DAY) == 0


@pytest.mark.parametrize("quiet, step", [(6, ClockStep.ROUND), (QUIET_DAYS, ClockStep.COMEBACK),
                                         (8, ClockStep.NONE), (30, ClockStep.NONE)])
def test_the_comeback_line_is_the_exact_day_and_nothing_follows_it(quiet, step):
    assert clock_step(date.fromordinal(DAY.toordinal() - quiet), DAY) is step


def test_activity_after_the_day_counts_as_none_quiet():
    assert quiet_days(date(2026, 12, 11), DAY) == 0 and clock_step(date(2026, 12, 11), DAY) is ClockStep.ROUND


def test_the_last_active_day_is_the_later_of_the_owner_turn_and_the_calls():
    owner = datetime(2026, 12, 2, 23, 30, tzinfo=timezone.utc)      # the 3rd in Tokyo
    assert last_active_day(owner, "Asia/Tokyo", []) == date(2026, 12, 3)
    assert last_active_day(owner, "UTC", [date(2026, 12, 5), date(2026, 12, 1)]) == date(2026, 12, 5)
    assert last_active_day(owner, "UTC", [date(2026, 11, 30)]) == date(2026, 12, 2)
    assert last_active_day(None, "UTC", [date(2026, 11, 30)]) == date(2026, 11, 30)
    assert last_active_day(None, "UTC", []) is None


def test_a_call_day_is_read_from_a_live_kept_call_of_the_project_only():
    kept = call_file_path(SLUG, "call-2026-12-04-1830-0a1b2c3d.md")
    entries = [
        _entry(kept),
        _entry(call_file_path(SLUG, "call-2026-12-06-0900-ffffffff.md"), origin="chat"),    # a file the model wrote
        _entry(call_file_path(SLUG, "call-2026-12-07-0900-eeeeeeee.md"), live=False),       # deleted
        _entry(call_file_path(SLUG, "notes.md")),                                           # no call's name
        _entry(call_file_path("other", "call-2026-12-08-0900-dddddddd.md")),                # another project
        _entry(call_file_path(SLUG, "sub/call-2026-12-09-0900-cccccccc.md")),               # not directly in calls/
    ]
    assert call_days(SLUG, entries) == [date(2026, 12, 4)]


def test_the_call_file_day_reads_back_the_name_the_call_is_kept_under():
    assert call_project_file_day(call_project_filename(datetime(2026, 12, 4, 18, 30), [])) == date(2026, 12, 4)
    assert call_project_file_day("call-2026-12-04-1830-0a1b2c3d.md") == date(2026, 12, 4)
    assert call_project_file_day("call-2026-13-04-1830-0a1b2c3d.md") is None
    assert call_project_file_day("2026-12-04 18.30 Call.md") is None


def test_a_projects_last_active_day_takes_its_owner_turn_its_kept_calls_and_its_bound_call_day():
    from src.domain.learning_clock_state import LearningClockState
    from src.domain.learning_silence import project_last_active_day
    from src.domain.project import Project, ProjectExecutionSetting, ProjectSessionState
    from src.domain.user import PerformanceTier

    def project(owner_day, call_on):
        owner = datetime(owner_day.year, owner_day.month, owner_day.day, 9, tzinfo=timezone.utc) if owner_day else None
        return Project(user_id="u1", slug=SLUG, template="learning", provenance_key="amber-falcon-river",
                       execution=ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE,
                                                         thinking_effort="medium"),
                       created_at=datetime(2026, 11, 1, tzinfo=timezone.utc),
                       session=ProjectSessionState(last_finished_owner_turn_started_at=owner),
                       clock=LearningClockState(last_call_on=call_on) if call_on else None)
    kept = [_entry(call_file_path(SLUG, "call-2026-12-04-1830-0a1b2c3d.md"))]
    assert project_last_active_day(project(date(2026, 12, 2), date(2026, 12, 8)), "UTC", kept) == date(2026, 12, 8)
    assert project_last_active_day(project(date(2026, 12, 2), date(2026, 12, 3)), "UTC", kept) == date(2026, 12, 4)
    assert project_last_active_day(project(date(2026, 12, 6), None), "UTC", kept) == date(2026, 12, 6)
    assert project_last_active_day(project(None, date(2026, 12, 1)), "UTC", []) == date(2026, 12, 1)
    assert project_last_active_day(project(None, None), "UTC", []) is None
