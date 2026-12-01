"""
FirestoreChannelBindingAdapter — persists channel-to-agent bindings.

Collection: {env_prefix}channel_bindings  (doc ID = channel_id)
"""

from typing import Optional

from ..config.environment import EnvironmentConfig
from ..domain.channel_binding import BINDING_KIND_AGENT, ChannelBinding
from ..domain.companion_config import CompanionConfig, CompanionTextMode, session_domain_keys
from ..ports.channel_binding_port import ChannelBindingPort
from ..utils.logger import logger


class FirestoreChannelBindingAdapter(ChannelBindingPort):
    """Firestore mechanics behind the port's contract.

    Collection `{firestore_collection_prefix}channel_bindings` (no `EnvironmentConfig` property), document id
    `channel_id`, every `save` writes the whole document (all fields, `companion_config` as a dict of plain values or
    null; `session_domains` as registry keys). No query is issued, so no index is needed. A stored `session_domains` value
    from before the registry is read through it (fact profile RFC §6 row 8): an old value becomes the keys that replace
    it, one that maps to nothing is dropped with a warning; loading never raises on a domain value.
    """

    def __init__(self, db_client, env_config: EnvironmentConfig):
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
            created_by=data["created_by"],
            companion_config=self._deserialize_companion_config(data.get("companion_config")),
            kind=data.get("kind", BINDING_KIND_AGENT),
            project_slug=data.get("project_slug"),
        )

    async def save(self, binding: ChannelBinding) -> None:
        await self._collection.document(binding.channel_id).set({
            "channel_id": binding.channel_id,
            "agent_type": binding.agent_type,
            "intent": binding.intent,
            "created_by": binding.created_by,
            "companion_config": self._serialize_companion_config(binding.companion_config),
            "kind": binding.kind,
            "project_slug": binding.project_slug,
        })

    async def delete(self, channel_id: str) -> None:
        await self._collection.document(channel_id).delete()

    @staticmethod
    def _deserialize_companion_config(data: Optional[dict]) -> Optional[CompanionConfig]:
        if data is None:
            return None
        # window_threshold/batch_size have no dataclass default — genuinely required,
        # stay strict. Every other field has a CompanionConfig default, so a partial/
        # hand-written Firestore doc falls back instead of raising KeyError outside
        # handle_message's try/except (Important #2, final whole-branch review 2026-08-31).
        session_domains, dropped = session_domain_keys(data.get("session_domains", []))
        if dropped:
            logger.warning("⚠️ [ChannelBinding] unknown session_domains dropped: %s", sorted(dropped))
        return CompanionConfig(
            window_threshold=data["window_threshold"],
            batch_size=data["batch_size"],
            text_mode=CompanionTextMode(data.get("text_mode", CompanionTextMode.SUMMARY.value)),
            include_biographical=data.get("include_biographical", False),
            session_domains=session_domains,
            include_standing_directives=data.get("include_standing_directives", False),
            include_own_records=data.get("include_own_records", True),
            history_recent_full_turns=data.get("history_recent_full_turns", 5),
        )

    @staticmethod
    def _serialize_companion_config(config: Optional[CompanionConfig]) -> Optional[dict]:
        if config is None:
            return None
        return {
            "window_threshold": config.window_threshold,
            "batch_size": config.batch_size,
            "text_mode": config.text_mode.value,
            "include_biographical": config.include_biographical,
            "session_domains": list(config.session_domains),
            "include_standing_directives": config.include_standing_directives,
            "include_own_records": config.include_own_records,
            "history_recent_full_turns": config.history_recent_full_turns,
        }
