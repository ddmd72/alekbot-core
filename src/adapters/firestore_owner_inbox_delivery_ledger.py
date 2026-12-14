"""
FirestoreInboxDeliveryLedger — the owner inbox's delivery ledger on Firestore (VOICE_NOTES_RFC §9.6, §14, §15).

`{prefix}owner_inbox_deliveries/{showing_id}`: an `InboxShowing` (a posted digest or picker) in its JSON form with the
instants kept as timestamps, plus two fields the queries use: `message_key` (`platform:channel:message`) for a reply's
lookup and `item_ids` (an array) for the redraw's. `purge_after` is absent while a digest has an open item; a TTL policy
on it deletes the document (the console-created policy: see the TTL registry).

Queries are single-field (`message_key ==`, `item_ids array_contains`): no composite index. Logs carry ids, never a text.
"""
from dataclasses import asdict
from datetime import datetime
from typing import Any, Dict, List, Optional

from google.cloud.firestore import FieldFilter

from ..config.environment import EnvironmentConfig
from ..domain.messaging import MessageRef
from ..domain.owner_inbox_delivery import InboxShowing, ShownEntry, ShownRow
from ..ports.owner_inbox_delivery_ledger import InboxDeliveryLedger
from ..utils.logger import logger


def _message_key(ref: MessageRef) -> str:
    return f"{ref.platform}:{ref.channel_id}:{ref.message_id}"


def _doc(showing: InboxShowing) -> Dict[str, Any]:
    return {
        "showing_id": showing.showing_id, "user_id": showing.user_id, "account_id": showing.account_id,
        "kind": showing.kind.value, "platform": showing.ref.platform, "channel_id": showing.ref.channel_id,
        "message_id": showing.ref.message_id, "message_key": _message_key(showing.ref),
        "shown_at": showing.shown_at, "item_ids": list(showing.item_ids),
        "entries": [asdict(entry) for entry in showing.entries],
        "summary_lines": list(showing.summary_lines), "more_line": showing.more_line,
        "header_count": showing.header_count,
        "rows": [asdict(row) for row in showing.rows], "purge_after": showing.purge_after,
    }


def _showing(data: Dict[str, Any]) -> InboxShowing:
    return InboxShowing(
        showing_id=data["showing_id"], user_id=data["user_id"], account_id=data["account_id"], kind=data["kind"],
        ref=MessageRef(data["platform"], data["channel_id"], data["message_id"]), shown_at=data["shown_at"],
        entries=tuple(ShownEntry(**entry) for entry in data.get("entries", [])),
        summary_lines=tuple(data.get("summary_lines", [])), more_line=data.get("more_line", ""),
        header_count=data.get("header_count", 0),
        rows=tuple(ShownRow(**row) for row in data.get("rows", [])), purge_after=data.get("purge_after"),
    )


class FirestoreInboxDeliveryLedger(InboxDeliveryLedger):
    def __init__(self, db_client: Any, env_config: EnvironmentConfig) -> None:
        self._docs = db_client.collection(env_config.owner_inbox_delivery_collection)

    async def record(self, showing: InboxShowing) -> None:
        await self._docs.document(showing.showing_id).set(_doc(showing))

    async def get(self, showing_id: str) -> Optional[InboxShowing]:
        if not showing_id:
            return None
        snap = await self._docs.document(showing_id).get()
        return self._read(snap)

    async def by_message(self, user_id: str, ref: MessageRef) -> Optional[InboxShowing]:
        snaps = await self._docs.where(filter=FieldFilter("message_key", "==", _message_key(ref))).get()
        for snap in snaps:
            showing = self._read(snap)
            if showing is not None and showing.user_id == user_id:
                return showing
        return None

    async def showing_item(self, item_id: str) -> List[InboxShowing]:
        snaps = await self._docs.where(filter=FieldFilter("item_ids", "array_contains", item_id)).get()
        return [showing for snap in snaps if (showing := self._read(snap)) is not None]

    async def set_purge_after(self, showing_id: str, at: datetime) -> None:
        ref = self._docs.document(showing_id)
        if (await ref.get()).exists:
            await ref.update({"purge_after": at})

    @staticmethod
    def _read(snap: Any) -> Optional[InboxShowing]:
        if not snap.exists:
            return None
        try:
            return _showing(snap.to_dict() or {})
        except (KeyError, TypeError, ValueError) as exc:
            logger.error(f"❌ [OwnerInboxLedger] id={snap.id[:8]} a showing does not read: {type(exc).__name__}")
            return None
