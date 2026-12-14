"""The phone's delivery report (docs/10_rfcs/VOICE_NOTES_RFC.md §15): what the iPhone says about its own uploads, so
a note that never arrives can be told apart from one that was never sent. Observation only: it carries no content and no
full note id (8 hex characters at most), is validated strictly and is logged as one line.

Waived on purpose (one concept): `ReportEvent` is one line of the phone's journal, `PhoneReport` the batch it sends.
"""
from collections import Counter
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

MAX_REPORT_EVENTS = 200
REPORT_EVENT_NAMES = ("sealed", "attempt", "ack", "quarantine", "discard", "key_fetch")


class ReportEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    at: int = Field(ge=0)
    note: str = Field(pattern=r"^([0-9a-f]{1,8})?$")   # "" for an event tied to no note (key fetch, discard)
    event: str = Field(pattern="^(" + "|".join(REPORT_EVENT_NAMES) + ")$")
    path: Optional[int] = Field(default=None, ge=1, le=5)
    status: Optional[int] = Field(default=None, ge=0, le=999)
    error: Optional[str] = Field(default=None, pattern=r"^[a-z_]{1,32}$")
    bytes: Optional[int] = Field(default=None, ge=0)
    backoff_s: Optional[int] = Field(default=None, ge=0)


class PhoneReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    events: List[ReportEvent] = Field(max_length=MAX_REPORT_EVENTS)
    queued: int = Field(ge=0)
    quarantined: int = Field(ge=0)

    def summary(self) -> str:
        """One log line's worth: the counts by event, by status and by error, never a note."""
        events = Counter(e.event for e in self.events)
        statuses = Counter(str(e.status) for e in self.events if e.status is not None)
        errors = Counter(e.error for e in self.events if e.error is not None)
        return (f"events={len(self.events)} by_event={dict(events)} by_status={dict(statuses)} "
                f"by_error={dict(errors)} queued={self.queued} quarantined={self.quarantined}")
