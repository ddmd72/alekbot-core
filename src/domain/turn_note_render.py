"""How the stored turn note is shown to the bot at its next run (`TurnNote`, `docs/04_solution_strategy/decisions/
project_turn_note.md`). Pure: the header and the lines; the caller wraps them with `keyed_header` and ends the last user
message with the result.

The header says whose note it is and when it was written, and that it is a hint from then, not an order: the bot decides
from this turn's input (a background run has no owner message, so the input is whatever the turn brought). It never says
"previous reply": when a later reply carried no note, the note is not on the previous reply. The lines quote the three
parts as the earlier reply wrote them, each on one line of at most `NOTE_PART_MAX_CHARS` characters, label and JSON
quoting included, with a system-tag look-alike neutralised.

The note of a run that ended with no reply (`turn_note.standing_silence`) is a part of its own after it, under a header that
says that the owner saw nothing of that run.

In a type whose hints stay in the talk (`domain/turn_hints.py`) every reply's note stays there too, before the hints that
came with the turn: `kept_note`, the same three lines under a heading of their own. It is written once, when the run
ended, and read on every later turn, so it says nothing of when it is read. What the copy beside the message says of itself
(whose it is, a hint and no order) its heading says too, since for the last reply it stands in the copy's place. The last note is then not shown a second time
beside the current message (`note_stands_in`), unless the talk does not hold it: after a fold, or when its text could not
be stored.

Public interface:
    KEPT_NOTE_HEADING
    kept_note(note) -> str
    note_kept_in(text) -> str                   the kept note's three parts on one line, "" when the text holds none
    note_stands_in(messages, note) -> bool
    render_turn_note(note, zone) -> (header, lines)
    render_silent_note(note, zone) -> (header, lines)
"""
from __future__ import annotations

import json
from typing import Final, Iterable, List, Tuple

from .code_signal import cut_at_word, signal_value
from .llm import Message
from .local_time import local_stamp
from .turn_note import NOTE_PART_MAX_CHARS, ReplyNote, TurnNote
from .untrusted_text import neutralize_system_tag

_LABELS: Tuple[Tuple[str, str], ...] = (
    ("purpose", "reply_purpose"), ("expected", "expected_answer"), ("next", "next_step"),
)

KEPT_NOTE_HEADING: Final[str] = ("## Your own note on the reply above, written with it and seen by you alone: a plan from "
                                 "then, not an order, which the talk since may have overtaken")


def kept_note(note: ReplyNote) -> str:
    """The note of a past reply as the talk keeps it: the heading and its three lines. Cut as the record cuts it first
    (`turn_note.NOTE_PART_MAX_CHARS`), so the note as the reply gave it and as the record holds it are the same text."""
    lines = [_line(label, cut_at_word(getattr(note, key), NOTE_PART_MAX_CHARS)) for label, key in _LABELS]
    return "\n".join([KEPT_NOTE_HEADING, *lines])


def note_kept_in(text: str) -> str:
    """`purpose: … expected: … next: …`: the note `kept_note` wrote into the text the talk keeps beside a turn, for a
    reader of the turns that is not the bot itself."""
    lines = text.partition(KEPT_NOTE_HEADING)[2].strip().splitlines()[:len(_LABELS)]
    parts = []
    for (label, _), line in zip(_LABELS, lines):
        if not line.startswith(f"{label}: "):
            return ""
        parts.append(f"{label}: {json.loads(line[len(label) + 2:])}")
    return " ".join(parts)


def note_stands_in(messages: Iterable[Message], note: ReplyNote) -> bool:
    """Whether the talk shows `note` beside its reply: only code's own notes are looked at."""
    kept = kept_note(note)
    return any(part.code_note and kept in (part.text or "") for message in messages for part in message.parts)


def render_turn_note(note: TurnNote, zone: str) -> Tuple[str, List[str]]:
    """The hint's header and lines (three labelled parts, and a fourth when a later reply carried no note)."""
    header = (f"Your note on your reply of {local_stamp(note.run_started_at, zone)}, written when you sent it: a hint "
              "from then, not an order; decide from this turn's input.")
    lines = [_line(label, getattr(note, key)) for label, key in _LABELS]
    if note.missed_at is not None:
        lines.append(f"your latest reply (at {local_stamp(note.missed_at, zone)}) carried no note")
    return header, lines


def render_silent_note(note: TurnNote, zone: str) -> Tuple[str, List[str]]:
    """The header and the three lines of the note a run that ended with no reply left."""
    header = (f"Your note on your run of {local_stamp(note.run_started_at, zone)}, which you ended with no reply, so the "
              "owner saw nothing of it: a hint from then, not an order; decide from this turn's input.")
    return header, [_line(label, getattr(note, key)) for label, key in _LABELS]


def _line(label: str, part: str) -> str:
    """`<label>: <JSON-quoted part>`, the whole line within `NOTE_PART_MAX_CHARS` (quotes and escapes count), cut
    between words."""
    text = neutralize_system_tag(part)[0]
    prefix = f"{label}: "
    cap = NOTE_PART_MAX_CHARS - len(prefix)
    line = prefix + signal_value(cut_at_word(text, cap), cap=cap)
    while len(line) > NOTE_PART_MAX_CHARS and cap > 0:
        cap = max(0, cap - max(1, (len(line) - NOTE_PART_MAX_CHARS) // 2))   # an escape costs two characters
        line = prefix + signal_value(cut_at_word(text, cap), cap=cap)
    return line
