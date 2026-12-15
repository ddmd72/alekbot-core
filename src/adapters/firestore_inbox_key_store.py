"""Firestore storage of the owner inbox's keys (`domain/inbox_key.py`).

Collection `{prefix}owner_inbox_keys` (`EnvironmentConfig.inbox_keys_collection`), doc id = the key's keyed digest;
every `InboxKey` field but the digest. No raw key is in any field or id. A revoked key is deleted, so there is no
revocation field and no TTL. Both queries are single-field equalities (no composite index).
"""
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from google.api_core.exceptions import NotFound
from google.cloud.firestore_v1.base_query import FieldFilter

from ..config.environment import EnvironmentConfig
from ..domain.inbox_key import InboxKey
from ..ports.inbox_key_store import InboxKeyStore
from ..utils.logger import logger


def _decode(value: Any) -> Any:
    """Plain tz-aware UTC datetimes from Firestore's DatetimeWithNanoseconds."""
    if isinstance(value, datetime):
        aware = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
        aware = aware.astimezone(timezone.utc)
        return datetime(aware.year, aware.month, aware.day, aware.hour, aware.minute, aware.second,
                        aware.microsecond, tzinfo=timezone.utc)
    return value


def _key(key_digest: str, data: Dict[str, Any]) -> InboxKey:
    return InboxKey.model_validate({**{k: _decode(v) for k, v in data.items()}, "key_digest": key_digest})


class FirestoreInboxKeyStore(InboxKeyStore):
    def __init__(self, db_client: Any, env_config: EnvironmentConfig) -> None:
        self._keys = db_client.collection(env_config.inbox_keys_collection)

    async def create(self, key: InboxKey) -> None:
        data = key.model_dump()
        del data["key_digest"]
        await self._keys.document(key.key_digest).create(data)

    async def get(self, key_digest: str) -> Optional[InboxKey]:
        if not key_digest:
            return None
        snap = await self._keys.document(key_digest).get()
        return _key(key_digest, snap.to_dict()) if snap.exists else None

    async def list_keys(self, user_id: str) -> List[InboxKey]:
        query = self._keys.where(filter=FieldFilter("user_id", "==", user_id))
        keys = [_key(s.id, s.to_dict()) for s in await query.get()]
        return sorted(keys, key=lambda k: (k.created_at, k.connection_id))

    async def delete(self, user_id: str, account_id: str, connection_id: str) -> bool:
        if not connection_id:
            return False
        query = self._keys.where(filter=FieldFilter("connection_id", "==", connection_id))
        deleted = False
        for snap in await query.get():
            data = snap.to_dict()
            if data.get("user_id") == user_id and data.get("account_id") == account_id:
                await snap.reference.delete()
                deleted = True
        return deleted

    async def touch(self, key_digest: str, now: datetime) -> None:
        if not key_digest:
            return
        try:
            await self._keys.document(key_digest).update({"last_used_at": now})
        except NotFound:
            logger.info("[InboxKey] touch: the key is gone; nothing to stamp")
