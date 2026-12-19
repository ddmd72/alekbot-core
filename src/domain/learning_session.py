"""A Learning project's session: a piece of work over several of the learner's messages (a phrase lesson, a first
meeting with a grammar form, a check) that the tutor names and plans itself (alek-ops `designs/learning_state_layer.md`
v0.3 §4). Pure: stdlib, pydantic and domain only.

No list of procedures in code and no step graph: what the work is (`kind`), the map item or topic block it is on
(`item`), why the tutor does it (`why`) and its own plan (`plan`, step titles) are the tutor's words; where it stands in
its plan is said by its note on its last reply (`turn_note`). Code keeps one field of its own,
`last_learner_turn_at`: the start mark of the latest learner turn stored while the session was open, whether or not its
reply carried a note (the opening run's start mark until then), from which the state shows "last step N days ago" and
the session closes itself after `SESSION_EXPIRY`. Any learner turn counts: a learner active once a week whose one reply
missed its note is still active (the miss is the note's `missed_at`). Learner turns only: the clock replies every day
and would keep a session open for ever.

The rules code enforces, and nothing else (§4.4):
- at most one session is open (`open_decision`): a new one opens only when none is; on the open session with the same
  `item` an open replaces its `why` and `plan` (how the tutor gives a lesson code opened its plan); any other open is
  refused, the open one must close first; the tutor never opens kind `lesson` (a lesson opens itself);
- the text caps (`session_text_problem`); values are rendered quoted;
- every write is conditional on what the run read (`ProjectStorePort.open_learning_session`, `update_learning_session`,
  `close_learning_session`);
- an open session whose last learner turn is `SESSION_EXPIRY` or more old is closed by code at the start of a run
  (`session_expired`);
- the lapse is computed each turn, nothing stored (`session_lapsed`, the lesson's rule over `lesson_pause`).

The module holds the session record, its write outcome and its rules on purpose (one concept), waiving the
one-public-class rule.

Public interface:
    LESSON_KIND, KIND_MAX_CHARS, WHY_MAX_CHARS, PLAN_MAX_STEPS, STEP_MAX_CHARS, SESSION_EXPIRY
    LearningSession(kind, item, why, plan, last_learner_turn_at)
    LearningSessionChange (APPLIED, NO_PROJECT, ARCHIVED, CHANGED)
    OpenDecision (OPEN, REPLACE, ALREADY_OPEN, REFUSED_ANOTHER_OPEN, REFUSED_LESSON_KIND)
    new_session(kind, why, plan, item, run_started_at) -> LearningSession
    open_decision(current, kind, item, by_code=False) -> OpenDecision
    session_text_problem(kind, why, plan, *, replace=False) -> Optional[str]
    session_after_learner_turn(session, run_started_at) -> Optional[LearningSession]
    days_since_last_learner_turn(session, now) -> int
    session_expired(session, now) -> bool
    session_lapsed(session, pause, now) -> bool
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Final, List, Optional, Sequence

from pydantic import BaseModel, ConfigDict, Field

from .lesson_pause import LessonPause, lesson_lapsed

LESSON_KIND: Final[str] = "lesson"      # the kind code opens a lesson with; the tutor never opens it
KIND_MAX_CHARS: Final[int] = 60
WHY_MAX_CHARS: Final[int] = 200
PLAN_MAX_STEPS: Final[int] = 8
STEP_MAX_CHARS: Final[int] = 60
SESSION_EXPIRY: Final[timedelta] = timedelta(days=7)   # owner Q3: closed after a week with no learner turn


class LearningSession(BaseModel):
    """The open session on a Learning project's record (module docstring). Caps are checked where the tutor's words
    come in (`session_text_problem`), never on load: a stored record always reads."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    kind: str
    item: Optional[str] = None
    why: str
    plan: List[str] = Field(default_factory=list)
    last_learner_turn_at: datetime


class LearningSessionChange(str, Enum):
    """What a conditional session write came to (`ProjectStorePort.*_learning_session`): applied; no such project; the
    project is closed; or the stored session is not the one the run read (nothing written)."""
    APPLIED = "applied"
    NO_PROJECT = "no_project"
    ARCHIVED = "archived"
    CHANGED = "changed"


class OpenDecision(str, Enum):
    """What an open asked on a record holding `current` comes to (`open_decision`)."""
    OPEN = "open"                                  # none is open: a new session
    REPLACE = "replace"                            # the open one has this item: its why and plan are replaced
    REFUSED_ANOTHER_OPEN = "refused_another_open"  # another session is open: close it first
    REFUSED_LESSON_KIND = "refused_lesson_kind"    # the tutor asked for kind `lesson`, which only code opens
    ALREADY_OPEN = "already_open"                  # code's lesson on the item the open session is on: nothing to do


def new_session(kind: str, why: str, plan: Sequence[str], item: Optional[str],
                run_started_at: datetime) -> LearningSession:
    """A session opened by the run that started at `run_started_at`: its start mark is the session's first learner
    turn until a later one is stored."""
    return LearningSession(kind=kind, item=item, why=why, plan=list(plan), last_learner_turn_at=run_started_at)


def open_decision(current: Optional[LearningSession], kind: str, item: Optional[str],
                  by_code: bool = False) -> OpenDecision:
    """Whether an open of `kind` on `item` may be written over `current` (the session the run read; None: none open).
    `by_code`: code opens a lesson (a lesson phrase added); on the item the open session is already on (every lesson
    phrase after the first) that is `ALREADY_OPEN`, nothing to write. Same item means both name one item; a session
    without an item never matches another. The tutor's open on the open session's item is `REPLACE` whatever kind it
    sent (the kind is ignored, the stored one stays); kind `lesson` on any other item is refused."""
    on_open_item = current is not None and item is not None and current.item == item
    if on_open_item and not by_code:
        return OpenDecision.REPLACE       # whatever kind the tutor sent: the stored kind stays, a lesson's included
    if kind == LESSON_KIND and not by_code:
        return OpenDecision.REFUSED_LESSON_KIND
    if current is None:
        return OpenDecision.OPEN
    if on_open_item:
        return OpenDecision.ALREADY_OPEN
    return OpenDecision.REFUSED_ANOTHER_OPEN


def session_text_problem(kind: str, why: str, plan: Sequence[str], *, replace: bool = False) -> Optional[str]:
    """The one-line reason the tutor's words cannot open a session, or None: a non-blank kind of at most
    `KIND_MAX_CHARS`, a non-blank why of at most `WHY_MAX_CHARS`, and one to `PLAN_MAX_STEPS` non-blank step titles of
    at most `STEP_MAX_CHARS` each. `replace` (an open that replaces the open session's why and plan): the kind is
    ignored, so none is required or checked."""
    if not replace and (not kind.strip() or len(kind) > KIND_MAX_CHARS):
        return f"kind: one line of 1 to {KIND_MAX_CHARS} characters"
    if not why.strip() or len(why) > WHY_MAX_CHARS:
        return f"why: 1 to {WHY_MAX_CHARS} characters"
    if not plan or len(plan) > PLAN_MAX_STEPS:
        return f"plan: 1 to {PLAN_MAX_STEPS} steps"
    for index, step in enumerate(plan, start=1):
        if not step.strip() or len(step) > STEP_MAX_CHARS:
            return f"plan step {index}: 1 to {STEP_MAX_CHARS} characters"
    return None


def session_after_learner_turn(session: Optional[LearningSession],
                               run_started_at: datetime) -> Optional[LearningSession]:
    """The session after a learner turn that started at `run_started_at` was stored (its reply with or without a
    note), or None when the record keeps what it holds (no session open, or its last learner turn is that late or later:
    the mark never moves back)."""
    if session is None or _utc(run_started_at) <= _utc(session.last_learner_turn_at):
        return None
    return LearningSession(**{**session.model_dump(), "last_learner_turn_at": run_started_at})


def days_since_last_learner_turn(session: LearningSession, now: datetime) -> int:
    """Whole days from the session's last learner turn to `now` (0 within the first day; never negative)."""
    return max(0, (_utc(now) - _utc(session.last_learner_turn_at)).days)


def session_expired(session: LearningSession, now: datetime) -> bool:
    """Whether the session's last learner turn is `SESSION_EXPIRY` or more before `now`: code closes it at the run's
    start."""
    return _utc(now) - _utc(session.last_learner_turn_at) >= SESSION_EXPIRY


def session_lapsed(session: Optional[LearningSession], pause: LessonPause, now: datetime) -> bool:
    """Whether the open session lapsed on the learner's turn starting at `now`: the lesson's lapse rule
    (`lesson_pause.lesson_lapsed`, the pause that folds the session or the owner's own cut since the previous learner
    turn) applied to any session. No session: nothing lapses."""
    return session is not None and lesson_lapsed(pause, now)


def _utc(at: datetime) -> datetime:
    """A naive instant read as UTC (a stored mark is UTC), so an aware and a naive one compare."""
    return at.replace(tzinfo=timezone.utc) if at.tzinfo is None else at
