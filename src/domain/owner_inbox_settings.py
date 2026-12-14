"""The owner inbox's settings as the registry stores them and as the core reads them (VOICE_NOTES_RFC §9.10).

The registry stores plain values (strings, lists of `HH:MM`, integers); the core reads `InboxSettings`. Two conversions
live here, together with the inbox vocabulary they need: the registered types' built-in policies into the stored form
that fills the settings floor (`inbox_built_ins`), and a resolved `EffectiveConfig` into one type's `InboxSettings`
(`inbox_settings_of`). Pure; no I/O.
"""
from typing import Any, Dict, Mapping

from .clock_text import format_hhmm, parse_hhmm, parse_time_range
from .config_resolution import EffectiveConfig
from .owner_inbox_policy import DEFAULT_QUIET_HOURS, InboxSchedule, InboxSettings, InboxTypePolicy, QuietHours
from .setting_registry import (
    INBOX_DIGEST_MAX_ITEMS, INBOX_EXPIRE_DAYS, INBOX_INTERVAL_DAYS, INBOX_QUIET_HOURS, INBOX_RUN_TIMES,
    INBOX_SCHEDULE, INBOX_TO_CABINET_DAYS, SettingRef,
)


def inbox_built_ins(policies: Mapping[str, InboxTypePolicy]) -> Dict[str, Dict[str, Any]]:
    """Per family key, per type id, the policy's built-in in its stored form (a schedule's value, a list of `HH:MM`)."""
    return {
        INBOX_SCHEDULE.key: {t: p.settings.schedule.value for t, p in policies.items()},
        INBOX_RUN_TIMES.key: {t: [format_hhmm(at) for at in p.settings.run_times] for t, p in policies.items()},
        INBOX_INTERVAL_DAYS.key: {t: p.settings.interval_days for t, p in policies.items()},
        INBOX_TO_CABINET_DAYS.key: {t: p.settings.to_cabinet_days for t, p in policies.items()},
        INBOX_EXPIRE_DAYS.key: {t: p.settings.expire_days for t, p in policies.items()},
    }


def inbox_settings_of(effective: EffectiveConfig, type_id: str) -> InboxSettings:
    """One type's settings from a resolved configuration. A type with no resolved schedule was never registered with
    the settings floor: a composition defect, not a user's data, so it raises."""
    schedule = effective.get(SettingRef(INBOX_SCHEDULE.key, type_id))
    if schedule is None:
        raise LookupError(f"owner inbox type {type_id!r} is not registered with the settings floor")

    def member(decl: Any) -> Any:
        resolved = effective.get(SettingRef(decl.key, type_id))
        return None if resolved is None else resolved.value

    def scalar(decl: Any) -> Any:
        resolved = effective.get(SettingRef(decl.key))
        return decl.built_in if resolved is None else resolved.value

    times = tuple(at for at in (parse_hhmm(text) for text in member(INBOX_RUN_TIMES) or []) if at is not None)
    quiet = parse_time_range(scalar(INBOX_QUIET_HOURS))
    return InboxSettings(
        schedule=InboxSchedule(schedule.value), run_times=times, interval_days=member(INBOX_INTERVAL_DAYS),
        to_cabinet_days=member(INBOX_TO_CABINET_DAYS), expire_days=member(INBOX_EXPIRE_DAYS),
        quiet_hours=DEFAULT_QUIET_HOURS if quiet is None else QuietHours(*quiet),
        digest_max_items=int(scalar(INBOX_DIGEST_MAX_ITEMS)))
