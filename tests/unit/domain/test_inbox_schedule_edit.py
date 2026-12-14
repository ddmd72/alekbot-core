"""One owner inbox type's schedule as Cabinet Settings edits it (VOICE_NOTES_RFC §9.5, §9.10): an edit is one schedule's
whole state, the type-family fields it does not name are removed, quiet hours are set only when named and never removed,
a field of another schedule is refused, and every value is judged by its registry declaration."""
from datetime import time

import pytest

from src.domain.field_update import UNSET
from src.domain.inbox_schedule_edit import EditRefusal, ScheduleEdit, schedule_edit, schedule_view
from src.domain.owner_inbox_policy import InboxSchedule, InboxSettings, QuietHours
from src.domain.setting_registry import SettingRef

VOICE = "voice_note"
MEMBERS = (VOICE, "memory_submission")
SCHEDULE = SettingRef("inbox_schedule", VOICE)
TIMES = SettingRef("inbox_run_times", VOICE)
DAYS = SettingRef("inbox_interval_days", VOICE)
QUIET = SettingRef("inbox_quiet_hours")


def writes(body):
    edit = schedule_edit(VOICE, body, MEMBERS)
    assert isinstance(edit, ScheduleEdit), edit
    return dict(edit.writes)


@pytest.mark.parametrize("body, expected", [
    ({"schedule": "daily", "run_times": ["08:30", "13:00", "19:00"]},
     {SCHEDULE: "daily", TIMES: ["08:30", "13:00", "19:00"], DAYS: UNSET}),
    ({"schedule": "daily"}, {SCHEDULE: "daily", TIMES: UNSET, DAYS: UNSET}),                 # the times inherit again
    ({"schedule": "interval", "interval_days": 3, "run_times": ["08:30"]},
     {SCHEDULE: "interval", TIMES: ["08:30"], DAYS: 3}),
    ({"schedule": "interval", "interval_days": 3}, {SCHEDULE: "interval", TIMES: UNSET, DAYS: 3}),
    ({"schedule": "immediate"}, {SCHEDULE: "immediate", TIMES: UNSET, DAYS: UNSET}),          # quiet hours kept
    ({"schedule": "immediate", "quiet_hours": "22:30-07:00"},
     {SCHEDULE: "immediate", TIMES: UNSET, DAYS: UNSET, QUIET: "22:30-07:00"}),
    ({"schedule": "on_demand"}, {SCHEDULE: "on_demand", TIMES: UNSET, DAYS: UNSET}),
])
def test_an_edit_sets_the_chosen_schedule_and_its_own_fields_and_clears_the_others(body, expected):
    assert writes(body) == expected


def test_an_edit_writes_only_this_types_members_and_the_inbox_wide_quiet_hours():
    refs = writes({"schedule": "immediate", "quiet_hours": "23:00-08:00"})
    assert {ref.member for ref in refs} == {VOICE, None} and {r.key for r in refs if r.member is None} == {QUIET.key}


@pytest.mark.parametrize("body, refusal", [
    (None, EditRefusal.BODY),
    (["daily"], EditRefusal.BODY),
    ({"schedule": "daily", "to_cabinet_days": 3}, EditRefusal.BODY),                 # a key that is no field here
    ({}, EditRefusal.SCHEDULE),
    ({"schedule": "weekly"}, EditRefusal.SCHEDULE),
    ({"schedule": "daily", "interval_days": 3}, EditRefusal.FIELD),
    ({"schedule": "daily", "quiet_hours": "23:00-08:00"}, EditRefusal.FIELD),
    ({"schedule": "on_demand", "run_times": ["08:30"]}, EditRefusal.FIELD),
    ({"schedule": "immediate", "run_times": ["08:30"]}, EditRefusal.FIELD),
    ({"schedule": "interval", "run_times": ["08:30"]}, EditRefusal.INTERVAL_DAYS),     # no built-in interval to inherit
    ({"schedule": "interval", "interval_days": 3, "run_times": ["08:30", "20:00"]}, EditRefusal.RUN_TIMES),
])
def test_an_edit_that_is_not_one_schedules_whole_state_is_refused(body, refusal):
    assert schedule_edit(VOICE, body, MEMBERS) is refusal


@pytest.mark.parametrize("body, refusal", [
    # the registry's own rules: the time list's form (1-4 `HH:MM`, none twice), the interval's range, the range's form
    ({"schedule": "daily", "run_times": []}, EditRefusal.RUN_TIMES),
    ({"schedule": "daily", "run_times": ["8:30"]}, EditRefusal.RUN_TIMES),
    ({"schedule": "daily", "run_times": ["24:00"]}, EditRefusal.RUN_TIMES),
    ({"schedule": "daily", "run_times": ["08:30", "08:30"]}, EditRefusal.RUN_TIMES),
    ({"schedule": "daily", "run_times": ["06:00", "08:30", "12:00", "18:00", "21:00"]}, EditRefusal.RUN_TIMES),
    ({"schedule": "daily", "run_times": "08:30"}, EditRefusal.RUN_TIMES),
    ({"schedule": "daily", "run_times": None}, EditRefusal.RUN_TIMES),
    ({"schedule": "interval", "interval_days": 31}, EditRefusal.INTERVAL_DAYS),
    ({"schedule": "interval", "interval_days": 0}, EditRefusal.INTERVAL_DAYS),
    ({"schedule": "interval", "interval_days": "3"}, EditRefusal.INTERVAL_DAYS),
    ({"schedule": "interval", "interval_days": True}, EditRefusal.INTERVAL_DAYS),
    ({"schedule": "immediate", "quiet_hours": "23-08"}, EditRefusal.QUIET_HOURS),
    ({"schedule": "immediate", "quiet_hours": None}, EditRefusal.QUIET_HOURS),
])
def test_every_value_is_judged_by_its_registry_declaration(body, refusal):
    assert schedule_edit(VOICE, body, MEMBERS) is refusal


def test_a_type_that_is_not_registered_is_refused():
    assert schedule_edit("bank_charge", {"schedule": "daily"}, MEMBERS) is EditRefusal.SCHEDULE


def test_the_view_is_the_edits_own_form():
    settings = InboxSettings(schedule=InboxSchedule.DAILY, run_times=(time(13, 0), time(8, 30)),
                             quiet_hours=QuietHours(time(22, 30), time(7, 0)))
    assert schedule_view(settings) == {"schedule": "daily", "run_times": ["13:00", "08:30"], "interval_days": None,
                                       "quiet_hours": "22:30-07:00"}


def test_the_writes_by_their_path_in_the_users_profile():
    edit = schedule_edit(VOICE, {"schedule": "immediate", "quiet_hours": "22:30-07:00"}, MEMBERS)
    assert isinstance(edit, ScheduleEdit)
    assert edit.user_paths() == {"config.inbox_schedule.voice_note": "immediate",
                                 "config.inbox_run_times.voice_note": UNSET,
                                 "config.inbox_interval_days.voice_note": UNSET,
                                 "config.inbox_quiet_hours": "22:30-07:00"}
