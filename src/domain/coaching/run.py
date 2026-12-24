"""The run a coach write belongs to (COACHING_PLATFORM_RFC §5.3.1, §5.5.8): who and where it is, when, how the
client's words came, and the turn it serves. Pure: stdlib and domain.

The kernel's hook 1 builds one per run from what the host tells it (`ProjectRun`): the write tool's handler and the
sitting interface are bound to it, so a write never takes its owner, project, time or provenance from the model.
- `day()` is the client day every record of the run is written on: the host's record day when the run has one (a call
  review is written on the call's day, §5.2.3 `on`), else `client_day(now, zone, cutoff)`;
- `turn` is the turn the run serves, stable across a turn's re-runs (Smart re-runs a whole turn on another provider,
  `attempt` counts them), and None when the run serves none: the re-run keys then key on nothing;
- `turn_text` is the client's own words of the turn (what `observe` copies, and a quote is matched in); `asked_text` the
  coach's words before them, when the host gives them;
- `file_id` and `file_text` are the file the run quotes the client from (a call's text), when the host gives one: the
  run's evidence is then quoted from it alone (`write_ops.py`). The text is in no record, no log and no `repr`;
- `as_of` is the instant of the message the run speaks for, when that is not now: the fold writes what a talk of hours
  ago showed (§5.7, hook 9). The records of such a run carry that instant and that client day, so each stands in the
  sitting its message was of, whatever has been closed since; and an observation of that message already on record is not
  written again;
- `planning` is the plan run (§5.4.8): it opens no sitting, and while the client has one open it brings no unit plan into
  force.

Public interface:
    CoachingRun(...) with .day(cutoff_hour)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional

from .client_day import client_day
from .envelope import TurnRef
from .names import Actor, Modality


@dataclass(frozen=True)
class CoachingRun:
    user_id: str
    slug: str
    package: str
    zone: str
    now: datetime
    origin: str = ""
    modality: Modality = Modality.TYPED
    turn: Optional[TurnRef] = None
    turn_text: str = ""
    asked_text: str = ""
    file_id: str = ""
    file_text: str = field(default="", repr=False)
    actor: str = Actor.COACH_TURN.value
    record_day: Optional[date] = None
    planning: bool = False
    as_of: Optional[datetime] = None

    def day(self, cutoff_hour: int) -> date:
        """The client day this run writes on (module docstring)."""
        return self.record_day if self.record_day is not None else client_day(self.as_of or self.now, self.zone, cutoff_hour)
