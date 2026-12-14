"""
FirestoreInboxDeliveryLedger — the owner inbox's delivery ledger on Firestore (VOICE_NOTES_RFC §9.7, §14, §15).

`{prefix}owner_inbox_deliveries/{showing_id}`: a posted `$inbox` picker (`InboxShowing`) in its JSON form with the
instants kept as timestamps, plus `kind` (`picker`) and `message_key` (`platform:channel:message`) for a reply's lookup.
A TTL policy on `purge_after` deletes the document (the console-created policy: see the TTL registry). A phase-1 digest
record (`kind` `digest`) is not a picker: it reads as none, until its own `purge_after` deletes it.

Queries are single-field (`message_key ==`): no composite index. Logs carry ids, never a text.
"""
from dataclasses import asdict
from typing import Any, Dict, Optional

from google.cloud.firestore import FieldFilter

from ..config.environment import EnvironmentConfig
from ..domain.messaging import MessageRef
from ..domain.owner_inbox_delivery import InboxShowing, ShownRow
from ..ports.owner_inbox_delivery_ledger import InboxDeliveryLedger
from ..utils.logger import logger

_PICKER = "picker"


def _message_key(ref: MessageRef) -> str:
    return f"{ref.platform}:{ref.channel_id}:{ref.message_id}"


def _doc(showing: InboxShowing) -> Dict[str, Any]:
    return {
        "showing_id": showing.showing_id, "user_id": showing.user_id, "account_id": showing.account_id,
        "kind": _PICKER, "platform": showing.ref.platform, "channel_id": showing.ref.channel_id,
        "message_id": showing.ref.message_id, "message_key": _message_key(showing.ref),
        "shown_at": showing.shown_at, "rows": [asdict(row) for row in showing.rows],
        "purge_after": showing.purge_after,
    }


def _showing(data: Dict[str, Any]) -> InboxShowing:
    return InboxShowing(
        showing_id=data["showing_id"], user_id=data["user_id"], account_id=data["account_id"],
        ref=MessageRef(data["platform"], data["channel_id"], data["message_id"]), shown_at=data["shown_at"],
        rows=tuple(ShownRow(**row) for row in data.get("rows", [])), purge_after=data["purge_after"],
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

    @staticmethod
    def _read(snap: Any) -> Optional[InboxShowing]:
        if not snap.exists:
            return None
        data = snap.to_dict() or {}
        if data.get("kind") != _PICKER:
            return None         # a phase-1 digest record: no longer anything's
        try:
            return _showing(data)
        except (KeyError, TypeError, ValueError) as exc:
            logger.error(f"❌ [OwnerInboxLedger] id={snap.id[:8]} a picker does not read: {type(exc).__name__}")
            return None
