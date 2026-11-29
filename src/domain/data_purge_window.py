"""The 24-hour deletion window of a disconnected or lost mailbox or drive (`decisions/disconnect_purge_24h.md`). Pure.

A Cabinet disconnect, or a grant the provider revoked or let expire, opens a window: everything derived from that
mailbox or drive is deleted once `deletes_at` has passed, and from the start nothing reads it. The window is set once
(a repeated disconnect or error never moves it); a reconnect of the same account inside it closes it with the data
kept. While it is open the owner gets one ops alert per hour, from stored state (`alerted_at`), never from a task name.
Alerts carry names and ids only, never mail or file content.

Public interface:
    PURGE_WINDOW, ALERT_EVERY
    PurgeCause.DISCONNECTED | ACCESS_LOST
    PurgeWindow(deletes_at, cause, alerted_at=None, notified=False)
    open_window(current, cause, now) -> PurgeWindow       the stored window when one is open, else a new one
    purge_due(window, now) -> bool                         the window has passed: purge now
    hours_left(window, now) -> int                         whole hours left, rounded up, 0 once due
    alert_due(window, now) -> bool                         the hourly ops alert is due
    notice_due(window) -> bool                             the user's one chat notice of a Cabinet disconnect is due
    gmail_subject(address) / drive_subject(label)          what the alerts name
    pending_alert(who, user_id, subject, window, now) / deleted_alert(who, user_id, subject) /
        cancelled_alert(who, user_id, subject)             the ops alert texts
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Optional

__all__ = ["PURGE_WINDOW", "ALERT_EVERY", "PurgeCause", "PurgeWindow", "open_window", "purge_due", "hours_left",
           "alert_due", "notice_due", "gmail_subject", "drive_subject", "pending_alert", "deleted_alert",
           "cancelled_alert", "aware"]

PURGE_WINDOW = timedelta(hours=24)
ALERT_EVERY = timedelta(hours=1)
# The hourly sweep is not exact to the second: an alert sent 59 minutes ago is due, so the rhythm stays hourly.
_ALERT_SLACK = timedelta(minutes=5)


class PurgeCause(str, Enum):
    DISCONNECTED = "disconnected"     # the owner disconnected it in the Cabinet
    ACCESS_LOST = "access_lost"       # the provider revoked the grant or let it expire (invalid_grant)


_CAUSE_TEXT = {
    PurgeCause.DISCONNECTED: "disconnected in the Cabinet",
    PurgeCause.ACCESS_LOST: "access revoked or expired",
}


def aware(value: datetime) -> datetime:
    """A stored instant as aware UTC (some stores read datetimes back naive, in UTC)."""
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


@dataclass(frozen=True)
class PurgeWindow:
    """`deletes_at`: when the data goes. `alerted_at`: the last hourly ops alert. `notified`: the user's one chat
    notice went out (raised before the send, as every once-per-transition flag here)."""
    deletes_at: datetime
    cause: PurgeCause
    alerted_at: Optional[datetime] = None
    notified: bool = False

    def alerted(self, at: datetime) -> PurgeWindow:
        return replace(self, alerted_at=at)


def open_window(current: Optional[PurgeWindow], cause: PurgeCause, now: datetime) -> PurgeWindow:
    """Set once: an open window is kept whatever happens next (its cause and its end included)."""
    if current is not None:
        return current
    return PurgeWindow(deletes_at=aware(now) + PURGE_WINDOW, cause=cause)


def purge_due(window: PurgeWindow, now: datetime) -> bool:
    return aware(now) >= aware(window.deletes_at)


def hours_left(window: PurgeWindow, now: datetime) -> int:
    left = (aware(window.deletes_at) - aware(now)).total_seconds()
    return max(0, math.ceil(left / 3600))


def alert_due(window: PurgeWindow, now: datetime) -> bool:
    """One alert per open window per hour; none once the purge is due (the deletion alert follows it)."""
    if purge_due(window, now):
        return False
    return window.alerted_at is None or aware(now) - aware(window.alerted_at) >= ALERT_EVERY - _ALERT_SLACK


def notice_due(window: PurgeWindow) -> bool:
    """A lost grant already has its one reconnect notice (which says the data goes in 24 h); a Cabinet disconnect gets
    this one."""
    return window.cause is PurgeCause.DISCONNECTED and not window.notified


def gmail_subject(address: str) -> str:
    return f"Gmail index ({address or 'unknown address'})"


def drive_subject(label: str) -> str:
    return f'drive "{label}" index and transcripts'


def _who(who: str, user_id: str) -> str:
    return f"{who or 'unknown user'} ({user_id})"


def pending_alert(who: str, user_id: str, subject: str, window: PurgeWindow, now: datetime) -> str:
    at = aware(window.deletes_at).strftime("%Y-%m-%d %H:%M UTC")
    return (f"⏳ Data deletion pending — {_who(who, user_id)}: {subject} will be deleted in "
            f"{hours_left(window, now)} h (at {at}). Cause: {_CAUSE_TEXT[window.cause]}.")


def deleted_alert(who: str, user_id: str, subject: str) -> str:
    return f"🗑 Deleted — {_who(who, user_id)}: {subject}."


def cancelled_alert(who: str, user_id: str, subject: str) -> str:
    return f"✅ Deletion cancelled — reconnected — {_who(who, user_id)}: {subject} is kept."
