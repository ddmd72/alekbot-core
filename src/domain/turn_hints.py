"""The hints of a past project turn, as the talk keeps them beside it until the fold (PROJECT_CHANNELS_RFC §5.3; only a
project whose type declares `TypeDescriptor.hints_stay`): code-written text, English, the model reads it, never the
owner.

Why it exists. A run's behaviour hints ride its request alone, so the next turn's model sees what was answered and not
what the answer rested on. For such a type they stand in the talk from then on, right after the turn's answer, so what
was already tried and in which moment can be read there; nothing sorts, judges or removes them, the fold ends them.

What holds beyond the words is held by code:
- **the bytes never change.** The text is made once, when the run ended (`PlaybookPilot.turn_hints`), and stored as it
  will be sent; the only thing put around it later is the system note of the generation's own key
  (`ProjectSession.project.current_key`), which stands still until the cut. The message carries no instant
  (`created_at` 0), so no time is stamped on it.
- **nobody said it.** It is a user-role message because every provider takes one there, but the part is keyed as a system
  note and marked `MessagePart.code_note`, and it is no field of the stored turn: a reader of the turns (the archive,
  the export, the ranker, the long-turn note, the fold's own block) meets no word of it.

Public interface:
    storable_hints(text) -> str                 the text as stored: system-tag look-alikes in it neutralised
    keyed_hints(text, key) -> str               the stored text as the history sends it
    turn_hints_message(keyed) -> Message        the message after the turn's answer
"""
from .llm import Message, MessagePart
from .system_fingerprint import wrap_system
from .untrusted_text import neutralize_system_tag

# No instant: `BaseAgent._inject_timestamps` stamps only a user message with a truthy `created_at`.
_NO_INSTANT = 0.0


def storable_hints(text: str) -> str:
    """`text` with every look-alike of the system tag in it neutralised (a counted fact quotes the person's own files):
    done before it is stored, since the history sends the stored bytes and neutralises nothing in them."""
    return neutralize_system_tag(text)[0]


def keyed_hints(text: str, key: str) -> str:
    return wrap_system(text, key)


def turn_hints_message(keyed: str) -> Message:
    return Message(role="user", parts=[MessagePart(text=keyed, code_note=True)], created_at=_NO_INSTANT)
