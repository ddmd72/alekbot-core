"""A message that asks the owner to tick some of a few rows and confirm, independent of any platform.

Waived on purpose (one concept): `SelectionRow` and `InteractiveSelection` are the picker of the owner inbox's `$inbox`
(VOICE_NOTES_RFC §9.7): the rows, how the owner ticks them (checkboxes with a confirm button, or a reply with the rows'
numbers) and the one rule that turns a reply into rows (`numbers_in_reply`, shared with the inbox digest).

How the rows, the confirm button and the hint are laid out is each platform adapter's business; the numbers and the reply
rule live here and nowhere else.
"""
import re
from typing import List, Optional, Tuple

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from .chat_text import unwrapped
from .interactive_binding import InteractiveBinding

# Slack's limit for the options of a checkboxes element (docs.slack.dev reference/block-kit/block-elements/checkboxes-element).
MAX_ROWS = 10
_SEPARATORS = re.compile(r"[\s,]+")


def numbers_in_reply(text: str, count: int) -> Optional[Tuple[int, ...]]:
    """The numbers a reply picks, or None when it is anything else.

    After `unwrapped` and one trailing full stop (the `InteractiveMessage.option_for_reply` punctuation rule), the whole
    text is one or more integers separated by spaces and/or commas, each in 1..`count`. They come back deduplicated, in the
    order first seen."""
    reply = unwrapped(text)
    if reply.endswith("."):
        reply = reply[:-1].rstrip()
    tokens = [token for token in _SEPARATORS.split(reply) if token]
    if not tokens:
        return None
    numbers: List[int] = []
    for token in tokens:
        if not (token.isascii() and token.isdigit()):
            return None
        number = int(token)
        if not 1 <= number <= count:
            return None
        if number not in numbers:
            numbers.append(number)
    return tuple(numbers)


class SelectionRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    label: str

    @field_validator("id", "label")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("a row has an id and a label")
        return value


class InteractiveSelection(BaseModel):
    """What is asked (`prompt`), the rows (1..`MAX_ROWS`, unique ids), the confirm button's label, the binding that routes
    the answer, `reply_hint` (how to answer without controls) and `all_word` (the word that picks every row)."""

    model_config = ConfigDict(frozen=True)

    prompt: str
    rows: Tuple[SelectionRow, ...]
    confirm_label: str
    binding: InteractiveBinding
    reply_hint: str = ""
    all_word: str = ""

    @model_validator(mode="after")
    def _rows_are_a_short_distinct_list(self) -> "InteractiveSelection":
        if not 1 <= len(self.rows) <= MAX_ROWS:
            raise ValueError(f"a selection offers 1-{MAX_ROWS} rows")
        ids = [row.id for row in self.rows]
        if len(set(ids)) != len(ids):
            raise ValueError("row ids must be unique")
        return self

    def numbered_rows(self) -> Tuple[Tuple[int, SelectionRow], ...]:
        """The rows with their numbers, 1 up, in order: the one numbering, shared by whatever shows it and
        `rows_for_reply`."""
        return tuple(enumerate(self.rows, start=1))

    def rows_for_reply(self, text: str) -> Optional[Tuple[str, ...]]:
        """The ids of the rows a reply picks: its numbers (`numbers_in_reply`), or every row when the whole text is the
        `all_word` in any case; None otherwise."""
        if self.all_word and unwrapped(text).rstrip(".").strip().lower() == self.all_word.lower():
            return tuple(row.id for row in self.rows)
        numbers = numbers_in_reply(text, len(self.rows))
        if numbers is None:
            return None
        return tuple(self.rows[number - 1].id for number in numbers)
