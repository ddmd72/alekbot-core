"""The confirm button of a command confirmed by code (decision `confirm_command_button.md`).

Some owner actions wait for a code the owner pastes back as a command: `$memory save CODE` (proposed facts), `$skill
save CODE` (a drafted skill), `$drive-notes erase CODE` and `$drive-notes erase-all CODE` (an erase request). On a
platform with buttons (`CONFIRM_BUTTON_PLATFORMS`, Slack) the message that shows the command carries one button too: an
interactive message of the shared mechanism (`InteractiveMessage`) whose prompt is the same command text and whose one
option is the button. A press does exactly what the pasted command does: the click handler hands the command's code to
the same confirmation the typed command calls (`CommandConfirmationPort`), found by the command's family (its first two
words, `("memory", "save")`). The command text stays in the message, so Telegram, a failed button post and the owner
who prefers to paste all keep the command.

The binding (`CONFIRM_COMMAND_KIND`) names whose message it is and which command it confirms: its id is
`<owner's platform user id>:<the command's words without the $, joined by ":">` (`U1:memory:save:ab12`). A binding id
carries no whitespace, so the words are joined by colons; the owner's id carries no colon, so the first colon ends it.
The click handler compares the owner with the clicker before anything is done: another user's press in a shared
channel does nothing and shows nothing. An id the mechanism cannot carry (too long) raises `ValueError` when the message
is built, and the poster then sends the command alone, as plain text.

A family gets the button by registering its confirmation in composition and its label here (`BUTTON_LABELS`).

Public interface:
    CONFIRM_COMMAND_KIND                                  the binding kind of the confirm button
    CONFIRM_BUTTON_PLATFORMS                              where the command message carries the button
    Family                                                a command family: its first two words, without the `$`
    MEMORY_SAVE, SKILL_SAVE, DRIVE_NOTES_ERASE,
    DRIVE_NOTES_ERASE_ALL                                 the families confirmed by code today
    BUTTON_LABELS                                         the label of each family's button
    ConfirmCommand                                        a parsed `$<word> <word> <code>` command
    ConfirmationResult                                    what a confirmation answers: the text, how it is sent, the button
    parse_command(text) -> Optional[ConfirmCommand]       the command of a command text, backticks or not
    binding_id(owner, command) -> str                     the binding id of the owner's command
    parse_binding_id(value) -> Optional[(owner, command)]  the owner and the command back
    confirm_button_message(owner, command, label)         the command message with its button; ValueError if it cannot be built
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Final, FrozenSet, Mapping, Optional, Tuple

from .chat_text import unwrapped
from .interactive_binding import InteractiveBinding
from .interactive_message import InteractiveMessage
from .interactive_option import InteractiveOption
from .ui_messages import UIMessage

CONFIRM_COMMAND_KIND: Final[str] = "confirm_command"
CONFIRM_BUTTON_PLATFORMS: Final[FrozenSet[str]] = frozenset({"slack"})

Family = Tuple[str, str]

MEMORY_SAVE: Final[Family] = ("memory", "save")
SKILL_SAVE: Final[Family] = ("skill", "save")
DRIVE_NOTES_ERASE: Final[Family] = ("drive-notes", "erase")
DRIVE_NOTES_ERASE_ALL: Final[Family] = ("drive-notes", "erase-all")

BUTTON_LABELS: Final[Mapping[Family, UIMessage]] = {
    MEMORY_SAVE: UIMessage.CONFIRM_SAVE_FACTS_BUTTON,
    SKILL_SAVE: UIMessage.CONFIRM_SAVE_SKILL_BUTTON,
    DRIVE_NOTES_ERASE: UIMessage.CONFIRM_ERASE_NOTES_BUTTON,
    DRIVE_NOTES_ERASE_ALL: UIMessage.CONFIRM_ERASE_NOTES_BUTTON,
}

_OPTION_ID = "confirm"
_SEPARATOR = ":"


@dataclass(frozen=True)
class ConfirmCommand:
    """A command confirmed by code: its family and the code."""

    family: Family
    code: str

    @property
    def text(self) -> str:
        """The command as the owner types it: `$memory save ab12`."""
        return f"${self.family[0]} {self.family[1]} {self.code}"

    @property
    def shown(self) -> str:
        """The command as a message shows it, in backticks (the easiest thing to copy and paste back)."""
        return f"`{self.text}`"


@dataclass(frozen=True)
class ConfirmationResult:
    """What a confirmation answers, from the pasted command and the button alike. `text` is the reply (the note under
    the command on a press); `literal` sends it as text the bot did not write (`send_literal`), else as the bot's own
    message. `keep_button` is True only when the same code can still work later (the service was unavailable, an
    unexpected error, a refusal that a later press can pass): the button stays for another try. Done, not found,
    expired and refused for good remove it."""

    text: str
    literal: bool = False
    keep_button: bool = False


def parse_command(text: str) -> Optional[ConfirmCommand]:
    """The command of `text`: `$<word> <word> <code>`, backticks around the whole text allowed; None for anything
    else."""
    words = unwrapped(text or "").split()
    if len(words) != 3 or not words[0].startswith("$") or len(words[0]) < 2:
        return None
    return ConfirmCommand(family=(words[0][1:], words[1]), code=words[2])


def binding_id(owner: str, command: ConfirmCommand) -> str:
    """`<owner>:<word>:<word>:<code>`. Raises ValueError for an owner id that is empty or holds a colon or whitespace
    (the first colon must end it), or a family word that holds a colon (the words must come back as they were)."""
    if not owner or _SEPARATOR in owner or any(ch.isspace() for ch in owner):
        raise ValueError("the owner's platform user id must be one word without a colon")
    if any(_SEPARATOR in word for word in command.family):
        raise ValueError("a command family word must not hold a colon")
    return _SEPARATOR.join((owner, *command.family, command.code))


def parse_binding_id(value: str) -> Optional[Tuple[str, ConfirmCommand]]:
    """The owner and the command a `binding_id` was built from; None for anything else."""
    parts = (value or "").split(_SEPARATOR, 3)
    if len(parts) != 4 or not all(parts):
        return None
    owner, first, second, code = parts
    return owner, ConfirmCommand(family=(first, second), code=code)


def confirm_button_message(owner: str, command: ConfirmCommand, label: str) -> InteractiveMessage:
    """The command message as an interactive message: the prompt is the command as shown, the one option is the button
    (`label`), the binding names the owner and the command. The same message is built on the post side and on the
    click side, so the re-rendered message reads as the posted one. Raises ValueError when the binding or the label
    cannot be carried (the poster then sends the command alone)."""
    return InteractiveMessage(
        prompt=command.shown,
        options=(InteractiveOption(id=_OPTION_ID, label=label),),
        binding=InteractiveBinding(kind=CONFIRM_COMMAND_KIND, id=binding_id(owner, command)),
        min_options=1,
    )
