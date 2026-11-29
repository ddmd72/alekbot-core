"""Where an external task is created from (EXTERNAL_TASK_CONFIRMATION_AND_ALERTS decision record).

The entry decides what a create does, and code sets it, never a model: a task created in a chat turn, or at the owner's
request during a voice call with Lelik (decision record `external_task_voice_entry.md`), waits for the owner's
confirmation in the chat (`held`, with a code returned once); a task created while one of the owner's reminders runs
goes straight to the queue, because the owner approved that reminder when it was set.

`task_entry(context)` reads the entry from a run's context, in code: the owner's chat turn is `interactive_delivery`, a
voice request is the `run_origin` the Alek gateway sets (`ask_alek`, `send_to_chat`), a reminder's run is its
`run_origin`. Any other run (the daily email review, a delivery alert, Lelik's own `/voice/delegate`) has no entry and
never reaches the queue. Which call chain each entry may arrive by is the task specialist's check, not this one.

Public interface:
    TaskEntry.CHAT / TaskEntry.VOICE / TaskEntry.REMINDER
    HELD_ENTRIES: the entries whose task waits for the owner's confirmation
    REMINDER_RUN_ORIGIN: the `run_origin` of a reminder's run
    task_entry(context) -> Optional[TaskEntry]
"""
from enum import Enum
from typing import Any, FrozenSet, Mapping, Optional

from .voice_errand import VOICE_RUN_ORIGINS

REMINDER_RUN_ORIGIN = "background:execute_reminder"


class TaskEntry(str, Enum):
    CHAT = "chat"
    VOICE = "voice"
    REMINDER = "reminder"


HELD_ENTRIES: FrozenSet[TaskEntry] = frozenset({TaskEntry.CHAT, TaskEntry.VOICE})


def task_entry(context: Mapping[str, Any]) -> Optional[TaskEntry]:
    """CHAT on the owner's own chat turn, VOICE on the owner's request in a voice call, REMINDER while one of the
    owner's reminders runs, otherwise None."""
    if context.get("interactive_delivery"):
        return TaskEntry.CHAT
    origin = context.get("run_origin")
    if isinstance(origin, str) and origin in VOICE_RUN_ORIGINS:
        return TaskEntry.VOICE
    if origin == REMINDER_RUN_ORIGIN:
        return TaskEntry.REMINDER
    return None
