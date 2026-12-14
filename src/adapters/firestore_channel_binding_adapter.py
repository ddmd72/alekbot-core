"""
FirestoreChannelBindingAdapter — persists channel-to-agent bindings.

Collection: {env_prefix}channel_bindings  (doc ID = channel_id)
"""

from typing import Any, Dict, Optional

from google.cloud import firestore

from ..config.environment import EnvironmentConfig
from ..domain.channel_binding import BINDING_KIND_AGENT, ChannelBinding
from ..ports.channel_binding_port import ChannelBindingPort
from ..utils.logger import logger


class FirestoreChannelBindingAdapter(ChannelBindingPort):
    """Firestore mechanics behind the port's contract.

    Collection `{firestore_collection_prefix}channel_bindings` (no `EnvironmentConfig` property), document id
    `channel_id`, every `save` (and a `bind_if_absent` that writes) writes the whole document. The conditional writes
    read the document and write it in one transaction. No query is issued, so no index is needed. A stored
    `companion_config` field (the text tutor's, removed with it) is ignored on read and not written back.
    """

    def __init__(self, db_client, env_config: EnvironmentConfig):
        self._db = db_client
        self._collection = db_client.collection(
            f"{env_config.firestore_collection_prefix}channel_bindings"
        )
        logger.info(
            "🔗 ChannelBinding repository initialized: %schannel_bindings",
            env_config.firestore_collection_prefix,
        )

    async def get(self, channel_id: str) -> Optional[ChannelBinding]:
        doc = await self._collection.document(channel_id).get()
        if not doc.exists:
            return None
        data = doc.to_dict()
        return ChannelBinding(
            channel_id=data["channel_id"],
            agent_type=data["agent_type"],
            intent=data["intent"],
            created_by=data.get("created_by") or "",   # a document with no binder reads as ""
            kind=data.get("kind", BINDING_KIND_AGENT),
            project_slug=data.get("project_slug"),
        )

    async def save(self, binding: ChannelBinding) -> None:
        await self._collection.document(binding.channel_id).set(self._doc(binding))

    async def delete(self, channel_id: str) -> None:
        await self._collection.document(channel_id).delete()

    async def bind_if_absent(self, binding: ChannelBinding, *, replaceable_kind: Optional[str] = None) -> bool:
        ref = self._collection.document(binding.channel_id)

        @firestore.async_transactional
        async def _bind(transaction: Any) -> bool:
            snap = await ref.get(transaction=transaction)
            if snap.exists and (replaceable_kind is None
                                or (snap.to_dict() or {}).get("kind", BINDING_KIND_AGENT) != replaceable_kind):
                return False
            transaction.set(ref, self._doc(binding))
            return True

        written: bool = await _bind(self._db.transaction())
        return written

    async def unbind_if(self, channel_id: str, *, kind: str, owner: Optional[str] = None,
                        slug: Optional[str] = None) -> bool:
        ref = self._collection.document(channel_id)

        @firestore.async_transactional
        async def _unbind(transaction: Any) -> bool:
            snap = await ref.get(transaction=transaction)
            if not snap.exists:
                return False
            data = snap.to_dict() or {}
            if data.get("kind", BINDING_KIND_AGENT) != kind:
                return False
            if owner is not None and data.get("created_by") != owner:
                return False
            if slug is not None and data.get("project_slug") != slug:
                return False
            transaction.delete(ref)
            return True

        deleted: bool = await _unbind(self._db.transaction())
        return deleted

    def _doc(self, binding: ChannelBinding) -> Dict[str, Any]:
        return {
            "channel_id": binding.channel_id,
            "agent_type": binding.agent_type,
            "intent": binding.intent,
            "created_by": binding.created_by,
            "kind": binding.kind,
            "project_slug": binding.project_slug,
        }
