"""
FirestoreOwnerInboxRepository — the owner inbox on Firestore (VOICE_NOTES_RFC §9.2, §9.5, §7.3, §15).

`{prefix}owner_inbox/{item_id}`: an `OwnerInboxItem` (the id derived from user, type and source id, `item_id_for`), its
JSON form with the top-level instants kept as timestamps. `{prefix}owner_inbox_tombstones/{item_id}`: the id of a purged
item with its user, type, source id and body hash, until `received_at` + ID_KEEP (`purge_after`).
`{prefix}owner_inbox_schedules/{user_id}:{type_id}`: an `InboxScheduleState`, its `last_result` a map
`{finished_at, handed, not_read, left}`; a document written before the run display's fields reads them as None.

No TTL policy on any of the three: a purge must leave the tombstone in the same step, so the tick deletes in code
(`purge`), and nothing is named `expires_at`.

Every item change is a transaction that reads the item and writes it only while it is still in the state it entered at
the instant the change was computed from (`state`, `state_at`); an aborted commit re-runs the body on what the retry
reads (the client's retries), so of two writers racing on one item the second sees the first's result. The run lock, the
run's end (`last_run_at`, `failed_runs`, `last_result`), the run request (`requested_at`) and the schedule's creation are
transactions on the schedule document; the run's progress is a plain update. A
document that no longer reads as an item is skipped (logged) by a list and left alone by a write. Logs carry ids and
counts, never a payload.

Phase-1 documents (VOICE_NOTES_RFC §16) may still carry the proposal layer's fields (`revision`, `proposal`,
`proposed_at`, `corrections`, `decision`): they are dropped on read (`_LEGACY_FIELDS`), so a phase-1 item that is
`done` or `discarded` still lists until it is purged. An item in a state phase 2 removed (`proposed`, `accepted`,
`deferred`) does not read: the cut-over script moves those to `pending`.

Queries: the lists `(user_id, state in, received_at)` and `(user_id, type_id, state in, received_at)` and the backstop
`(state, state_at)` use the composites of `config/firestore.indexes.json`; the purges (one range on `purge_after`) use
single-field indexes.
"""
from datetime import datetime
from typing import AbstractSet, Any, Awaitable, Callable, Dict, List, Optional, TypeVar

from google.cloud import firestore
from google.cloud.firestore import FieldFilter

from ..config.environment import EnvironmentConfig
from ..domain.owner_inbox import (
    ID_KEEP,
    InboxRunSummary,
    InboxScheduleState,
    InboxTransition,
    OwnerInboxItem,
    OwnerInboxState,
    ReceiveOutcome,
)
from ..ports.owner_inbox_repository import OwnerInboxRepository
from ..utils.logger import logger

T = TypeVar("T")
_INSTANTS = ("received_at", "occurred_at", "state_at", "purge_after")
_SCHEDULE_FIELDS = ("due_at", "last_run_at", "run_id", "lock_until")
# The Cabinet's run display (absent from a document written before them: read as None).
_RUN_FIELDS = ("requested_at", "run_done", "run_total")
_LEGACY_FIELDS = ("revision", "proposal", "proposed_at", "corrections", "decision")    # phase 1's, dropped on read


def _doc(item: OwnerInboxItem) -> Dict[str, Any]:
    """The stored form: JSON values, with the top-level instants kept as timestamps (range queries need them so)."""
    data = item.model_dump(mode="json")
    for name in _INSTANTS:
        data[name] = getattr(item, name)
    return data


def _schedule_id(user_id: str, type_id: str) -> str:
    return f"{user_id}:{type_id}"


def _summary(data: Any) -> Optional[InboxRunSummary]:
    """The stored `last_result` map; None when absent or not a map."""
    if not isinstance(data, dict):
        return None
    return InboxRunSummary(finished_at=data["finished_at"], handed=int(data.get("handed") or 0),
                           not_read=int(data.get("not_read") or 0), left=int(data.get("left") or 0))


def _schedule(data: Dict[str, Any]) -> InboxScheduleState:
    return InboxScheduleState(
        user_id=data["user_id"], account_id=data["account_id"], type_id=data["type_id"],
        created_at=data["created_at"], failed_runs=int(data.get("failed_runs") or 0),
        skill_seeded_at=data.get("skill_seeded_at"), skill_seed_refusal=data.get("skill_seed_refusal"),
        last_result=_summary(data.get("last_result")),
        **{name: data.get(name) for name in _SCHEDULE_FIELDS + _RUN_FIELDS},
    )


class FirestoreOwnerInboxRepository(OwnerInboxRepository):
    def __init__(self, db_client: Any, env_config: EnvironmentConfig) -> None:
        self._db = db_client
        self._items = db_client.collection(env_config.owner_inbox_collection)
        self._tombstones = db_client.collection(env_config.owner_inbox_tombstone_collection)
        self._schedules = db_client.collection(env_config.owner_inbox_schedule_collection)

    # ------------------------------------------------------------------------------------------------ items

    async def create_if_absent(self, item: OwnerInboxItem) -> ReceiveOutcome:
        item_ref = self._items.document(item.item_id)
        tombstone_ref = self._tombstones.document(item.item_id)

        async def body(transaction: Any) -> ReceiveOutcome:
            known = await item_ref.get(transaction=transaction)
            if not known.exists:
                known = await tombstone_ref.get(transaction=transaction)
            if known.exists:
                same = (known.to_dict() or {}).get("body_hash") == item.body_hash
                return ReceiveOutcome.DUPLICATE if same else ReceiveOutcome.CONFLICT
            transaction.create(item_ref, _doc(item))
            return ReceiveOutcome.CREATED

        return await self._in_transaction(body, f"receipt of item {item.label}")

    async def get(self, item_id: str) -> Optional[OwnerInboxItem]:
        if not item_id:
            return None
        snap = await self._items.document(item_id).get()
        return self._item(snap) if snap.exists else None

    async def list_items(self, user_id: str, states: AbstractSet[OwnerInboxState], type_id: Optional[str] = None,
                         limit: Optional[int] = None) -> List[OwnerInboxItem]:
        if not states:
            return []
        query = self._items.where(filter=FieldFilter("user_id", "==", user_id))
        if type_id is not None:
            query = query.where(filter=FieldFilter("type_id", "==", type_id))
        query = query.where(filter=FieldFilter("state", "in", sorted(s.value for s in states))).order_by("received_at")
        if limit is not None:
            query = query.limit(limit)
        return self._items_of(await query.get())

    async def apply(self, transition: InboxTransition) -> bool:
        ref = self._items.document(transition.item_id)

        async def body(transaction: Any) -> bool:
            snap = await ref.get(transaction=transaction)
            stored = self._item(snap) if snap.exists else None
            if (stored is None or stored.state is not transition.expect_state
                    or stored.state_at != transition.expect_state_at):
                return False
            transaction.set(ref, _doc(transition.item))
            return True

        return await self._in_transaction(body, f"item {transition.item_id[:8]}")

    # ------------------------------------------------------------------------------------------------ the tick's queries

    async def in_state_before(self, state: OwnerInboxState, before: datetime) -> List[OwnerInboxItem]:
        query = (self._items.where(filter=FieldFilter("state", "==", state.value))
                 .where(filter=FieldFilter("state_at", "<", before)))
        return self._items_of(await query.get())

    async def purge(self, now: datetime) -> int:
        purged = 0
        for snap in await self._items.where(filter=FieldFilter("purge_after", "<=", now)).get():
            if await self._purge_item(snap.id, now):
                purged += 1
        for snap in await self._tombstones.where(filter=FieldFilter("purge_after", "<=", now)).get():
            await self._tombstones.document(snap.id).delete()
        if purged:
            logger.info(f"[OwnerInboxStore] purged items={purged}")
        return purged

    async def _purge_item(self, item_id: str, now: datetime) -> bool:
        """Delete one item still past its `purge_after`, leaving its tombstone while its id must be kept."""
        ref = self._items.document(item_id)
        tombstone_ref = self._tombstones.document(item_id)

        async def body(transaction: Any) -> bool:
            snap = await ref.get(transaction=transaction)
            data = (snap.to_dict() or {}) if snap.exists else {}
            purge_after = data.get("purge_after")
            if purge_after is None or purge_after > now:
                return False
            keep_until = data["received_at"] + ID_KEEP
            if keep_until > now:
                transaction.set(tombstone_ref, {
                    "user_id": data["user_id"], "type_id": data["type_id"], "source_id": data["source_id"],
                    "body_hash": data["body_hash"], "received_at": data["received_at"], "purge_after": keep_until})
            transaction.delete(ref)
            return True

        return await self._in_transaction(body, f"purge of item {item_id[:8]}")

    # ------------------------------------------------------------------------------------------------ schedule states

    async def ensure_schedule(self, user_id: str, account_id: str, type_id: str, now: datetime) -> None:
        ref = self._schedules.document(_schedule_id(user_id, type_id))

        async def body(transaction: Any) -> None:
            if (await ref.get(transaction=transaction)).exists:
                return
            transaction.create(ref, {"user_id": user_id, "account_id": account_id, "type_id": type_id,
                                     "created_at": now, "failed_runs": 0, **{name: None for name in _SCHEDULE_FIELDS}})

        await self._in_transaction(body, f"schedule of user {user_id[:8]} type {type_id}")

    async def schedule(self, user_id: str, type_id: str) -> Optional[InboxScheduleState]:
        snap = await self._schedules.document(_schedule_id(user_id, type_id)).get()
        return _schedule(snap.to_dict() or {}) if snap.exists else None

    async def schedules(self) -> List[InboxScheduleState]:
        found: List[InboxScheduleState] = []
        for snap in await self._schedules.get():
            try:
                found.append(_schedule(snap.to_dict() or {}))
            except (KeyError, TypeError) as exc:
                logger.error(f"❌ [OwnerInboxStore] schedule {snap.id[:12]} does not read and is skipped: "
                             f"{type(exc).__name__}")
        return found

    async def set_due(self, user_id: str, type_id: str, due_at: Optional[datetime]) -> None:
        await self._schedules.document(_schedule_id(user_id, type_id)).update({"due_at": due_at})

    async def take_run_lock(self, user_id: str, type_id: str, run_id: str, now: datetime, until: datetime) -> bool:
        ref = self._schedules.document(_schedule_id(user_id, type_id))

        async def body(transaction: Any) -> bool:
            snap = await ref.get(transaction=transaction)
            if not snap.exists:
                return False
            held = (snap.to_dict() or {}).get("lock_until")
            if held is not None and held >= now:
                return False
            transaction.update(ref, {"run_id": run_id, "lock_until": until, **{name: None for name in _RUN_FIELDS}})
            return True

        return await self._in_transaction(body, f"run lock of user {user_id[:8]} type {type_id}")

    async def mark_requested(self, user_id: str, type_id: str, now: datetime) -> None:
        ref = self._schedules.document(_schedule_id(user_id, type_id))

        async def body(transaction: Any) -> None:
            if (await ref.get(transaction=transaction)).exists:
                transaction.update(ref, {"requested_at": now})

        await self._in_transaction(body, f"run request of user {user_id[:8]} type {type_id}")

    async def run_progress(self, user_id: str, type_id: str, done: int, total: int) -> None:
        await self._schedules.document(_schedule_id(user_id, type_id)).update({"run_done": done, "run_total": total})

    async def finish_run(self, user_id: str, type_id: str, run_id: str, now: datetime, ok: bool,
                         result: Optional[InboxRunSummary] = None) -> None:
        ref = self._schedules.document(_schedule_id(user_id, type_id))

        async def body(transaction: Any) -> None:
            snap = await ref.get(transaction=transaction)
            if not snap.exists:
                return
            data = snap.to_dict() or {}
            write: Dict[str, Any] = {}
            if data.get("run_id") == run_id:
                write.update({"run_id": None, "lock_until": None})
            if ok:
                write.update({"last_run_at": now, "failed_runs": 0})
            else:
                write["failed_runs"] = int(data.get("failed_runs") or 0) + 1
            if result is not None:
                write["last_result"] = {"finished_at": result.finished_at, "handed": result.handed,
                                        "not_read": result.not_read, "left": result.left}
            transaction.update(ref, write)

        await self._in_transaction(body, f"run end of user {user_id[:8]} type {type_id}")

    async def mark_skill_seeded(self, user_id: str, type_id: str, now: datetime, refusal: Optional[str] = None) -> bool:
        ref = self._schedules.document(_schedule_id(user_id, type_id))

        async def body(transaction: Any) -> bool:
            snap = await ref.get(transaction=transaction)
            if not snap.exists or (snap.to_dict() or {}).get("skill_seeded_at") is not None:
                return False
            transaction.update(ref, {"skill_seeded_at": now, "skill_seed_refusal": refusal})
            return True

        return await self._in_transaction(body, f"skill seed marker of user {user_id[:8]} type {type_id}")

    # ------------------------------------------------------------------------------------------------ plumbing

    def _items_of(self, snaps: List[Any]) -> List[OwnerInboxItem]:
        return [item for item in (self._item(snap, quiet=False) for snap in snaps) if item is not None]

    @staticmethod
    def _item(snap: Any, quiet: bool = True) -> Optional[OwnerInboxItem]:
        data = {name: value for name, value in (snap.to_dict() or {}).items() if name not in _LEGACY_FIELDS}
        try:
            return OwnerInboxItem.model_validate(data)
        except ValueError as exc:
            if not quiet:
                logger.error(f"❌ [OwnerInboxStore] item {snap.id[:8]} does not read and is skipped: "
                             f"{type(exc).__name__}")
            return None

    async def _in_transaction(self, body: Callable[[Any], Awaitable[T]], what: str) -> T:
        """Run `body` in a fresh transaction; an aborted commit re-runs it (the client's retries), so every decision is
        taken again on what the retry reads. An error after the last attempt is logged and raised."""
        @firestore.async_transactional
        async def run(transaction: Any) -> T:
            return await body(transaction)

        try:
            return await run(self._db.transaction())
        except Exception as exc:
            logger.error(f"❌ [OwnerInboxStore] transaction on {what} failed: {type(exc).__name__}")
            raise
