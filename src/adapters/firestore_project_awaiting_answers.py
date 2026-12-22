"""Firestore `ProjectAwaitingAnswersPort` (the bot's short-term memory of what it asked and awaits).

Layout: one document per entry, `{prefix}projects/{user_id}:{slug}/project_awaiting_answers/{A<n>}`, a subcollection of the
project record (`project_record_id`), beside the inbox. The counter is `.../project_awaiting_answers_meta/ids` (`{"next": n}`,
the number the next entry gets), kept apart so the entry queries never see it. The project record itself is never read
here, so these writes never contend with turn appends.

The names are distinctive on purpose: a TTL policy is set on a collection-group name and covers every collection of that
name (`src/adapters/CLAUDE.md`, the `draft_files` trap). There is no TTL and no `purge_after`: the list is small and the
export reads it whole.

Dates are stored as ISO strings and instants as timestamps. Queries are single-field equalities on `state` inside one
project's subcollection (no composite index). `record` and `close` are transactions; the client handed in carries
`database=`.
"""
from datetime import date, datetime
from typing import Any, Dict, List, Optional

from google.cloud.firestore import FieldFilter

from ..domain.project import project_record_id
from ..domain.project_awaiting_answers import (
    MAX_OPEN_ENTRIES,
    AskDraft,
    AskEntry,
    AskState,
    AskVerdict,
    entry_id,
)
from ..ports.project_awaiting_answers_port import ProjectAwaitingAnswersPort
from ..utils.logger import logger
from ..utils.firestore_transaction import run_transaction

AWAITING_ANSWERS_SUBCOLLECTION = "project_awaiting_answers"
AWAITING_ANSWERS_META_SUBCOLLECTION = "project_awaiting_answers_meta"
_META_DOC = "ids"
_INSTANTS = ("created_at", "closed_at")


def _doc(entry: AskEntry) -> Dict[str, Any]:
    """The stored form: JSON values (dates as ISO strings), the instants kept as timestamps."""
    data = entry.model_dump(mode="json")
    for name in _INSTANTS:
        data[name] = getattr(entry, name)
    return data


def _entry(data: Optional[Dict[str, Any]]) -> AskEntry:
    return AskEntry(**(data or {}))


class FirestoreProjectAwaitingAnswers(ProjectAwaitingAnswersPort):
    """See the module docstring. `collection` is the projects collection (`EnvironmentConfig.projects_collection`)."""

    def __init__(self, db_client: Any, collection: str) -> None:
        self._db = db_client
        self._collection = collection

    def _record(self, user_id: str, slug: str) -> Any:
        return self._db.collection(self._collection).document(project_record_id(user_id, slug))

    def _entries(self, user_id: str, slug: str) -> Any:
        return self._record(user_id, slug).collection(AWAITING_ANSWERS_SUBCOLLECTION)

    def _meta(self, user_id: str, slug: str) -> Any:
        return self._record(user_id, slug).collection(AWAITING_ANSWERS_META_SUBCOLLECTION).document(_META_DOC)

    def _open_query(self, user_id: str, slug: str) -> Any:
        return self._entries(user_id, slug).where(filter=FieldFilter("state", "==", AskState.OPEN.value))

    async def record(self, user_id: str, slug: str, draft: AskDraft, since: date, now: datetime) -> Optional[AskEntry]:
        meta = self._meta(user_id, slug)
        query = self._open_query(user_id, slug)
        entries = self._entries(user_id, slug)

        async def _record(transaction: Any) -> Optional[AskEntry]:
            snap = await meta.get(transaction=transaction)
            number = int((snap.to_dict() or {}).get("next", 1)) if snap.exists else 1
            open_now = len(await query.get(transaction=transaction))
            if open_now >= MAX_OPEN_ENTRIES:
                return None
            entry = AskEntry(user_id=user_id, slug=slug, entry_id=entry_id(number), number=number, asked=draft.asked,
                             question=draft.question, why=draft.why, since=since, check_on=draft.check_on,
                             created_at=now)
            transaction.set(entries.document(entry.entry_id), _doc(entry))
            transaction.set(meta, {"next": number + 1})
            return entry

        result: Optional[AskEntry] = await run_transaction(self._db, _record, what="awaiting answers record")
        if result is None:
            logger.info("[ProjectAwaitingAnswers] %s:%s record refused: %d open entries", user_id[:8], slug, MAX_OPEN_ENTRIES)
        else:
            logger.info("[ProjectAwaitingAnswers] %s:%s recorded %s (%s)", user_id[:8], slug, result.entry_id,
                        result.asked.value)
        return result

    async def set_reminder(self, user_id: str, slug: str, entry_id: str, note_id: str) -> bool:
        ref = self._entries(user_id, slug).document(entry_id)

        async def _set(transaction: Any) -> bool:
            snap = await ref.get(transaction=transaction)
            if not snap.exists or _entry(snap.to_dict()).state is not AskState.OPEN:
                return False
            transaction.update(ref, {"reminder_note_id": note_id})
            return True

        done: bool = await run_transaction(self._db, _set, what="awaiting answers set reminder")
        return done

    async def list_open(self, user_id: str, slug: str) -> List[AskEntry]:
        found = [_entry(snap.to_dict()) for snap in await self._open_query(user_id, slug).get()]
        return sorted(found, key=lambda e: e.number)

    async def list_all(self, user_id: str, slug: str) -> List[AskEntry]:
        found = [_entry(snap.to_dict()) for snap in await self._entries(user_id, slug).get()]
        return sorted(found, key=lambda e: e.number)

    async def close(self, user_id: str, slug: str, verdict: AskVerdict, fold_id: str,
                    now: datetime) -> Optional[AskEntry]:
        ref = self._entries(user_id, slug).document(verdict.entry_id)

        async def _close(transaction: Any) -> Optional[AskEntry]:
            snap = await ref.get(transaction=transaction)
            if not snap.exists:
                return None
            entry = _entry(snap.to_dict())
            if entry.state is not AskState.OPEN:
                return entry if entry.closed_by_fold == fold_id else None   # this fold's own close, re-applied
            closed = entry.model_copy(update={"state": AskState.CLOSED, "outcome": verdict.outcome,
                                              "note": verdict.note, "closed_at": now, "closed_by_fold": fold_id})
            transaction.set(ref, _doc(closed))
            return closed

        result: Optional[AskEntry] = await run_transaction(self._db, _close, what="awaiting answers close")
        logger.info("[ProjectAwaitingAnswers] %s:%s close %s: %s", user_id[:8], slug, verdict.entry_id,
                    result.outcome.value if result and result.outcome else "nothing closed")
        return result
