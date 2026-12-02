"""
Agent Note domain model.

A self-reminder written by the orchestrator to itself.
When the reminder fires, its instruction is run as a new conversation —
exactly as if the user had written it.
"""

from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

from .project import parse_project_session_id
from .task_complexity import TaskComplexity

# The delegate context field that makes a commission's new reminders the project's own (PROJECT_CHANNELS_RFC §5.8).
ABOUT_PROJECT_FIELD = "about_this_project"


@dataclass
class AgentNote:
    """Persisted orchestrator self-reminder."""
    note_id: str
    user_id: str
    text: str                               # Short display label (≤15 words)
    instruction: str                        # Full execution context, run when fired
    created_at: datetime
    due: datetime                           # UTC — when to fire
    # RFC 5545 RRULE without DTSTART ("FREQ=WEEKLY;BYDAY=TU,FR"); None → one-time.
    # The anchor is always ``due``, so the rule is a pure pattern. Evaluated
    # against the user's local wall clock via RecurrencePort.
    recurrence: Optional[str] = None
    last_fired: Optional[datetime] = None   # UTC — updated after each fire
    # Execution tier for Smart when this reminder fires.
    # None → default simple_analytics (BALANCED + thinking=low).
    # Set by NotesAgent LLM at creation time based on instruction complexity.
    complexity: Optional[TaskComplexity] = None
    # Idempotency token: due-time of the most recent fire that was
    # actually delivered to the user. Set by the worker on success.
    # Cloud Tasks may retry execute_reminder; the worker checks
    # ``last_delivered_due == due_at`` and short-circuits to avoid
    # delivering the same fire twice.
    # See docs/10_rfcs/NOTIFICATION_DELIVERY_REFACTOR_RFC.md § 7 D.3.
    last_delivered_due: Optional[datetime] = None
    # A workspace path the reminder's run uses as its instruction says. Bound by code in NotesAgent so the path
    # survives NotesAgent's LLM rewriting the text (AGENT_WORKSPACE_RFC §8.3, D15); rendered wherever a reminder is
    # shown, in the alert as one line.
    workspace_file: Optional[str] = None
    # The project whose workroom the reminder fires in (PROJECT_CHANNELS_RFC §5.8); set by code in NotesAgent on
    # create, never by its LLM, and never changed by an update. None: an ordinary reminder (the primary channel).
    project_slug: Optional[str] = None


@dataclass
class NoteCreate:
    """Input for creating a new self-reminder."""
    user_id: str
    text: str                               # Short display label
    instruction: str                        # Full execution context
    due: datetime                           # UTC
    recurrence: Optional[str] = None        # RRULE, see AgentNote.recurrence
    complexity: Optional[TaskComplexity] = None
    workspace_file: Optional[str] = None    # see AgentNote.workspace_file
    project_slug: Optional[str] = None      # see AgentNote.project_slug


@dataclass
class NoteUpdate:
    """Input for updating an existing self-reminder (PATCH semantics)."""
    note_id: str
    user_id: str
    text: Optional[str] = None
    instruction: Optional[str] = None
    due: Optional[datetime] = None          # UTC
    recurrence: Optional[str] = None        # RRULE; None = leave unchanged
    complexity: Optional[TaskComplexity] = None
    # PATCH cannot express "remove" through None — that already means "leave
    # unchanged" — so turning a recurring reminder back into a one-time one needs
    # its own flag. Without it the only way back was delete + recreate.
    clear_recurrence: bool = False
    workspace_file: Optional[str] = None    # None = leave unchanged
    # "remove" in the delegation context (AGENT_WORKSPACE_RFC §8.3) — the clear_recurrence pattern.
    clear_workspace_file: bool = False


def about_project_flag(raw_flag: Any) -> bool:
    """True for the delegate flag's true value: `True`, or the string "true" in any case, spaces around it ignored."""
    return raw_flag is True or (isinstance(raw_flag, str) and raw_flag.strip().lower() == "true")


def reminder_project_slug(raw_flag: Any, history_session_id: Any, user_id: str) -> Optional[str]:
    """The project a reminder created in this turn belongs to: the turn's project when the delegate flag is true
    (`True`, or the string "true" in any case) and the turn's history is a project session of `user_id` (its own
    project); None otherwise. Pass `True` as the flag to read the turn's own project."""
    if not about_project_flag(raw_flag):
        return None
    parsed = parse_project_session_id(history_session_id)
    if parsed is None or not user_id or parsed[0] != user_id:
        return None
    return parsed[1]
