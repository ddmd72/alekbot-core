"""What a project cost (PROJECT_CHANNELS_RFC, "Delta as built: S6"): the tag an execution's spend is recorded under, and
the summary the project's status and the projects specialist show.

Waived on purpose (one concept, several small types): `ProjectSpendKind` is the kind of work a cost belongs to,
`ProjectBillingTag` the project and kind an execution bills, `DaySpend` one stored day's bucket, `SpendAmounts` a total
with its breakdown by kind, and `ProjectSpend` the summary of every day stored.

Why a ContextVar. An execution's cost is known only at its flush (`BaseAgent._flush_billing`), and a project turn's
work runs in several executions: Smart's own, then every specialist it delegates to, awaited inline or gathered as
Tasks. A gathered Task copies the context, and an inline await shares it, so a tag set by the outermost execution is
seen by every execution under it, and each one records its own cost (its own ledger) under that tag: nothing is counted
twice. An inner execution never replaces a tag already current (`project_billing_scope`): a specialist delegated from a
project turn is that turn's work, whatever its own context says.

"Since" is the first day a cost was recorded: counting began when this code was deployed, with no backfill. "The last
7 days" is today and the 6 days before it, in UTC (the days the store keys by).
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import Enum
from typing import Dict, Iterator, Mapping, Optional

WEEK_DAYS = 7          # the rolling window: today and the 6 days before it
_TINY_USD = 0.005      # an amount under this rounds to $0.00 and is shown as "<$0.01" when it is not zero


class ProjectSpendKind(str, Enum):
    """The kind of work a project's cost belongs to."""
    TURN = "turn"            # a turn in the project's history: owner, member and background (reminder, draft event)
    FOLD = "fold"            # the fold of the project session
    KEEPALIVE = "keepalive"  # a prompt-cache keep-alive ping
    PLAN_CHECK = "plan_check"    # a coaching programme's plan check (COACHING_PLATFORM_RFC §5.3.6)
    TALK_READ = "talk_read"      # a coaching sitting's talk, or a call, gone over once more


@dataclass(frozen=True)
class ProjectBillingTag:
    """The project and the kind of work an execution's cost is recorded under."""
    user_id: str
    slug: str
    kind: ProjectSpendKind


_PROJECT_BILLING_TAG: ContextVar[Optional[ProjectBillingTag]] = ContextVar("project_billing_tag", default=None)


def current_project_tag() -> Optional[ProjectBillingTag]:
    """The tag of the project work in scope, or None (no project's work: nothing is recorded per project)."""
    return _PROJECT_BILLING_TAG.get()


@contextmanager
def project_billing_scope(tag: Optional[ProjectBillingTag]) -> Iterator[Optional[ProjectBillingTag]]:
    """Make `tag` current for the block, unless a tag is current already: the outer one is kept (a specialist inside a
    project turn bills that turn). Yields the tag in force. `reset` on exit, so an execution awaited inline never
    leaves its tag on the caller."""
    current = _PROJECT_BILLING_TAG.get()
    if current is not None or tag is None:
        yield current
        return
    token = _PROJECT_BILLING_TAG.set(tag)
    try:
        yield tag
    finally:
        _PROJECT_BILLING_TAG.reset(token)


@dataclass(frozen=True)
class DaySpend:
    """One stored day: its total and the part of it each kind recorded."""
    total: float
    by_kind: Mapping[ProjectSpendKind, float] = field(default_factory=dict)


@dataclass(frozen=True)
class SpendAmounts:
    """A total and its breakdown by kind (every kind present, zero where nothing was recorded)."""
    total: float
    by_kind: Mapping[ProjectSpendKind, float]


@dataclass(frozen=True)
class ProjectSpend:
    """What a project cost: since the first recorded day (`since`, None when nothing was recorded yet) and in the last
    7 days (today and the 6 days before it, UTC)."""
    since: Optional[date]
    all_time: SpendAmounts
    last_week: SpendAmounts

    @property
    def empty(self) -> bool:
        return self.since is None


def _amounts(days: Mapping[date, DaySpend]) -> SpendAmounts:
    by_kind: Dict[ProjectSpendKind, float] = {kind: 0.0 for kind in ProjectSpendKind}
    for day in days.values():
        for kind, value in day.by_kind.items():
            by_kind[kind] += value
    return SpendAmounts(total=sum(day.total for day in days.values()), by_kind=by_kind)


def summarize_project_spend(days: Mapping[date, DaySpend], today: date) -> ProjectSpend:
    """The summary of the stored days as of `today` (UTC). A day after `today` (a clock ahead of this one) counts in the
    total and not in the week."""
    first_of_week = today - timedelta(days=WEEK_DAYS - 1)
    week = {day: spend for day, spend in days.items() if first_of_week <= day <= today}
    return ProjectSpend(since=min(days) if days else None, all_time=_amounts(days), last_week=_amounts(week))


def format_usd(amount: float) -> str:
    """Dollars with 2 decimals; "<$0.01" for a nonzero amount that would show as $0.00."""
    if 0 < amount < _TINY_USD:
        return "<$0.01"
    return f"${amount:.2f}"
