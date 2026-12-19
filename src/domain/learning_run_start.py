"""What a Learning project's record and files say at the start of a run (`services.learning_signal_reader`). Pure:
stdlib and domain.

The reader reads the learner's files and the project's session record once per run and hands the playbook pilot this one
value: the code signals pending (`learning_signal_finders`) and the open session (`domain.learning_session`), after the
7-day close has been applied. The session record is the one source of "is a lesson open" (alek-ops
`designs/learning_state_layer.md` §4). A read that failed or was not made says so (`session_read` False): it never reads
as "no session is open". Nothing is stored here.

`RunSession` is the run's own copy of what it knows about the session: the run-start read, replaced by each session write
the run applied, so the tutor's `session` operations compare against it and one `records` batch may open and then close.

Public interface:
    LearningRunStart(signals=(), session=None, session_read=False, at=None, state=None)
    RunSession(read, session, started_at); RunSession.of(start, now)
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Tuple

from .learning_session import LESSON_KIND, LearningSession
from .learning_signal import CodeSignal
from .learning_state_inputs import LearningStateInputs


@dataclass(frozen=True)
class LearningRunStart:
    """The run-start read of a Learning project: its pending code signals, the open session once the 7-day close was
    applied (`session`, meaningful only when `session_read`), the run's start mark `at`, and `state`: everything the state
    renderer reads that the reader found (the pilot adds the stage's level, the pause and the note; None when the
    project holds no words ledger, so no state is read)."""
    signals: Tuple[CodeSignal, ...] = ()
    session: Optional[LearningSession] = None
    session_read: bool = False
    at: Optional[datetime] = None
    state: Optional[LearningStateInputs] = None

    @property
    def lesson_open(self) -> Optional[bool]:
        """Whether an open lesson session was read (None: the record was not read, which places no lesson card)."""
        if not self.session_read:
            return None
        return self.session is not None and self.session.kind == LESSON_KIND


@dataclass
class RunSession:
    """One run's knowledge of the session record (module docstring). `read` False: the run holds no session read (the
    pilot or its ranking is off, or the record read failed), and session operations are refused. `started_at` is the
    run's start mark, the first learner turn of a session the run opens."""
    read: bool = False
    session: Optional[LearningSession] = None
    started_at: Optional[datetime] = None

    @classmethod
    def of(cls, start: LearningRunStart, now: datetime) -> "RunSession":
        return cls(read=start.session_read, session=start.session, started_at=start.at or now)
