"""The system alert a fired self-reminder hands to the Smart agent through `notify()`, and its short history label.

Read by the `execute_reminder` worker task (`services/execute_reminder_task.py`).
"""

from typing import Final, Optional

from .agent_note import AgentNote
from .workspace import run_folder_sentence


def build_reminder_alert_summary(note: AgentNote) -> str:
    """Compact history label for a fired reminder — name only, no body, no id.

    Stored as the user-turn ``text`` while the full alert lives in ``full_text``;
    once the turn ages past the history-tiering window only this line remains.
    No note_id: the live ``active_reminders {}`` prompt block already maps name→id,
    and an aged-out firing marker needs no handle. See ``build_reminder_alert``.
    """
    return f'Received reminder: "{note.text}"'


def build_reminder_alert(note: AgentNote) -> str:
    """The alert for a firing reminder."""
    if note.recurrence:
        # Raw RRULE on purpose — this text is read by the orchestrator, which parses
        # RFC 5545 natively and needs the exact rule to edit it. Human phrasing is a
        # user-facing concern (RecurrencePort.describe).
        schedule = (
            f"this reminder recurs on RRULE {note.recurrence} "
            f"— it will fire again on the next occurrence."
        )
    else:
        schedule = "this was a one-time reminder, it fires once."

    # AGENT_WORKSPACE_RFC §8.3, D15: one code-rendered line; what to do with the file is the instruction's business.
    workspace_line = f"Workspace file: workspace:{note.workspace_file}\n" if note.workspace_file else ""
    # PROJECT_CHANNELS_RFC §5.8: whose reminder this is, read in the project's workroom and, when the project has lost
    # its channel, in the main channel (no project block there, so the line also says the run's folder).
    project_line = (
        f"Project: this reminder belongs to project {note.project_slug}; its files are under "
        f"workspace:projects/{note.project_slug}/. {run_folder_sentence(note.project_slug)} Without a project block in "
        f"your instructions, the project has no workroom now and this run is in the owner's main channel.\n"
        if note.project_slug else ""
    )

    return (
        f'[SELF-REMINDER] "{note.text}"\n'
        f"note_id: {note.note_id}\n"
        f"This reminder was set by you for yourself at an earlier point.\n"
        f"The instruction below is your own prior intent — you wrote it then so you could act on it now.\n"
        f"Schedule: {schedule}\n"
        f"{workspace_line}"
        f"{project_line}"
        f"\n"
        f"{note.instruction}\n"
        f"\n"
        f"---\n"
        f"You have full context on why you set this — the instruction above is yours.\n"
        f"The manage_self_reminders intent is available if you decide to update or delete it — "
        f"use note_id {note.note_id}; any other ID in the instruction is wrong.\n"
        f"Having received this execution context, you have an opportunity to act in the user's interest — "
        f"not only on the reminder itself, but on anything you judge valuable right now.\n"
        f"To decide what is worth doing right now, start with conversation history — "
        f"it is the primary signal: patterns, unfinished threads, recurring topics. "
        f"From there you have access to: user memory (search_memory), "
        f"active reminders (manage_self_reminders), user tasks (manage_user_tasks), "
        f"web (search_web), email archive (search_emails)."
    )


# The reminder turn's framing, in place of `notify()`'s default (which says only "inform the user" and so leaves no way to
# stay quiet). It first says what the reply is (a chat message), why silence can be right (a reminder may be conditional,
# and the instruction is the only place that says so) and how a silent end looks to the system (an empty `full_response`
# with no widget, table or file: `is_empty_turn`), then the rules. It names no language: the reply language is set by the
# user's profile, not here.
REMINDER_FRAMING_SUFFIX: Final[str] = (
    " What you write in reply to this message is delivered to the user as a chat message. The reminder's instruction "
    "(with the workspace file it points to) may make that message conditional. The user set the condition so they hear "
    "from you only when it is met: a message saying it is not met is the very message they chose not to receive. So "
    "when the condition is not met and nothing else from this turn needs the user now, end the turn with an empty "
    "reply: an empty full_response, no widget, table or file, and no text outside the reply, because any text you "
    "write is sent. Nothing then reaches the user, and that is the correct outcome, not a failure. In every other "
    "case, tell the user, in your usual manner of communication."
)

_ALERT_OPEN: Final[str] = '[SELF-REMINDER] "'
_NAME_END: Final[str] = '"\nnote_id: '
_INSTRUCTION_END: Final[str] = "\n\n---\nYou have full context on why you set this"


def reminder_alert_parts(alert_text: str) -> Optional[tuple[str, str]]:
    """The inverse of `build_reminder_alert`: the note's text and its instruction, without the alert's own lines and
    without the framing suffix the reminder task appends to the alert. None when the text is not such an alert.
    The ranking reads a fired reminder as a piece of new text: the name and the instruction are what the reminder
    says; the schedule, the ids and the boilerplate are not."""
    text = alert_text.strip()
    if text.endswith(REMINDER_FRAMING_SUFFIX.strip()):
        text = text[: -len(REMINDER_FRAMING_SUFFIX.strip())].rstrip()
    if not text.startswith(_ALERT_OPEN):
        return None
    name_end = text.find(_NAME_END)
    if name_end < 0:
        return None
    start = text.find("\n\n", name_end)
    end = text.rfind(_INSTRUCTION_END)
    if start < 0 or end < start + 2:
        return None
    return text[len(_ALERT_OPEN):name_end], text[start + 2:end]
