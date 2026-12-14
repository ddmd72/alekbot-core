"""One owner inbox type's schedule as the owner edits it in Cabinet Settings (VOICE_NOTES_RFC §9.5, §9.10).

The page offers one choice, the schedule, and shows only the chosen schedule's own fields (owner, 2026-12-14). So that no
two stored values can disagree, an edit always states the whole of one schedule: the schedule, and any of its own fields.
Each schedule owns:

- `daily`: `run_times` (one to four times);
- `interval`: `interval_days` (required: no built-in supplies one for a type whose built-in schedule is not `interval`)
  and `run_times` (one time: an interval run takes the first time);
- `immediate`: `quiet_hours`;
- `on_demand`: nothing.

A type-family field the edit does not name is removed at USER (the key inherits again), so switching the schedule clears
the values of the schedule left behind. `quiet_hours` is the exception: one inbox-wide setting (every type's night), so an
edit sets it only when it names it and never removes it; the page shows it only with `immediate`, the one schedule it
applies to (§9.5). A field of another schedule, or a key that is no field, is refused.

Every value is checked by its registry declaration (`SettingDeclaration.validate`), the one validator of a setting;
this module adds only the shape of the choice. `schedule_view` is the other direction: the settings that apply, in the
form the page reads and sends back. Pure; no I/O. Waived on purpose (one concept): the edit, its refusals, the outcome
of a change (`ScheduleChange`, which `InboxScheduleSettingsService.change` returns) and the view.

Public interface:
    EditRefusal, ScheduleChangeRefusal
    ScheduleEdit(writes).user_paths(), ScheduleChange(view, invalid, refused)
    schedule_edit(type_id, body, members) -> ScheduleEdit | EditRefusal
    schedule_view(settings) -> dict
"""
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, FrozenSet, Iterable, Mapping, Optional, Tuple, Union

from .field_update import UNSET
from .clock_text import format_hhmm
from .owner_inbox_policy import InboxSchedule, InboxSettings
from .setting_registry import (
    INBOX_INTERVAL_DAYS, INBOX_QUIET_HOURS, INBOX_RUN_TIMES, INBOX_SCHEDULE, Level, SettingDeclaration, SettingRef,
)

SCHEDULE = "schedule"
RUN_TIMES = "run_times"
INTERVAL_DAYS = "interval_days"
QUIET_HOURS = "quiet_hours"

# The body key of each field and its declaration; the type families first, the inbox-wide scalar last.
_FIELDS: Tuple[Tuple[str, SettingDeclaration], ...] = (
    (RUN_TIMES, INBOX_RUN_TIMES), (INTERVAL_DAYS, INBOX_INTERVAL_DAYS), (QUIET_HOURS, INBOX_QUIET_HOURS))
_FAMILY_FIELDS = (RUN_TIMES, INTERVAL_DAYS)
_OWN_KEYS = tuple(key for key, _decl in _FIELDS)
_DECLARATIONS = {decl.key: decl for decl in (INBOX_SCHEDULE, *(decl for _key, decl in _FIELDS))}

# The fields each schedule owns.
_OWN: Mapping[InboxSchedule, FrozenSet[str]] = {
    InboxSchedule.DAILY: frozenset({RUN_TIMES}),
    InboxSchedule.INTERVAL: frozenset({RUN_TIMES, INTERVAL_DAYS}),
    InboxSchedule.IMMEDIATE: frozenset({QUIET_HOURS}),
    InboxSchedule.ON_DEMAND: frozenset(),
}


class EditRefusal(str, Enum):
    """Why an edit is not one schedule's whole state (the route answers 400 with the value)."""
    BODY = "body"                       # not an object, or a key that is no field
    SCHEDULE = "schedule"               # missing, or not one of the type's schedules
    FIELD = "field"                     # a field of another schedule
    RUN_TIMES = "run_times"
    INTERVAL_DAYS = "interval_days"
    QUIET_HOURS = "quiet_hours"


@dataclass(frozen=True)
class ScheduleEdit:
    """The USER-level writes of one edit: per setting address, the new value or `UNSET` (removed, inherits)."""
    writes: Mapping[SettingRef, Any]

    def user_paths(self) -> Dict[str, Any]:
        """The same writes by their dotted path in the user's profile document."""
        return {_DECLARATIONS[ref.key].stored_path(Level.USER, ref.member): value for ref, value in self.writes.items()}


class ScheduleChangeRefusal(str, Enum):
    NOT_FOUND = "not_found"         # no such user
    STALE = "stale"                 # the stored values moved between the read and the write


@dataclass(frozen=True)
class ScheduleChange:
    """The outcome of `change`: the new view, or why nothing was written (`invalid`: the edit's refusal; `refused`:
    the user's)."""
    view: Optional[Dict[str, Any]] = None
    invalid: Optional[EditRefusal] = None
    refused: Optional[ScheduleChangeRefusal] = None


def schedule_edit(type_id: str, body: Any, members: Iterable[str]) -> Union[ScheduleEdit, EditRefusal]:
    """The writes that make `body` the type's whole schedule at USER, or why `body` is refused. `members` are the
    registered type ids (the families' members)."""
    if not isinstance(body, Mapping) or any(key not in (SCHEDULE, *_OWN_KEYS) for key in body):
        return EditRefusal.BODY
    members = tuple(members)
    schedule_value = body.get(SCHEDULE)
    if schedule_value is None or INBOX_SCHEDULE.validate(Level.USER, type_id, schedule_value, members) is not None:
        return EditRefusal.SCHEDULE
    schedule = InboxSchedule(schedule_value)
    own = _OWN[schedule]
    if any(key in body and key not in own for key in _OWN_KEYS):
        return EditRefusal.FIELD
    writes: Dict[SettingRef, Any] = {SettingRef(INBOX_SCHEDULE.key, type_id): schedule.value}
    for key, decl in _FIELDS:
        member = type_id if key in _FAMILY_FIELDS else None
        ref = SettingRef(decl.key, member)
        if key in body:
            value = body[key]
            if value is None or decl.validate(Level.USER, member, value, members) is not None:
                return EditRefusal(key)
            writes[ref] = value
        elif key in _FAMILY_FIELDS:
            writes[ref] = UNSET
    if schedule is InboxSchedule.INTERVAL:
        if INTERVAL_DAYS not in body:
            return EditRefusal.INTERVAL_DAYS
        if RUN_TIMES in body and len(body[RUN_TIMES]) != 1:
            return EditRefusal.RUN_TIMES
    return ScheduleEdit(writes)



def schedule_view(settings: InboxSettings) -> Dict[str, Any]:
    """The settings that apply (resolved, a broken group already replaced by the built-in), in the edit's own form: the
    schedule, its run times as `HH:MM` in their stored order, the interval and the inbox-wide quiet hours as
    `HH:MM-HH:MM`."""
    quiet = settings.quiet_hours
    return {SCHEDULE: settings.schedule.value, RUN_TIMES: [format_hhmm(at) for at in settings.run_times],
            INTERVAL_DAYS: settings.interval_days,
            QUIET_HOURS: f"{format_hhmm(quiet.start)}-{format_hhmm(quiet.end)}"}
