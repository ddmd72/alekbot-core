"""An owner inbox item type's policy (docs/10_rfcs/VOICE_NOTES_RFC.md §9.2, §9.5, §9.10) and its schedule arithmetic.

Waived on purpose (one concept, several small types): `InboxTypePolicy` is the pair of its two halves, the resolved
**settings** (`InboxSettings`, with `QuietHours`) and the code **invariants** (`InboxInvariants`), plus their enums.

Why two halves. Settings are taste: when a type's pending items are handed on, when a failed item expires, the night the
owner is never disturbed in. They are data, resolved per user and per field by the configuration hierarchy (§9.10) and
handed here already resolved. Invariants are safety and semantics: whose words the items hold (`provenance`, §17 F6),
which gate the Cabinet puts in front of them, how long a final item is kept, how long an open item is kept at most
(`pending_keep`), and whether its items are handed on only by the owner's press on one item (`press_only`). No settings
level can change them: they are declared by the type's code.

`press_only` is "never automatic" made an invariant, not a setting (a lesson call: an off-topic call must never reach its
project unasked): the type's built-in schedule must be `on_demand`, `effective` keeps it `on_demand` whatever a level
says, and the service never runs such a type on a clock, a retry, `$inbox` or Process now; only `send_one` hands its
items on, one per press. `pending_keep` drops an item that is still open (received, pending or failed) that long after
the thing happened (`occurred_at`): the type's items are kept for a set time, sent or not.

`provenance` is what lets a type's items reach the bot at all: only an `owner_device` type (the owner's own voice
notes) is handed to the bot as the owner's words; an `outside` type's text is outside content and is never handed as
his words (what is kept of it lies in the workspace under an outside path, read wrapped, §9.9). It has no default: every
type declares it. `wakes_bot` says whether the type's hand-over starts a turn of the bot (the voice notes' wake-up): only
such a type is offered in `$inbox`; a type that does not wake the bot (an envelope box, whose inbox secretary writes
records the bot reads on its own reminder) is still handed on by every run. It has no default either.

Settings are checked field by field before they arrive (the registry's ranges); what only the combination can break is
checked here, after resolution, and a broken scheduling group (`schedule`, `run_times`, `interval_days`) falls back to
the type's built-in values for that group (§9.10). A built-in that breaks its own group is a code defect and is refused
when the policy is built.

Schedule arithmetic (§9.5): `next_run` is the next run of a `daily` or `interval` type in the owner's zone from an anchor
(the last run, or the schedule's creation); `after_quiet_hours` moves an instant inside the quiet hours to their end;
`scheduled_due` is the stored `due_at`, the next run as it is. The quiet hours hold only what runs on no clock the owner
chose: an `immediate` item that becomes pending at night. A `daily` or `interval` run is at a time the owner chose (or
kept) in Settings, so the quiet hours never move it (owner, 2026-12-14). Local wall times go through `zoneinfo` with
fold 0: a time in the spring-forward gap lands that many minutes later, a time in the repeated autumn hour on its first
pass.

Public interface:
    InboxSchedule, CabinetGate, Provenance
    QuietHours, InboxSettings, InboxInvariants, InboxTypePolicy
    DEFAULT_QUIET_HOURS, PURGE_AFTER_FINAL
    next_run(settings, zone, anchor) -> Optional[datetime]
    after_quiet_hours(at, quiet, zone) -> datetime
    scheduled_due(settings, zone, anchor) -> Optional[datetime]
"""
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta, timezone
from enum import Enum
from typing import Optional, Tuple
from zoneinfo import ZoneInfo

from .owner_inbox import RUN_MAX_ITEMS

UTC = timezone.utc
PURGE_AFTER_FINAL = timedelta(days=30)      # a final item is kept this long, then purged (§9.8, §15)


class InboxSchedule(str, Enum):
    IMMEDIATE = "immediate"     # a pending item is handed on at once (outside the quiet hours)
    DAILY = "daily"             # at each of `run_times`, owner-local
    INTERVAL = "interval"       # at the first of `run_times`, `interval_days` owner-local days after the last run
    ON_DEMAND = "on_demand"     # only when the owner forces a run (`$inbox`, the Cabinet's Process now)


class CabinetGate(str, Enum):
    FACTS_PIN = "facts_pin"         # every type, owner 2026-12-14


class Provenance(str, Enum):
    """Whose words a type's items hold (§9.2, §17 F6)."""
    OWNER_DEVICE = "owner_device"   # the owner's own words from his own device (voice notes): handed to the bot as his
    OUTSIDE = "outside"             # anyone else's (a bank webhook, an outside assistant): never handed as his words


@dataclass(frozen=True)
class QuietHours:
    """An owner-local time range an `immediate` item is not handed on in (it waits for the end); a run time the owner
    chose is never moved by it. `start` > `end` crosses midnight; `start` == `end` is no quiet hours at all."""
    start: time
    end: time

    def covers(self, local: time) -> bool:
        if self.start == self.end:
            return False
        if self.start < self.end:
            return self.start <= local < self.end
        return local >= self.start or local < self.end


DEFAULT_QUIET_HOURS = QuietHours(time(23, 0), time(8, 0))


@dataclass(frozen=True)
class InboxSettings:
    """One type's settings for one user, already resolved field by field (§9.10), plus the two inbox-wide ones."""
    schedule: InboxSchedule
    run_times: Tuple[time, ...] = ()
    interval_days: Optional[int] = None
    expire_days: int = 90                   # a failed item expires this many days after it failed
    quiet_hours: QuietHours = DEFAULT_QUIET_HOURS

    def scheduling_problem(self) -> Optional[str]:
        """Why the group (`schedule`, `run_times`, `interval_days`) does not hold together, or None."""
        if self.schedule in (InboxSchedule.DAILY, InboxSchedule.INTERVAL) and not self.run_times:
            return f"{self.schedule.value} needs run_times"
        if self.schedule is InboxSchedule.INTERVAL and (self.interval_days is None or self.interval_days < 1):
            return "interval needs interval_days of at least 1"
        return None


@dataclass(frozen=True)
class InboxInvariants:
    """The type's code half: never a setting (§9.2). `provenance` and `wakes_bot` have no default: every type declares
    both. `wakes_bot`: the type's hand-over starts a turn of the bot, so `$inbox` offers it; a type that does not wake
    the bot is never offered there, and its runs (scheduled, or the Cabinet's Process now) hand its items on all the
    same. `run_max_items`: the most pending items one run hands on (the rest wait for the next run). `pending_keep`:
    an open item expires this long after its `occurred_at` (None: never by age; a failed one still by `expire_days`).
    `press_only`: the items are handed on only by the owner's press on one of them (module docstring)."""
    provenance: Provenance
    wakes_bot: bool
    cabinet_gate: CabinetGate = CabinetGate.FACTS_PIN
    purge_after_final: timedelta = PURGE_AFTER_FINAL
    run_max_items: int = RUN_MAX_ITEMS
    pending_keep: Optional[timedelta] = None
    press_only: bool = False

    def __post_init__(self) -> None:
        if self.purge_after_final <= timedelta(0):
            raise ValueError("purge_after_final must be positive")
        if self.run_max_items < 1:
            raise ValueError("run_max_items must be at least 1")
        if self.pending_keep is not None and self.pending_keep <= timedelta(0):
            raise ValueError("pending_keep must be positive")
        if self.press_only and self.wakes_bot:
            raise ValueError("a press-only type never wakes the bot: `$inbox` would offer it")


@dataclass(frozen=True)
class InboxTypePolicy:
    """A type's built-in settings (the bottom of the hierarchy, fed to the registry by composition) and its invariants."""
    settings: InboxSettings
    invariants: InboxInvariants

    def __post_init__(self) -> None:
        problem = self.settings.scheduling_problem()
        if problem is not None:
            raise ValueError(f"a type's built-in settings must hold together: {problem}")
        if self.invariants.press_only and self.settings.schedule is not InboxSchedule.ON_DEMAND:
            raise ValueError("a press-only type's built-in schedule must be on_demand")

    def effective(self, resolved: InboxSettings) -> InboxSettings:
        """`resolved` with a broken scheduling group replaced by the built-in values of that group (§9.10). A press-only
        type's scheduling group is always its built-in `on_demand` one: no level can put it on a clock."""
        if self.invariants.press_only:
            if (resolved.schedule, resolved.run_times, resolved.interval_days) == (
                    InboxSchedule.ON_DEMAND, (), None):
                return resolved
            return replace(resolved, schedule=InboxSchedule.ON_DEMAND, run_times=(), interval_days=None)
        if resolved.scheduling_problem() is None:
            return resolved
        return replace(resolved, schedule=self.settings.schedule, run_times=self.settings.run_times,
                       interval_days=self.settings.interval_days)


def _instant(day: date, at: time, zone: ZoneInfo) -> datetime:
    """The UTC instant of an owner-local wall time (fold 0: a gap time lands after the gap, a repeated one on its first
    pass)."""
    return datetime.combine(day, at, tzinfo=zone).astimezone(UTC)


def next_run(settings: InboxSettings, zone: str, anchor: datetime) -> Optional[datetime]:
    """The next run after `anchor` (the last run, or when the schedule began), in UTC.

    `daily`: the first of `run_times` strictly after `anchor`. `interval`: the first of `run_times` on the owner-local
    day `interval_days` after `anchor`'s. `immediate` and `on_demand` have none.
    """
    tz = ZoneInfo(zone)
    local_day = anchor.astimezone(tz).date()
    times = sorted(set(settings.run_times))
    if settings.schedule is InboxSchedule.DAILY and times:
        for offset in range(3):         # a day of run times, then the next: two are enough across a DST change
            for at in times:
                candidate = _instant(local_day + timedelta(days=offset), at, tz)
                if candidate > anchor:
                    return candidate
    if settings.schedule is InboxSchedule.INTERVAL and times and settings.interval_days:
        return _instant(local_day + timedelta(days=settings.interval_days), times[0], tz)
    return None


def after_quiet_hours(at: datetime, quiet: QuietHours, zone: str) -> datetime:
    """`at`, or the end of the quiet hours when `at` falls inside them (owner-local; the range may cross midnight)."""
    tz = ZoneInfo(zone)
    local = at.astimezone(tz)
    if not quiet.covers(local.time()):
        return at.astimezone(UTC)
    ends_tomorrow = quiet.start > quiet.end and local.time() >= quiet.start
    return _instant(local.date() + timedelta(days=1 if ends_tomorrow else 0), quiet.end, tz)


def scheduled_due(settings: InboxSettings, zone: str, anchor: datetime) -> Optional[datetime]:
    """The schedule state's `due_at`: the next run after `anchor`, at the time the owner chose. The quiet hours do not
    move it (§9.5): they hold only an `immediate` item, which has no clock (`after_quiet_hours`)."""
    return next_run(settings, zone, anchor)
