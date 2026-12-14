"""An owner inbox item type's policy (docs/10_rfcs/VOICE_NOTES_RFC.md §9.2, §9.5, §9.10) and its schedule arithmetic.

Waived on purpose (one concept, several small types): `InboxTypePolicy` is the pair of its two halves, the resolved
**settings** (`InboxSettings`, with `QuietHours`) and the code **invariants** (`InboxInvariants`, with `InboxExecution` and
`InboxOption`), plus their enums.

Why two halves. Settings are taste: when a type is processed, how long an undecided item waits before it moves to the
Cabinet, when a deferred one expires, the night the owner is never disturbed in. They are data, resolved per user and per
field by the configuration hierarchy (§9.10) and handed here already resolved. Invariants are safety and semantics: whether
an item's text may reach chat, which gate the Cabinet puts in front of it, whether an acceptance executes at once or in a
debounced batch, which decisions it offers and what each does, how long a final item is kept. No settings level can
change them: they are declared by the type's code.

Settings are checked field by field before they arrive (the registry's ranges); what only the combination can break is
checked here, after resolution, and a broken group falls back to the type's built-in values for that group (§9.10): the
scheduling group (`schedule`, `run_times`, `interval_days`) and the deadline pair (`to_cabinet_days`, `expire_days`). A
built-in that breaks its own group is a code defect and is refused when the policy is built.

Schedule arithmetic (§9.5): `next_run` is the next processing time of a `daily` or `interval` type in the owner's zone
from an anchor (the last run, or the schedule's creation); `after_quiet_hours` moves an instant inside the quiet hours to
their end; `scheduled_due` is the stored `due_at`, the next run as it is. The quiet hours hold only what runs on no
clock the owner chose: an `immediate` item that becomes pending at night. A `daily` or `interval` run is at a time the
owner chose (or kept) in Settings, so the quiet hours never move it (owner, 2026-12-14). Local wall times go through `zoneinfo` with fold 0: a time in the spring-forward gap
lands that many minutes later, a time in the repeated autumn hour on its first pass. Deadlines (`to_cabinet_at`,
`expires_at`) are whole days of elapsed time counted from the item's current proposal.

Public interface:
    InboxSchedule, ChatDetail, CabinetGate, ExecutionMode, OptionEffect
    QuietHours, InboxSettings, InboxExecution, InboxOption, InboxInvariants, InboxTypePolicy
    DEFAULT_QUIET_HOURS, PURGE_AFTER_FINAL, RETRY_OPTION
    next_run(settings, zone, anchor) -> Optional[datetime]
    after_quiet_hours(at, quiet, zone) -> datetime
    scheduled_due(settings, zone, anchor) -> Optional[datetime]
    to_cabinet_at(proposed_at, settings) -> datetime;  expires_at(proposed_at, settings) -> datetime
"""
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta, timezone
from enum import Enum
from typing import Optional, Tuple
from zoneinfo import ZoneInfo

UTC = timezone.utc
PURGE_AFTER_FINAL = timedelta(days=30)      # a final item is kept this long, then purged (§9.8, §15)


class InboxSchedule(str, Enum):
    IMMEDIATE = "immediate"     # a pending item is processed at once (outside the quiet hours)
    DAILY = "daily"             # at each of `run_times`, owner-local
    INTERVAL = "interval"       # at the first of `run_times`, `interval_days` owner-local days after the last run
    ON_DEMAND = "on_demand"     # only when the owner forces a run (`$inbox`)


class ChatDetail(str, Enum):
    FULL = "full"                   # the item's text appears in the digest
    SUMMARY_ONLY = "summary_only"   # a count and a Cabinet link; the text never reaches chat


class CabinetGate(str, Enum):
    FACTS_PIN = "facts_pin"         # every type, owner 2026-12-14


class ExecutionMode(str, Enum):
    IMMEDIATE = "immediate"         # an accepted item is executed at the decision
    BATCHED = "batched"             # accepted items wait until `debounce` has passed since the last acceptance


class OptionEffect(str, Enum):
    """What a decision option does to the item: the type names its options, the inbox owns their effects."""
    ACCEPT = "accept"               # -> accepted, then executed
    DEFER = "defer"                 # -> deferred (the Cabinet; still decidable)
    DISCARD = "discard"             # -> discarded (final, nothing executed)


@dataclass(frozen=True)
class QuietHours:
    """An owner-local time range an `immediate` item is not processed in (it waits for the end); a run time the owner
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
    to_cabinet_days: int = 7
    expire_days: int = 90
    quiet_hours: QuietHours = DEFAULT_QUIET_HOURS
    digest_max_items: int = 10

    def scheduling_problem(self) -> Optional[str]:
        """Why the group (`schedule`, `run_times`, `interval_days`) does not hold together, or None."""
        if self.schedule in (InboxSchedule.DAILY, InboxSchedule.INTERVAL) and not self.run_times:
            return f"{self.schedule.value} needs run_times"
        if self.schedule is InboxSchedule.INTERVAL and (self.interval_days is None or self.interval_days < 1):
            return "interval needs interval_days of at least 1"
        return None

    def deadline_problem(self) -> Optional[str]:
        """Why the pair (`to_cabinet_days`, `expire_days`) does not hold together, or None."""
        if self.to_cabinet_days < 1:
            return "to_cabinet_days must be at least 1"
        if self.expire_days <= self.to_cabinet_days:
            return "expire_days must be above to_cabinet_days"
        return None


@dataclass(frozen=True)
class InboxExecution:
    """`immediate`, or `batched` with the debounce after the last acceptance (the memory final pass, §11)."""
    mode: ExecutionMode
    debounce: Optional[timedelta] = None

    def __post_init__(self) -> None:
        if (self.mode is ExecutionMode.BATCHED) != (self.debounce is not None and self.debounce > timedelta(0)):
            raise ValueError("a batched execution has a positive debounce, an immediate one none")

    @classmethod
    def immediate(cls) -> "InboxExecution":
        return cls(ExecutionMode.IMMEDIATE)

    @classmethod
    def batched(cls, debounce: timedelta) -> "InboxExecution":
        return cls(ExecutionMode.BATCHED, debounce)


@dataclass(frozen=True)
class InboxOption:
    """A decision the type offers (`accept`, `defer`; `true`, `not_true` for an attestation type) and its effect."""
    name: str
    effect: OptionEffect


RETRY_OPTION = "retry"      # the inbox's own decision on a failed item (re-run the failed step); no type may declare it


@dataclass(frozen=True)
class InboxInvariants:
    """The type's code half: never a setting (§9.2)."""
    chat_detail: ChatDetail
    execution: InboxExecution
    options: Tuple[InboxOption, ...]
    cabinet_gate: CabinetGate = CabinetGate.FACTS_PIN
    purge_after_final: timedelta = PURGE_AFTER_FINAL

    def __post_init__(self) -> None:
        names = [o.name for o in self.options]
        if not names or len(set(names)) != len(names) or any(not n for n in names):
            raise ValueError("a type offers one or more options with distinct, non-empty names")
        if RETRY_OPTION in names:
            raise ValueError(f"`{RETRY_OPTION}` is the inbox's own decision, not a type's option")
        if not any(o.effect is OptionEffect.ACCEPT for o in self.options):
            raise ValueError("a type offers at least one option that accepts")
        if self.purge_after_final <= timedelta(0):
            raise ValueError("purge_after_final must be positive")

    def option(self, name: str) -> Optional[InboxOption]:
        return next((o for o in self.options if o.name == name), None)


@dataclass(frozen=True)
class InboxTypePolicy:
    """A type's built-in settings (the bottom of the hierarchy, fed to the registry by composition) and its invariants."""
    settings: InboxSettings
    invariants: InboxInvariants

    def __post_init__(self) -> None:
        problem = self.settings.scheduling_problem() or self.settings.deadline_problem()
        if problem is not None:
            raise ValueError(f"a type's built-in settings must hold together: {problem}")

    def effective(self, resolved: InboxSettings) -> InboxSettings:
        """`resolved` with each broken group replaced by the built-in values of that group (§9.10)."""
        effective = resolved
        if resolved.scheduling_problem() is not None:
            effective = replace(effective, schedule=self.settings.schedule, run_times=self.settings.run_times,
                                interval_days=self.settings.interval_days)
        if resolved.deadline_problem() is not None:
            effective = replace(effective, to_cabinet_days=self.settings.to_cabinet_days,
                                expire_days=self.settings.expire_days)
        return effective


def _instant(day: date, at: time, zone: ZoneInfo) -> datetime:
    """The UTC instant of an owner-local wall time (fold 0: a gap time lands after the gap, a repeated one on its first
    pass)."""
    return datetime.combine(day, at, tzinfo=zone).astimezone(UTC)


def next_run(settings: InboxSettings, zone: str, anchor: datetime) -> Optional[datetime]:
    """The next processing time after `anchor` (the last run, or when the schedule began), in UTC.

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


def to_cabinet_at(proposed_at: datetime, settings: InboxSettings) -> datetime:
    """When an undecided proposal moves to the Cabinet by itself."""
    return proposed_at + timedelta(days=settings.to_cabinet_days)


def expires_at(proposed_at: datetime, settings: InboxSettings) -> datetime:
    """When a deferred item expires (counted from the same proposal, so it is always after the move to the Cabinet)."""
    return proposed_at + timedelta(days=settings.expire_days)
