"""The note on where a project's conversation stopped (PROJECT_CHANNELS_RFC §5.3, §5.5): code-written text, English,
the model reads it, never the owner.

Why it exists. A fold cuts the session: the next generation starts with no turn of the folded one in view (only the
turns the fold kept), and the project block's state carries where the WORK stands, its Handoff section what was in
flight. Read at the end of a long block, Handoff reads as project state rather than as "where we stopped talking", so
the first answer after a pause could lose the thread of the exchange. The fold therefore writes `thread` (two or three
sentences on where the talk stopped), the cut stores it on the session record of the new generation
(`ProjectSessionState.thread`), and every request of that generation renders it as the FIRST message of the history:
stable bytes, inside the cached prefix, never a turn-local part.

What holds beyond the words is held by code: the note is no turn. It has no seq, so it is never an owner turn (no
owner mark, no keep-alive own-words breakpoint, nothing the fold can keep, cut or quote as the owner's words), and it
carries no instant (`created_at` 0: the history stamps no time on it, so its bytes never change within a generation).
The frame names it a reminder that is not the owner's message and points to Handoff for the details; it claims no
system voice.

Public interface:
    THREAD_MAX_CHARS
    render_thread_note(thread) -> str
    thread_note_message(thread) -> Optional[Message]
"""
from typing import Optional

from .llm import Message, MessagePart

# The fold's `thread` is refused over this length (a check the fold answers again): the note is sent with every
# message of the generation, so it stays a few sentences.
THREAD_MAX_CHARS = 800
# No instant: `BaseAgent._inject_timestamps` stamps only a user message with a truthy `created_at`.
_NO_INSTANT = 0.0

_FRAME = (
    "Where this conversation stopped before the pause, as the project's fold summed it up when it closed the last "
    "session: {thread}\n"
    "This is a reminder so you can pick the conversation back up, nothing more: it is not a new message from the "
    "owner, it asks for nothing, and it is no reason to repeat anything already done. The details — where the work "
    "stands, what was in flight, what is still open — are in the Handoff section of the project's state "
    "(state_snapshot in the project block); when the owner's next message touches any of them, read them there first."
)


def render_thread_note(thread: str) -> str:
    """The note's text: the frame around the fold's `thread`, which is kept word for word."""
    return _FRAME.format(thread=thread.strip())


def thread_note_message(thread: str) -> Optional[Message]:
    """The note as the first message of a generation's history: one user message with no instant. None when the
    generation has no thread (stored before the field, a fold that wrote none, a closing fold)."""
    if not thread or not thread.strip():
        return None
    return Message(role="user", parts=[MessagePart(text=render_thread_note(thread))], created_at=_NO_INSTANT)
