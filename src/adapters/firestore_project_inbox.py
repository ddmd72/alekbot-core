"""Firestore `ProjectInboxPort` (docs/10_rfcs/PROJECT_INBOX_RFC.md §4.3).

Layout: one document per item, `{prefix}projects/{user_id}:{slug}/project_inbox/{item_id}`, a subcollection of the
project record beside `usage/summary`, so the prefix and the tenant come with the record and one tree holds a project's
data. Its own class beside `FirestoreProjectStore` (not methods of it): the port is narrow, and the record id is the
shared `project_record_id`. The fields are `InboxItem`'s, the enums by value, the instants as timestamps (the TTL policy
on the `project_inbox` collection group reads `purge_after`, set only once an item leaves `new`).

Why `project_inbox` and not `inbox`: a TTL policy is set on a collection-group name and covers every collection of that
name in the database, whatever its parent (`src/adapters/CLAUDE.md`, the `draft_files` trap); a distinctive name keeps
a later `inbox` of something else out of the policy.

Queries are single-field equalities on `state` within one project's subcollection (no composite index); the few open
items are ordered in code. Every state change is a transaction that reads the items it changes, so two turns holding
or taking at once conflict and the loser re-runs on what the winner wrote. Item documents are small: each write sets
the whole item.
"""
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence

from google.api_core.exceptions import AlreadyExists
from google.cloud import firestore
from google.cloud.firestore import FieldFilter

from ..domain.project import project_record_id
from ..domain.project_inbox import (
    InboxDropReason,
    InboxItem,
    InboxState,
    dropped,
    held,
    holdable,
    in_order,
    released,
    taken,
)
from ..ports.project_inbox_port import ProjectInboxPort
from ..utils.logger import logger

INBOX_SUBCOLLECTION = "project_inbox"
_INSTANTS = ("created_at", "held_at", "taken_at", "dropped_at", "purge_after")


def _doc(item: InboxItem) -> Dict[str, Any]:
    """The stored form: JSON values, with the instants kept as timestamps (the TTL policy needs `purge_after` as one)."""
    data = item.model_dump(mode="json")
    for name in _INSTANTS:
        data[name] = getattr(item, name)
    return data


def _item(data: Optional[Dict[str, Any]]) -> InboxItem:
    return InboxItem(**(data or {}))


class FirestoreProjectInbox(ProjectInboxPort):
    """See the module docstring. `collection` is the projects collection (`EnvironmentConfig.projects_collection`)."""

    def __init__(self, db_client: Any, collection: str) -> None:
        self._db = db_client
        self._collection = collection

    def _items(self, user_id: str, slug: str) -> Any:
        return (self._db.collection(self._collection).document(project_record_id(user_id, slug))
                .collection(INBOX_SUBCOLLECTION))

    def _open_query(self, user_id: str, slug: str) -> Any:
        return self._items(user_id, slug).where(filter=FieldFilter("state", "==", InboxState.NEW.value))

    async def put(self, item: InboxItem) -> InboxItem:
        ref = self._items(item.user_id, item.slug).document(item.item_id)
        try:
            await ref.create(_doc(item))
        except AlreadyExists:
            snap = await ref.get()
            logger.info("[ProjectInbox] %s:%s item %s already stored", item.user_id[:8], item.slug, item.label)
            return _item(snap.to_dict())
        logger.info("[ProjectInbox] %s:%s item %s stored (%s, %s)", item.user_id[:8], item.slug, item.label,
                    item.source.kind.value, item.whose.value)
        return item

    async def hold_open(self, user_id: str, slug: str, turn_id: str, now: datetime) -> List[InboxItem]:
        query = self._open_query(user_id, slug)

        @firestore.async_transactional
        async def _hold(transaction: Any) -> List[InboxItem]:
            found: List[InboxItem] = []
            for snap in await query.get(transaction=transaction):
                item = _item(snap.to_dict())
                if not holdable(item, turn_id, now):
                    continue
                mine = held(item, turn_id, now)
                transaction.set(snap.reference, _doc(mine))
                found.append(mine)
            return found

        result: List[InboxItem] = await _hold(self._db.transaction())
        if result:
            logger.info("[ProjectInbox] %s:%s %d item(s) held for a turn", user_id[:8], slug, len(result))
        return in_order(result)

    async def take(self, user_id: str, slug: str, turn_id: str, item_ids: Sequence[str], seq: int,
                   generation: Optional[int], now: datetime) -> List[str]:
        query = self._open_query(user_id, slug)
        wanted = set(item_ids)

        @firestore.async_transactional
        async def _take(transaction: Any) -> List[str]:
            moved: List[str] = []
            for snap in await query.get(transaction=transaction):
                item = _item(snap.to_dict())
                if item.held_by != turn_id:
                    continue
                if item.item_id in wanted:
                    transaction.set(snap.reference, _doc(taken(item, seq, generation, now)))
                    moved.append(item.item_id)
                else:
                    transaction.set(snap.reference, _doc(released(item)))
            return moved

        result: List[str] = await _take(self._db.transaction())
        logger.info("[ProjectInbox] %s:%s %d item(s) taken by turn %d", user_id[:8], slug, len(result), seq)
        return sorted(result)

    async def drop(self, user_id: str, slug: str, item_id: str, reason: InboxDropReason, now: datetime) -> bool:
        ref = self._items(user_id, slug).document(item_id)

        @firestore.async_transactional
        async def _drop(transaction: Any) -> bool:
            snap = await ref.get(transaction=transaction)
            if not snap.exists:
                return False
            item = _item(snap.to_dict())
            if item.state is not InboxState.NEW:
                return False
            transaction.set(ref, _doc(dropped(item, reason, now)))
            return True

        done: bool = await _drop(self._db.transaction())
        logger.info("[ProjectInbox] %s:%s drop %s (%s): %s", user_id[:8], slug, item_id[:8], reason.value, done)
        return done

    async def drop_all(self, user_id: str, slug: str, reason: InboxDropReason, now: datetime) -> int:
        query = self._open_query(user_id, slug)

        @firestore.async_transactional
        async def _drop_all(transaction: Any) -> int:
            count = 0
            for snap in await query.get(transaction=transaction):
                transaction.set(snap.reference, _doc(dropped(_item(snap.to_dict()), reason, now)))
                count += 1
            return count

        count: int = await _drop_all(self._db.transaction())
        logger.info("[ProjectInbox] %s:%s %d item(s) dropped (%s)", user_id[:8], slug, count, reason.value)
        return count

    async def open_count(self, user_id: str, slug: str) -> int:
        return len(await self._open_query(user_id, slug).get())

    async def list_open(self, user_id: str, slug: str) -> List[InboxItem]:
        return in_order([_item(snap.to_dict()) for snap in await self._open_query(user_id, slug).get()])
