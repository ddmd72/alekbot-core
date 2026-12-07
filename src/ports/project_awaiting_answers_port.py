"""Port: a project's awaiting-answers list (the bot's short-term memory of what it asked and awaits; `domain/project_awaiting_answers.py`).
Narrow on purpose, beside `ProjectStorePort` as `ProjectInboxPort` is. Every method is scoped to (`user_id`, `slug`)."""
from abc import ABC, abstractmethod
from datetime import date, datetime
from typing import List, Optional

from ..domain.project_awaiting_answers import AskDraft, AskEntry, AskVerdict


class ProjectAwaitingAnswersPort(ABC):
    @abstractmethod
    async def record(self, user_id: str, slug: str, draft: AskDraft, since: date, now: datetime) -> Optional[AskEntry]:
        """In one transaction: read the counter and the open entries; at `MAX_OPEN_ENTRIES` return None and write
        nothing; else number = counter + 1, create the entry and set the counter to that number. A number is never
        reused."""

    @abstractmethod
    async def set_reminder(self, user_id: str, slug: str, entry_id: str, note_id: str) -> bool:
        """Store the check reminder's note id on the entry. False when the entry is not there or not open."""

    @abstractmethod
    async def list_open(self, user_id: str, slug: str) -> List[AskEntry]:
        """The open entries, by number."""

    @abstractmethod
    async def list_all(self, user_id: str, slug: str) -> List[AskEntry]:
        """Every entry, open and closed, by number (the user data export)."""

    @abstractmethod
    async def close(self, user_id: str, slug: str, verdict: AskVerdict, fold_id: str,
                    now: datetime) -> Optional[AskEntry]:
        """In one transaction: the entry, while open, becomes closed with the verdict's outcome and note and is
        returned. None when it is not there or was closed by another fold. An entry this same fold (`fold_id`) already closed is returned as it stands, so a re-applied fold can finish what a partial apply left (deleting the check reminder)."""
