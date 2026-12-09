"""The project's awaiting-answers list, as the run sees it: the `awaiting_answers` tool records an entry (and, with a check day, sets a project
reminder naming it), the fold's step settles entries by content. Smart is the only writer; the bot never closes an
entry. The list is the bot's short-term memory of what it started and waits on, never a project record.

Public interface:
    ProjectAwaitingAnswersService.record(user_id, slug, args, zone) -> str      # the tool result line
    ProjectAwaitingAnswersService.list_open(user_id, slug) -> List[AskEntry]
    ProjectAwaitingAnswersService.settle(user_id, slug, verdicts, *, fold_id, close_rest) -> List[AskEntry]
"""
from datetime import datetime, timezone
from typing import Any, Callable, List, Mapping, Optional, Sequence

from ..domain.agent_note import NoteCreate
from ..domain.project_awaiting_answers import (
    AskDraft,
    AskEntry,
    AskOutcome,
    AskVerdict,
    draft_from_args,
    local_today,
    reminder_due,
)
from ..domain.project_awaiting_answers_texts import (
    CHECK_REASON_NOTE_LIMIT,
    CHECK_REASON_NOTE_STORE,
    REASON_LOG_FULL,
    REASON_NOT_WRITTEN,
    check_not_set,
    recorded_result,
    refused,
    reminder_instruction,
    reminder_text,
)
from ..ports.agent_note_port import AgentNotePort
from ..ports.project_awaiting_answers_port import ProjectAwaitingAnswersPort
from ..utils.logger import logger

PROJECT_CLOSED_NOTE = "the project was closed"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ProjectAwaitingAnswersService:
    def __init__(self, *, store: ProjectAwaitingAnswersPort, notes: AgentNotePort,
                 clock: Callable[[], datetime] = _utcnow) -> None:
        self._store = store
        self._notes = notes
        self._clock = clock

    async def record(self, user_id: str, slug: str, args: Mapping[str, Any], zone: str) -> str:
        now = self._clock()
        today = local_today(now, zone)
        draft = draft_from_args(args, today)
        if not isinstance(draft, AskDraft):
            return refused(draft)
        try:
            entry = await self._store.record(user_id, slug, draft, today, now)
        except Exception as e:
            logger.error("[ProjectAwaitingAnswers] %s:%s not recorded: %s: %s", user_id[:8], slug, type(e).__name__, e)
            return refused(REASON_NOT_WRITTEN)
        if entry is None:
            return refused(REASON_LOG_FULL)
        reason = await self._set_check(user_id, slug, entry, zone) if entry.check_on is not None else None
        result = recorded_result(entry, check_set=reason is None)
        if entry.check_on is not None and reason:
            result += check_not_set(entry.check_on, reason)
        logger.info("[ProjectAwaitingAnswers] %s:%s recorded %s asked=%s check=%s", user_id[:8], slug, entry.entry_id,
                    entry.asked.value, entry.check_on.isoformat() if entry.check_on else "-")
        return result

    async def _set_check(self, user_id: str, slug: str, entry: AskEntry, zone: str) -> Optional[str]:
        """Creates the entry's check reminder and links it; the reason it could not be set, else None."""
        if entry.check_on is None:
            raise ValueError("an entry without a check date has no check to set")
        try:
            note = await self._notes.create_note(NoteCreate(
                user_id=user_id, text=reminder_text(entry), instruction=reminder_instruction(entry),
                due=reminder_due(entry.check_on, zone), project_slug=slug))
        except ValueError:
            return CHECK_REASON_NOTE_LIMIT
        except Exception as e:
            logger.error("[ProjectAwaitingAnswers] %s:%s check of %s not created: %s: %s", user_id[:8], slug, entry.entry_id,
                         type(e).__name__, e)
            return CHECK_REASON_NOTE_STORE
        try:
            linked = await self._store.set_reminder(user_id, slug, entry.entry_id, note.note_id)
        except Exception as e:
            logger.error("[ProjectAwaitingAnswers] %s:%s check of %s not linked: %s: %s", user_id[:8], slug, entry.entry_id,
                         type(e).__name__, e)
            linked = False
        if not linked:
            await self._delete_note(user_id, note.note_id)
            return CHECK_REASON_NOTE_STORE
        return None

    async def _delete_note(self, user_id: str, note_id: str) -> None:
        try:
            await self._notes.delete_note(note_id, user_id)
        except Exception as e:  # a check that fires later is harmless; the sweep goes on
            logger.error("[ProjectAwaitingAnswers] check note %s not deleted: %s: %s", note_id, type(e).__name__, e)

    async def list_open(self, user_id: str, slug: str) -> List[AskEntry]:
        return await self._store.list_open(user_id, slug)

    async def settle(self, user_id: str, slug: str, verdicts: Sequence[AskVerdict], *, fold_id: str,
                     close_rest: bool) -> List[AskEntry]:
        """The fold's step: closes the entries its verdicts name (and, on a closing fold, every entry left open) and
        deletes their check reminders. Idempotent: a re-applied close changes nothing. Store errors propagate."""
        now = self._clock()
        closed: List[AskEntry] = []
        for verdict in verdicts:
            entry = await self._store.close(user_id, slug, verdict, fold_id, now)
            if entry is None:
                logger.info("[ProjectAwaitingAnswers] %s:%s %s already closed or unknown; skipped", user_id[:8], slug,
                            verdict.entry_id)
                continue
            closed.append(entry)
        if close_rest:
            for entry in await self._store.list_open(user_id, slug):
                rest = AskVerdict(entry.entry_id, AskOutcome.NOT_NEEDED, PROJECT_CLOSED_NOTE)
                done = await self._store.close(user_id, slug, rest, fold_id, now)
                if done is not None:
                    closed.append(done)
        for entry in closed:
            if entry.reminder_note_id:
                await self._delete_note(user_id, entry.reminder_note_id)
        logger.info("[ProjectAwaitingAnswers] %s:%s settled fold=%s verdicts=%d closed=%d close_rest=%s", user_id[:8], slug,
                    fold_id, len(verdicts), len(closed), close_rest)
        return closed
