"""What the learning clock keeps on a Learning project's record (alek-ops `designs/learning_type_build_plan.md` §2.4,
the code clock; the repo trap: a Cloud Tasks name is no "once per day" guard, so the rhythm comes from stored state).

- `last_round_on`: the learner's day the daily round was last raised; the clock raises the round only when the window
  has started and this is not today, and takes the day in one transaction (`ProjectStorePort.claim_clock_round`), so two
  ticks never raise one day's round twice;
- `signals`: the raises an earlier clock recorded, one entry per raise (`RaisedSignal`, its `key`
  `<kind>:<subject>:<day>`; `ProjectStorePort.record_signal_raise` refuses a key it holds). Nothing writes or reads it
  now: a code signal is worked out from the learner's files at the start of every Learning run and closes when the
  files show it handled (`learning_signal`). It stays so that stored records keep parsing.

Optional on the record: a project made before (or of another type) has none, and no migration is needed.

The module holds the clock state and one raise on purpose (one concept), waiving the one-public-class rule.

Public interface:
    RaisedSignal(kind, subject, raised_on)      .key
    LearningClockState(last_round_on, signals)  .last_raise(kind, subject) -> Optional[date]
"""
from datetime import date
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class RaisedSignal(BaseModel):
    """One raise of a code signal an earlier clock recorded: its kind (`learning_signal.SignalKind` value), what it is
    about (a word's record id for a leech) and the learner's day it was raised."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    kind: str
    subject: str
    raised_on: date

    @property
    def key(self) -> str:
        """The fact this raise stands for: one fact, one raise."""
        return f"{self.kind}:{self.subject}:{self.raised_on.isoformat()}"


class LearningClockState(BaseModel):
    """The clock's stored state on a project's record (module docstring)."""
    model_config = ConfigDict(extra="forbid")
    last_round_on: Optional[date] = None
    signals: List[RaisedSignal] = Field(default_factory=list)

    def last_raise(self, kind: str, subject: str) -> Optional[date]:
        """The day `kind` was last raised about `subject`, or None when never."""
        days = [s.raised_on for s in self.signals if s.kind == kind and s.subject == subject]
        return max(days) if days else None
