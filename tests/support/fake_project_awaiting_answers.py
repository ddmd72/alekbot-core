"""In-memory `ProjectAwaitingAnswersPort` with the semantics of the Firestore store (numbers never reused, the open cap, idempotent
close), for the service's and the fold's tests."""
from datetime import date, datetime
from typing import Dict, List, Optional, Tuple

from src.domain.project_awaiting_answers import (
    MAX_OPEN_ENTRIES,
    AskDraft,
    AskEntry,
    AskState,
    AskVerdict,
    entry_id,
)
from src.ports.project_awaiting_answers_port import ProjectAwaitingAnswersPort


class FakeProjectAwaitingAnswers(ProjectAwaitingAnswersPort):
    def __init__(self) -> None:
        self.entries: Dict[Tuple[str, str], Dict[str, AskEntry]] = {}
        self.counters: Dict[Tuple[str, str], int] = {}

    def _of(self, user_id: str, slug: str) -> Dict[str, AskEntry]:
        return self.entries.setdefault((user_id, slug), {})

    async def record(self, user_id: str, slug: str, draft: AskDraft, since: date, now: datetime) -> Optional[AskEntry]:
        mine = self._of(user_id, slug)
        if sum(1 for e in mine.values() if e.state is AskState.OPEN) >= MAX_OPEN_ENTRIES:
            return None
        number = self.counters.get((user_id, slug), 0) + 1
        self.counters[(user_id, slug)] = number
        entry = AskEntry(user_id=user_id, slug=slug, entry_id=entry_id(number), number=number, asked=draft.asked,
                         question=draft.question, why=draft.why, since=since, check_on=draft.check_on, created_at=now)
        mine[entry.entry_id] = entry
        return entry

    async def set_reminder(self, user_id: str, slug: str, entry_id: str, note_id: str) -> bool:
        entry = self._of(user_id, slug).get(entry_id)
        if entry is None or entry.state is not AskState.OPEN:
            return False
        self._of(user_id, slug)[entry_id] = entry.model_copy(update={"reminder_note_id": note_id})
        return True

    async def list_open(self, user_id: str, slug: str) -> List[AskEntry]:
        return sorted((e for e in self._of(user_id, slug).values() if e.state is AskState.OPEN),
                      key=lambda e: e.number)

    async def list_all(self, user_id: str, slug: str) -> List[AskEntry]:
        return sorted(self._of(user_id, slug).values(), key=lambda e: e.number)

    async def close(self, user_id: str, slug: str, verdict: AskVerdict, fold_id: str,
                    now: datetime) -> Optional[AskEntry]:
        entry = self._of(user_id, slug).get(verdict.entry_id)
        if entry is None:
            return None
        if entry.state is not AskState.OPEN:
            return entry if entry.closed_by_fold == fold_id else None
        closed = entry.model_copy(update={"state": AskState.CLOSED, "outcome": verdict.outcome, "note": verdict.note,
                                          "closed_at": now, "closed_by_fold": fold_id})
        self._of(user_id, slug)[verdict.entry_id] = closed
        return closed
