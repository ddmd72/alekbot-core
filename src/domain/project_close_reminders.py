"""The reminders a closed project leaves behind, told to the owner in his primary chat.

The owner's close of a project changes none of its reminders (`AgentNote.project_slug`): they keep firing, in the
primary chat once the channel is released. So the close lists the ones still set there, as one message that asks what
to keep, move or cancel, and stores it in the primary session as a pair, so that Smart on the owner's next turn there
reads what was asked and works his answer with its reminder tools.

The pair follows the memory-review shape (`fact_review_frame.py`): the user part is a bare `[System: …]` frame that says
the owner did not write it and what the next message is (bare by design: a stored history frame carries no turn key,
and the `[System:` prefix is how the fact review knows it is not the owner's words); the model part is the message as
the owner was shown it. The consolidator reads this frame under its own rule (`CONSOLIDATION_POLICIES`,
`Domain_Scope.closed_project_reminders`), which quotes the shape below: changing it changes what the prompt quotes.
"""
from dataclasses import dataclass
from datetime import tzinfo
from typing import Callable, List, Optional, Sequence

from .agent_note import AgentNote
from .project import is_valid_slug
from .ui_messages import UIMessage


@dataclass(frozen=True)
class CloseReminder:
    """One open reminder of the closed project as the owner is shown it: its label, its next firing in his local time,
    and its repetition as a phrase (None: it fires once)."""
    text: str
    when: str
    recurrence: Optional[str] = None


def close_reminders_frame(slug: str) -> str:
    """The user part before the list: the owner did not write it; the system says what the next message is."""
    if not is_valid_slug(slug):
        raise ValueError(f"not a project name: {slug!r}")
    return f"[System: project {slug} closed — Alek listed its open reminders]"


def open_reminders_of(notes: Sequence[AgentNote], slug: str) -> List[AgentNote]:
    """The project's own reminders among the owner's active ones, the soonest first."""
    return sorted((n for n in notes if n.project_slug == slug), key=lambda n: n.due)


def close_reminder(note: AgentNote, zone: tzinfo, describe: Optional[Callable[[str], str]]) -> CloseReminder:
    """The reminder as the list shows it: the next firing in `zone`, the rule phrased by `describe` (the rule as stored
    when there is none)."""
    when = note.due.astimezone(zone).strftime("%Y-%m-%d %H:%M")
    recurrence = None
    if note.recurrence:
        recurrence = describe(note.recurrence) if describe is not None else note.recurrence
    return CloseReminder(text=note.text, when=when, recurrence=recurrence)


def render_close_reminders(slug: str, reminders: Sequence[CloseReminder],
                           strings: Callable[[UIMessage], str]) -> str:
    """The message: which reminders of `slug` are still set, each with when it fires next and how it repeats, and the
    question what to keep, move or cancel; `strings` are the owner's UI strings."""
    lines = []
    for r in reminders:
        if r.recurrence is None:
            lines.append(strings(UIMessage.PROJECT_CLOSED_REMINDER_ONCE).format(text=r.text, when=r.when))
        else:
            lines.append(strings(UIMessage.PROJECT_CLOSED_REMINDER_REPEATS).format(
                text=r.text, when=r.when, recurrence=r.recurrence))
    return strings(UIMessage.PROJECT_CLOSED_REMINDERS).format(slug=slug, reminders="\n".join(lines))
