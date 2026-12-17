"""The pieces of new text a run brings, as the ranking reads them. Pure: stdlib and domain.

A project run decides at several moments what to do next, and each moment starts from a piece of new text: the
owner's message, an inbox item resting on his words said elsewhere, a note a sender handed over, a reminder that fell
due, the press of a button on a proposal, the daily email batch, a tool result inside the run, the task the learning
clock woke for (the round). A code signal is no piece: it is context of every ranker call of a Learning run, and its
card one more chain of the table (`learning_signal`). The cut (`moment_cut`)
admits a moment by the input's word in the vocabulary (`moment_vocabulary.INPUTS`); a piece the vocabulary has no word
for carries `value=None` and meets only moments not restricted to an input list. The `kind` line is what the ranker
reads in its `(kind: ...)` heading and the main model reads in the chain pointer, so it says what the text is and, when
it matters, where it came from.

This module holds an enum and the input it shapes (waiving the one-public-class rule) with the constructors of each
shape and the collector of a run's start pieces.

Public interface:
    InputShape, SHAPE_VALUES
    RunInput(shape, value, kind, text)
    owner_text_input, relayed_input, sender_note_input, checkpoint_input, draft_press_input, email_batch_input,
    tool_result_input, learning_task_input
    run_start_inputs(owner_text=, owner_turn=, context=) -> tuple[RunInput, ...]
    outside_item_count(owner_turn=, context=) -> int    the outside items the run takes in (the many-items event)
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum
from typing import Any, Final, Mapping, Optional, Sequence

from .moment_vocabulary import INPUTS
from .project_inbox import SHOW_MAX, InboxItem, InboxWhose, items_from_context
from .project_inbox_texts import inbox_source_phrase

EMAIL_FOR_TRIAGE_KEY: Final[str] = "email_for_triage"

_PART_JOIN = " · "


class InputShape(str, Enum):
    OWNER_TEXT = "owner_text"        # the owner's message opening his turn
    RELAYED_WORDS = "relayed_words"  # an inbox item resting on the owner's words said elsewhere
    SENDER_NOTE = "sender_note"      # an inbox item resting on the sender's judgement
    CHECKPOINT = "checkpoint"        # a reminder the bot set fell due
    DRAFT_PRESS = "draft_press"      # the owner pressed a button on a proposal, the save done
    DRAFT_PRESS_REFUSED = "draft_press_refused"      # the same, the save refused
    DRAFT_COMMAND = "draft_command"                  # the owner's `$project` command, done
    DRAFT_COMMAND_REFUSED = "draft_command_refused"  # the same, refused
    EMAIL_BATCH = "email_batch"      # the daily email review's batch
    TOOL_RESULT = "tool_result"      # a tool result inside the run
    LEARNING_TASK = "learning_task"  # the tasks the learning clock woke for (code-written lines)


# shape -> the input values it may carry (None: the vocabulary has no word for it)
SHAPE_VALUES: Mapping[InputShape, frozenset[Optional[str]]] = {
    InputShape.OWNER_TEXT: frozenset({"owner-message"}),
    InputShape.RELAYED_WORDS: frozenset({"owner-message"}),
    InputShape.DRAFT_PRESS: frozenset({"owner-message"}),
    InputShape.DRAFT_PRESS_REFUSED: frozenset({"owner-message"}),
    InputShape.DRAFT_COMMAND: frozenset({"owner-message"}),
    InputShape.DRAFT_COMMAND_REFUSED: frozenset({"owner-message"}),
    InputShape.SENDER_NOTE: frozenset({None}),
    InputShape.CHECKPOINT: frozenset({"checkpoint-due"}),
    InputShape.EMAIL_BATCH: frozenset({None}),
    InputShape.TOOL_RESULT: frozenset({"file-read", "worker-result", "web-search", "specialist-answer"}),
    InputShape.LEARNING_TASK: frozenset({None}),
}


@dataclass(frozen=True)
class RunInput:
    """One piece of new text a run brings. `value`: its word in `moment_vocabulary.INPUTS`, None when the vocabulary
    has none (the cut then admits only moments not restricted to an input list). `kind`: the line the ranker reads in
    its `(kind: ...)` heading and the main model reads in the chain pointer (the value's phrase, plus where it came
    from when that matters). `text`: the text itself, possibly outside content."""
    shape: InputShape
    value: Optional[str]
    kind: str
    text: str

    def __post_init__(self) -> None:
        if self.value not in SHAPE_VALUES[self.shape]:
            raise ValueError(f"the value {self.value!r} is not one of the {self.shape.value} shape")
        if not self.kind.strip() or "\n" in self.kind or "\r" in self.kind or _PART_JOIN in self.kind:
            raise ValueError("an input kind is one non-empty line without ' · '")
        if not self.text.strip():
            raise ValueError("an input carries text")


def owner_text_input(text: str) -> RunInput:
    """The owner's message opening his turn."""
    return RunInput(InputShape.OWNER_TEXT, "owner-message", INPUTS["owner-message"].phrase, text)


def relayed_input(item: InboxItem) -> RunInput:
    """An inbox item resting on the owner's words: the quoted words are the text, the source goes in the kind line."""
    kind = f"{INPUTS['owner-message'].phrase}, relayed from {inbox_source_phrase(item)}"
    return RunInput(InputShape.RELAYED_WORDS, "owner-message", kind, item.quoted_owner_words)


def sender_note_input(item: InboxItem) -> RunInput:
    """An inbox item resting on the sender's judgement."""
    return RunInput(InputShape.SENDER_NOTE, None, f"note handed over from {inbox_source_phrase(item)}", item.text)


def checkpoint_input(name: str, instruction: str) -> RunInput:
    """A reminder that fell due: its name, a blank line, its instruction."""
    return RunInput(InputShape.CHECKPOINT, "checkpoint-due", "reminder fallen due", f"{name}\n\n{instruction}")


def draft_press_input(label: str, lines: Sequence[str], *, command: bool = False, refused: bool = False) -> RunInput:
    """The owner's act on a proposal: the label, then each change line on its own line. `command`: a `$project`
    command, not a button press; `refused`: the save was refused, nothing changed. One shape per combination, so each
    gets a ROLE text that holds for it."""
    if command:
        shape = InputShape.DRAFT_COMMAND_REFUSED if refused else InputShape.DRAFT_COMMAND
        kind = f"{INPUTS['owner-message'].phrase}, a `$project` command"
    else:
        shape = InputShape.DRAFT_PRESS_REFUSED if refused else InputShape.DRAFT_PRESS
        kind = f"{INPUTS['owner-message'].phrase}, a button pressed on a proposal"
    return RunInput(shape, "owner-message", kind, "\n".join([label, *lines]))


def email_batch_input(emails: Sequence[Mapping[str, Any]]) -> RunInput:
    """The daily email review's batch, as the review shows it."""
    return RunInput(InputShape.EMAIL_BATCH, None, "emails brought for review",
                    json.dumps(emails, ensure_ascii=False, indent=2))


def tool_result_input(value: str, text: str) -> RunInput:
    """A tool result inside the run; `value` is its vocabulary word."""
    if value not in INPUTS:
        raise ValueError(f"{value!r} is not an input")
    return RunInput(InputShape.TOOL_RESULT, value, INPUTS[value].phrase, text)


def learning_task_input(lines: Sequence[str]) -> RunInput:
    """The tasks the learning clock woke for: its code-written lines, one per line. The vocabulary has no word for it,
    so the cut admits only moments not restricted to an input list."""
    return RunInput(InputShape.LEARNING_TASK, None, "the learning clock's task", "\n".join(lines))


def run_start_inputs(*, owner_text: str, owner_turn: bool, context: Mapping[str, Any]) -> tuple[RunInput, ...]:
    """The pieces a run begins with, in this order: on the owner's turn his text (when not blank), then each inbox
    item the turn shows (`items_from_context(context)[:SHOW_MAX]`, the cut Smart applies) as relayed words or a
    sender's note by `item.whose`; then the email batch when the context carries `email_for_triage` (the key Smart reads). The batch is
    derived from that key, not declared again, because it already rides the run context to every specialist."""
    pieces: list[RunInput] = []
    if owner_turn:
        if owner_text.strip():
            pieces.append(owner_text_input(owner_text))
        for item in items_from_context(context)[:SHOW_MAX]:
            pieces.append(relayed_input(item) if item.whose is InboxWhose.OWNER_WORDS else sender_note_input(item))
    emails = context.get(EMAIL_FOR_TRIAGE_KEY)
    if isinstance(emails, list) and emails:
        pieces.append(email_batch_input(emails))
    return tuple(pieces)


def outside_item_count(*, owner_turn: bool, context: Mapping[str, Any]) -> int:
    """How many separate items from outside the conversation the run takes in at its start, by the cut
    `run_start_inputs` applies: on the owner's turn the inbox items the turn shows (at most `SHOW_MAX`), plus each email
    of the `email_for_triage` batch. The owner's own message and tool results are no outside items."""
    shown = len(items_from_context(context)[:SHOW_MAX]) if owner_turn else 0
    emails = context.get(EMAIL_FOR_TRIAGE_KEY)
    return shown + (len(emails) if isinstance(emails, list) else 0)
