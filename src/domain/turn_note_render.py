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

Public interface:
    render_turn_note(note, zone) -> (header, lines)
    render_silent_note(note, zone) -> (header, lines)
"""
from __future__ import annotations

from typing import List, Tuple

from .code_signal import cut_at_word, signal_value
from .local_time import local_stamp
from .turn_note import NOTE_PART_MAX_CHARS, TurnNote
from .untrusted_text import neutralize_system_tag

_LABELS: Tuple[Tuple[str, str], ...] = (
    ("purpose", "reply_purpose"), ("expected", "expected_answer"), ("next", "next_step"),
)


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
