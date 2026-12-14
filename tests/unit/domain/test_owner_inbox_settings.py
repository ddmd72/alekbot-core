"""The owner inbox settings in their stored form and as the core reads them (src/domain/owner_inbox_settings.py): the
types' built-ins fill the floor, and a resolved configuration converts into one type's `InboxSettings`, field by field
over USER, SYSTEM and the built-in (VOICE_NOTES_RFC §9.10)."""
from datetime import time

import pytest

from src.domain.config_resolution import BuiltInConfig, SystemEntry, SystemLevel, resolve
from src.domain.owner_inbox_policy import (
    ChatDetail, InboxExecution, InboxInvariants, InboxOption, InboxSchedule, InboxSettings, InboxTypePolicy, OptionEffect,
    QuietHours,
)
from src.domain.owner_inbox_settings import inbox_built_ins, inbox_settings_of
from src.domain.user import UserBotConfig

_INVARIANTS = InboxInvariants(chat_detail=ChatDetail.FULL, execution=InboxExecution.immediate(),
                              options=(InboxOption("accept", OptionEffect.ACCEPT),))
VOICE = InboxTypePolicy(
    settings=InboxSettings(schedule=InboxSchedule.DAILY, run_times=(time(8, 30), time(20, 0)), to_cabinet_days=7,
                           expire_days=90),
    invariants=_INVARIANTS)
BANK = InboxTypePolicy(
    settings=InboxSettings(schedule=InboxSchedule.INTERVAL, run_times=(time(9, 0),), interval_days=3,
                           to_cabinet_days=5, expire_days=60),
    invariants=_INVARIANTS)
POLICIES = {"voice_note": VOICE, "bank_transaction": BANK}
FLOOR = BuiltInConfig(intent_access={}, **inbox_built_ins(POLICIES))


def _system(**entries):
    return SystemLevel({path: SystemEntry(value, None) for path, value in entries.items()})


def test_the_built_ins_are_the_policies_values_in_their_stored_form():
    assert inbox_built_ins(POLICIES) == {
        "inbox_schedule": {"voice_note": "daily", "bank_transaction": "interval"},
        "inbox_run_times": {"voice_note": ["08:30", "20:00"], "bank_transaction": ["09:00"]},
        "inbox_interval_days": {"voice_note": None, "bank_transaction": 3},
        "inbox_to_cabinet_days": {"voice_note": 7, "bank_transaction": 5},
        "inbox_expire_days": {"voice_note": 90, "bank_transaction": 60},
    }


def test_no_registered_type_means_no_members():
    assert all(not members for members in inbox_built_ins({}).values())


def test_with_nothing_stored_a_type_resolves_to_its_own_built_ins_and_the_inbox_wide_defaults():
    got = inbox_settings_of(resolve(FLOOR, None, None), "bank_transaction")

    assert got == InboxSettings(
        schedule=InboxSchedule.INTERVAL, run_times=(time(9, 0),), interval_days=3, to_cabinet_days=5, expire_days=60,
        quiet_hours=QuietHours(time(23, 0), time(8, 0)), digest_max_items=10)


def test_a_user_override_of_one_field_of_one_type_changes_only_that_field_of_that_type():
    user = UserBotConfig(inbox_run_times={"voice_note": ["07:15"]})

    effective = resolve(FLOOR, None, user)

    assert inbox_settings_of(effective, "voice_note").run_times == (time(7, 15),)
    assert inbox_settings_of(effective, "voice_note").schedule is InboxSchedule.DAILY      # every other field inherits
    assert inbox_settings_of(effective, "voice_note").expire_days == 90
    assert inbox_settings_of(effective, "bank_transaction") == inbox_settings_of(resolve(FLOOR, None, None),
                                                                                "bank_transaction")


def test_the_user_level_beats_the_system_level_which_beats_the_built_in_per_field():
    system = _system(**{"inbox_to_cabinet_days.voice_note": 10, "inbox_expire_days.voice_note": 120})
    user = UserBotConfig(inbox_to_cabinet_days={"voice_note": 4})

    got = inbox_settings_of(resolve(FLOOR, None, user, system), "voice_note")

    assert (got.to_cabinet_days, got.expire_days) == (4, 120)


def test_the_inbox_wide_scalars_resolve_over_the_levels():
    user = UserBotConfig(inbox_quiet_hours="22:30-07:00", inbox_digest_max_items=4)

    got = inbox_settings_of(resolve(FLOOR, None, user), "voice_note")

    assert got.quiet_hours == QuietHours(time(22, 30), time(7, 0)) and got.digest_max_items == 4


def test_a_quiet_range_with_equal_ends_means_no_quiet_hours():
    got = inbox_settings_of(resolve(FLOOR, None, UserBotConfig(inbox_quiet_hours="08:00-08:00")), "voice_note")

    assert got.quiet_hours == QuietHours(time(8, 0), time(8, 0)) and not got.quiet_hours.covers(time(3, 0))


@pytest.mark.parametrize("path, bad", [
    ("inbox_schedule.voice_note", "weekly"), ("inbox_run_times.voice_note", ["8:30"]),
    ("inbox_expire_days.voice_note", 3), ("inbox_quiet_hours", "late"), ("inbox_digest_max_items", 99),
])
def test_an_invalid_stored_system_value_is_skipped_and_the_built_in_applies(path, bad):
    broken = inbox_settings_of(resolve(FLOOR, None, None, _system(**{path: bad})), "voice_note")

    assert broken == inbox_settings_of(resolve(FLOOR, None, None), "voice_note")


def test_an_invalid_hand_typed_user_value_does_not_break_the_profile_and_is_skipped():
    user = UserBotConfig(inbox_schedule={"voice_note": "weekly"}, inbox_expire_days={"voice_note": "soon"},
                         inbox_quiet_hours=12)

    got = inbox_settings_of(resolve(FLOOR, None, user), "voice_note")

    assert got == inbox_settings_of(resolve(FLOOR, None, None), "voice_note")


def test_a_type_the_floor_does_not_know_is_a_composition_defect():
    with pytest.raises(LookupError, match="not registered with the settings floor"):
        inbox_settings_of(resolve(FLOOR, None, None), "no_such_type")
