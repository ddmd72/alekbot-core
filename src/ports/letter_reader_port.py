from abc import ABC, abstractmethod
from typing import Sequence, Tuple

from ..domain.inbox_secretary import LetterPart, LetterReading
from ..domain.native_format import NativeFormat


class LetterReaderPort(ABC):
    """The owner inbox secretary's model reading of one letter (decisions/inbox_secretary.md): one tool-less call per
    letter, its answer free Markdown. A port because services cannot build agents: composition implements it over the
    secretary agent (`InboxSecretaryRunner`), and the service's tests script it.

    Neither method raises for the model's sake: every failure is an answer (`LetterReading.refused` for this letter,
    `LetterReading.unavailable` when the model cannot be used now)."""

    @abstractmethod
    async def native_formats(self, user_id: str) -> Tuple[NativeFormat, ...]:
        """The file formats the user's secretary model reads natively (`LLMPort.native_formats`), which the service
        opens the letter's files for; empty: text only. Raises when the user's model cannot be resolved."""

    @abstractmethod
    async def read(self, user_id: str, account_id: str, *, profile: str, parts: Sequence[LetterPart], notes: str,
                   deadline_at: float) -> LetterReading:
        """Read one letter: `parts` (its text and files, text already marked as outside content) and `notes` (the
        code-written facts: received time, sender, refs, identity notes) under the box's prompt `profile`, billed to
        `account_id`, within `deadline_at` (epoch seconds)."""
