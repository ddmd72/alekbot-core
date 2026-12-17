"""What the learning clock keeps on a Learning project's record (alek-ops `designs/learning_type_build_plan.md` §2.4,
the code clock; the repo trap: a Cloud Tasks name is no "once per day" guard, so the rhythm comes from stored state).

- `last_round_on`: the learner's day the daily round was last raised; the clock raises the round only when the window
  has started and this is not today, and takes the day in one transaction (`ProjectStorePort.claim_clock_round`), so two
  ticks never raise one day's round twice;
- `last_call_on`: the learner's day (in their zone) the latest call with the voice tutor bound to this project started,
  recorded when the call ends whether or not the learner sends it to the project (`TutorCallHandoff.call_ended` through
  `ProjectStorePort.record_call_day`, one field in one transaction, so it never overwrites the round's claim). The
  silence ladder reads it as activity beside the learner's owner turns and the calls kept in `calls/`
  (`learning_silence.project_last_active_day`);
- `last_sent_on`: the learner's day a round or a lesson offer of the clock last went out (recorded after the send,
  through `ProjectStorePort.record_clock_sent`, one field in one transaction). `last_round_on` cannot say it: the claim
  takes the day before anything is sent, and a day with nothing to send keeps its claim. The clock offers a lesson only
  when the learner has been active on or after this day, so an unanswered message gets no offer after it;
- `signals`: the raises an earlier clock recorded, one entry per raise (`RaisedSignal`). Nothing writes or reads it
  now: a code signal is worked out from the learner's files at the start of every Learning run and closes when the
  files show it handled (`learning_signal`). It stays so that stored records keep parsing.

Optional on the record: a project made before (or of another type) has none, and no migration is needed.

The module holds the clock state and one raise on purpose (one concept), waiving the one-public-class rule.

Public interface:
    RaisedSignal(kind, subject, raised_on)
    LearningClockState(last_round_on, last_call_on, last_sent_on, signals)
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


class LearningClockState(BaseModel):
    """The clock's stored state on a project's record (module docstring)."""
    model_config = ConfigDict(extra="forbid")
    last_round_on: Optional[date] = None
    last_call_on: Optional[date] = None
    last_sent_on: Optional[date] = None
    signals: List[RaisedSignal] = Field(default_factory=list)
