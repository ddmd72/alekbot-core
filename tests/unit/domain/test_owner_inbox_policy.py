"""The owner inbox policy (VOICE_NOTES_RFC §9.2, §9.5, §9.10): schedule arithmetic in the owner's zone, the quiet hours,
the cross-field fallback to the built-in group, and the refusals of an inconsistent built-in or
invariant."""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from src.domain.owner_inbox_policy import (
    DEFAULT_QUIET_HOURS,
    InboxInvariants,
    InboxSchedule,
    InboxSettings,
    InboxTypePolicy,
    Provenance,
    QuietHours,
    after_quiet_hours,
    next_run,
    scheduled_due,
)
from tests.support.clock_instants import BERLIN, HELSINKI, REPEATED_HOUR, SKIPPED_HOUR, UTC, transition

BERLIN_TZ = ZoneInfo(BERLIN)
DAY = date(2026, 12, 1)                     # winter: Berlin is UTC+1
MORNING = time(8, 30)
EVENING = time(20, 0)
DAILY = InboxSettings(schedule=InboxSchedule.DAILY, run_times=(MORNING,))
INVARIANTS = InboxInvariants(provenance=Provenance.OWNER_DEVICE, wakes_bot=True)
POLICY = InboxTypePolicy(settings=DAILY, invariants=INVARIANTS)


def berlin(day: date, at: time) -> datetime:
    return datetime.combine(day, at, tzinfo=BERLIN_TZ).astimezone(UTC)


# ------------------------------------------------------------------------------------------------ next_run

@pytest.mark.parametrize("anchor, expected", [
    (berlin(DAY, time(6, 0)), berlin(DAY, MORNING)),                              # later the same day
    (berlin(DAY, MORNING), berlin(DAY + timedelta(days=1), MORNING)),             # strictly after the anchor
    (berlin(DAY, time(23, 59)), berlin(DAY + timedelta(days=1), MORNING)),
])
def test_daily_is_the_next_run_time_after_the_anchor(anchor, expected):
    assert next_run(DAILY, BERLIN, anchor) == expected


def test_daily_with_several_run_times_takes_the_next_of_them():
    twice = InboxSettings(schedule=InboxSchedule.DAILY, run_times=(EVENING, MORNING))

    assert next_run(twice, BERLIN, berlin(DAY, time(9, 0))) == berlin(DAY, EVENING)
    assert next_run(twice, BERLIN, berlin(DAY, time(21, 0))) == berlin(DAY + timedelta(days=1), MORNING)


def test_daily_counts_in_the_owners_zone():
    anchor = berlin(DAY, time(6, 0))
    assert next_run(DAILY, HELSINKI, anchor) == datetime.combine(DAY, MORNING, tzinfo=ZoneInfo(HELSINKI))


def test_interval_is_the_first_run_time_interval_days_owner_local_days_after_the_anchor():
    every_two = InboxSettings(schedule=InboxSchedule.INTERVAL, run_times=(EVENING, MORNING), interval_days=2)

    assert next_run(every_two, BERLIN, berlin(DAY, time(23, 30))) == berlin(DAY + timedelta(days=2), MORNING)


@pytest.mark.parametrize("schedule", [InboxSchedule.IMMEDIATE, InboxSchedule.ON_DEMAND])
def test_immediate_and_on_demand_have_no_clock(schedule):
    assert next_run(InboxSettings(schedule=schedule), BERLIN, berlin(DAY, MORNING)) is None


def test_a_run_time_in_the_spring_gap_lands_after_the_gap():
    skipped = SKIPPED_HOUR[BERLIN]
    settings = InboxSettings(schedule=InboxSchedule.DAILY, run_times=(skipped.naive.time(),))
    gap_start = transition(BERLIN, "spring", "T")

    due = next_run(settings, BERLIN, transition(BERLIN, "spring", "T-1m").utc)

    assert due == gap_start.utc + timedelta(minutes=30)          # 03:30 CEST: the wall time moved by the gap
    assert due.astimezone(BERLIN_TZ).date() == skipped.naive.date()


def test_a_run_time_in_the_repeated_autumn_hour_runs_on_its_first_pass_once():
    repeated = REPEATED_HOUR[BERLIN]
    settings = InboxSettings(schedule=InboxSchedule.DAILY, run_times=(repeated.wall.time(),))

    first = next_run(settings, BERLIN, repeated.fold0.utc - timedelta(minutes=1))
    after_first = next_run(settings, BERLIN, repeated.fold0.utc)

    assert first == repeated.fold0.utc
    assert after_first.astimezone(BERLIN_TZ).date() == repeated.wall.date() + timedelta(days=1)


def test_a_morning_run_keeps_its_wall_time_across_the_spring_change():
    day_before = transition(BERLIN, "spring", "T").utc.date() - timedelta(days=1)
    anchor = berlin(day_before, MORNING)

    due = next_run(DAILY, BERLIN, anchor)

    assert due.astimezone(BERLIN_TZ).time() == MORNING
    assert due - anchor == timedelta(hours=23)                   # the night lost an hour


# ------------------------------------------------------------------------------------------------ quiet hours

@pytest.mark.parametrize("local, expected", [
    ((DAY, time(23, 30)), (DAY + timedelta(days=1), time(8, 0))),     # before midnight: the end is tomorrow
    ((DAY, time(2, 0)), (DAY, time(8, 0))),                           # after midnight: the end is today
    ((DAY, time(23, 0)), (DAY + timedelta(days=1), time(8, 0))),      # the start is inside
    ((DAY, time(8, 0)), (DAY, time(8, 0))),                           # the end is outside
    ((DAY, time(12, 0)), (DAY, time(12, 0))),
])
def test_quiet_hours_crossing_midnight_move_an_instant_to_their_end(local, expected):
    assert after_quiet_hours(berlin(*local), DEFAULT_QUIET_HOURS, BERLIN) == berlin(*expected)


def test_quiet_hours_within_one_day_and_an_empty_range():
    lunch = QuietHours(time(13, 0), time(14, 0))
    none = QuietHours(time(9, 0), time(9, 0))

    assert after_quiet_hours(berlin(DAY, time(13, 30)), lunch, BERLIN) == berlin(DAY, time(14, 0))
    assert after_quiet_hours(berlin(DAY, time(23, 30)), lunch, BERLIN) == berlin(DAY, time(23, 30))
    assert after_quiet_hours(berlin(DAY, time(9, 0)), none, BERLIN) == berlin(DAY, time(9, 0))


def test_a_night_across_the_autumn_change_ends_at_the_local_end_an_hour_later():
    fall_day = transition(BERLIN, "fall", "T").utc.date()
    evening = berlin(fall_day - timedelta(days=1), time(23, 30))

    end = after_quiet_hours(evening, DEFAULT_QUIET_HOURS, BERLIN)

    assert end.astimezone(BERLIN_TZ).time() == time(8, 0) and end.astimezone(BERLIN_TZ).date() == fall_day
    assert end - evening == timedelta(hours=9, minutes=30)       # 8 h 30 min of wall time plus the repeated hour


def test_scheduled_due_is_the_next_run_at_the_time_the_owner_chose():
    # §9.5: a run time inside the default quiet hours (23:00-08:00) is not moved to their end
    early = InboxSettings(schedule=InboxSchedule.DAILY, run_times=(time(7, 0),))

    assert scheduled_due(early, BERLIN, berlin(DAY, time(6, 0))) == berlin(DAY, time(7, 0))
    assert scheduled_due(DAILY, BERLIN, berlin(DAY, time(6, 0))) == berlin(DAY, MORNING)
    assert scheduled_due(InboxSettings(schedule=InboxSchedule.ON_DEMAND), BERLIN, berlin(DAY, MORNING)) is None


@pytest.mark.parametrize("settings, anchor, expected", [
    # a daily time the owner chose inside the quiet hours runs at it (owner, 2026-12-14: §9.5)
    (InboxSettings(schedule=InboxSchedule.DAILY, run_times=(time(23, 30),)), berlin(DAY, time(12, 0)),
     berlin(DAY, time(23, 30))),
    (InboxSettings(schedule=InboxSchedule.DAILY, run_times=(time(7, 0), MORNING)), berlin(DAY, time(6, 0)),
     berlin(DAY, time(7, 0))),
    # an interval run at 06:00 three days on is not moved to 08:00 either
    (InboxSettings(schedule=InboxSchedule.INTERVAL, run_times=(time(6, 0),), interval_days=3), berlin(DAY, MORNING),
     berlin(DAY + timedelta(days=3), time(6, 0))),
])
def test_the_quiet_hours_never_move_a_run_time_the_owner_chose(settings, anchor, expected):
    assert settings.quiet_hours == DEFAULT_QUIET_HOURS
    assert scheduled_due(settings, BERLIN, anchor) == expected


def test_the_quiet_hours_still_hold_an_immediate_digest_until_their_end():
    immediate = InboxSettings(schedule=InboxSchedule.IMMEDIATE, quiet_hours=QuietHours(time(22, 0), time(7, 30)))

    assert scheduled_due(immediate, BERLIN, berlin(DAY, time(23, 0))) is None          # no clock: nothing scheduled
    assert after_quiet_hours(berlin(DAY, time(23, 0)), immediate.quiet_hours, BERLIN) == \
        berlin(DAY + timedelta(days=1), time(7, 30))
    assert after_quiet_hours(berlin(DAY, time(21, 0)), immediate.quiet_hours, BERLIN) == berlin(DAY, time(21, 0))


# ------------------------------------------------------------------------------------------------ cross-field fallback

@pytest.mark.parametrize("resolved", [
    InboxSettings(schedule=InboxSchedule.INTERVAL, run_times=(EVENING,), interval_days=None),
    InboxSettings(schedule=InboxSchedule.INTERVAL, run_times=(EVENING,), interval_days=0),
    InboxSettings(schedule=InboxSchedule.DAILY, run_times=()),
])
def test_a_broken_scheduling_group_falls_back_to_the_built_in_group(resolved):
    quiet = QuietHours(time(22, 0), time(7, 0))
    resolved = InboxSettings(schedule=resolved.schedule, run_times=resolved.run_times,
                             interval_days=resolved.interval_days, expire_days=30, quiet_hours=quiet)

    effective = POLICY.effective(resolved)

    assert (effective.schedule, effective.run_times, effective.interval_days) == (InboxSchedule.DAILY, (MORNING,), None)
    assert (effective.expire_days, effective.quiet_hours) == (30, quiet)       # the fields outside the group are the user's


def test_settings_that_hold_together_are_kept_as_resolved():
    resolved = InboxSettings(schedule=InboxSchedule.INTERVAL, run_times=(EVENING,), interval_days=3,
                             expire_days=14, quiet_hours=QuietHours(time(22, 0), time(7, 0)))

    assert POLICY.effective(resolved) == resolved


# ------------------------------------------------------------------------------------------------ refusals in code

def test_a_built_in_that_breaks_its_own_group_is_refused():
    with pytest.raises(ValueError, match="built-in"):
        InboxTypePolicy(settings=InboxSettings(schedule=InboxSchedule.INTERVAL, run_times=(MORNING,)),
                        invariants=INVARIANTS)


# ------------------------------------------------------------------------------------------------ press-only (never automatic)

PRESS_ONLY = InboxTypePolicy(settings=InboxSettings(schedule=InboxSchedule.ON_DEMAND, expire_days=7),
                             invariants=InboxInvariants(provenance=Provenance.OWNER_DEVICE, wakes_bot=False,
                                                        press_only=True, pending_keep=timedelta(days=7)))


@pytest.mark.parametrize("resolved", [
    InboxSettings(schedule=InboxSchedule.DAILY, run_times=(MORNING,), expire_days=3),
    InboxSettings(schedule=InboxSchedule.IMMEDIATE, expire_days=3),
    InboxSettings(schedule=InboxSchedule.INTERVAL, run_times=(EVENING,), interval_days=2, expire_days=3),
    InboxSettings(schedule=InboxSchedule.ON_DEMAND, run_times=(MORNING,), expire_days=3),
])
def test_no_level_puts_a_press_only_type_on_a_clock(resolved):
    effective = PRESS_ONLY.effective(resolved)

    assert (effective.schedule, effective.run_times, effective.interval_days) == (InboxSchedule.ON_DEMAND, (), None)
    assert effective.expire_days == 3                                           # the fields outside the group stay


def test_a_press_only_types_on_demand_settings_are_kept_as_resolved():
    resolved = InboxSettings(schedule=InboxSchedule.ON_DEMAND, expire_days=7)

    assert PRESS_ONLY.effective(resolved) is resolved


def test_a_press_only_type_that_is_on_a_clock_wakes_the_bot_or_keeps_nothing_is_refused():
    on_demand = InboxSettings(schedule=InboxSchedule.ON_DEMAND)
    with pytest.raises(ValueError, match="on_demand"):
        InboxTypePolicy(settings=DAILY, invariants=PRESS_ONLY.invariants)
    with pytest.raises(ValueError, match="wakes"):
        InboxInvariants(provenance=Provenance.OWNER_DEVICE, wakes_bot=True, press_only=True)
    with pytest.raises(ValueError, match="pending_keep"):
        InboxInvariants(provenance=Provenance.OWNER_DEVICE, wakes_bot=False, pending_keep=timedelta(0))
    assert InboxTypePolicy(settings=on_demand, invariants=PRESS_ONLY.invariants).settings is on_demand
