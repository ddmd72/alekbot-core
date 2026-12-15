"""InboxKeyService: the owner inbox intake's keys (`domain/inbox_key.py`): minted, listed and deleted in the Cabinet,
resolved at the door `/inbox-mcp`.

A key is minted only for a box whose intake spec admits keys (`InboxIntakeSpec.bearer_keys`, given here as
`key_boxes`); the raw key is returned once and never stored or logged (the store keeps its keyed digest under
`INBOX_KEY_DIGEST_PURPOSE`). Revoking a key deletes it. The door resolves a presented key by its shape, then its digest,
and re-reads it by digest on every call (`current`), so a deleted key sends nothing more; `note_use` stamps
`last_used_at` at most once a UTC day. Logs carry the connection id by 8 characters, never the key, the digest or the
label.
"""
import base64
import secrets
import uuid
from datetime import datetime, timezone
from typing import Callable, Iterable, List, Optional, Tuple

from ..domain.inbox_key import (
    INBOX_KEY_DIGEST_PURPOSE,
    INBOX_KEY_PREFIX,
    INBOX_KEY_RANDOM_BYTES,
    InboxKey,
    InboxKeyRefusal,
    InboxKeyRefused,
    MintedInboxKey,
    has_inbox_key_shape,
    label_of,
    used_on,
)
from ..domain.secret_digest import keyed_digest
from ..ports.inbox_key_store import InboxKeyStore
from ..utils.logger import logger


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _new_id() -> str:
    return uuid.uuid4().hex


class InboxKeyService:
    def __init__(self, store: InboxKeyStore, digest_key: bytes, key_boxes: Iterable[str], *,
                 clock: Callable[[], datetime] = _utcnow,
                 random_bytes: Callable[[int], bytes] = secrets.token_bytes,
                 new_id: Callable[[], str] = _new_id) -> None:
        self._store = store
        self._digest_key = digest_key
        self._key_boxes = tuple(key_boxes)
        self._clock = clock
        self._random_bytes = random_bytes
        self._new_id = new_id

    @property
    def key_boxes(self) -> Tuple[str, ...]:
        """The boxes a key may be minted for, in registration order."""
        return self._key_boxes

    def digest(self, raw_key: str) -> str:
        """The digest a key is stored under; pure (no store read)."""
        return keyed_digest(self._digest_key, INBOX_KEY_DIGEST_PURPOSE, raw_key)

    async def mint(self, user_id: str, account_id: str, box: object, label: object) -> MintedInboxKey:
        """A new key of the user bound to `box`; raises `InboxKeyRefused` for a box that admits no key or an invalid
        label (nothing stored)."""
        if not isinstance(box, str) or box not in self._key_boxes:
            raise InboxKeyRefused(InboxKeyRefusal.BOX_NOT_ALLOWED)
        name = label_of(label)
        if name is None:
            raise InboxKeyRefused(InboxKeyRefusal.LABEL_INVALID)
        raw = INBOX_KEY_PREFIX + base64.urlsafe_b64encode(
            self._random_bytes(INBOX_KEY_RANDOM_BYTES)).rstrip(b"=").decode("ascii")
        record = InboxKey(key_digest=self.digest(raw), connection_id=self._new_id(), user_id=user_id,
                          account_id=account_id, box=box, label=name, created_at=self._clock())
        await self._store.create(record)
        logger.info(f"[InboxKey] minted user={user_id[:8]} client=key:{record.connection_id[:8]} box={box[:40]}")
        return MintedInboxKey(key=raw, record=record)

    async def list_keys(self, user_id: str, account_id: str) -> List[InboxKey]:
        """The user's keys of that account, oldest first."""
        return [k for k in await self._store.list_keys(user_id) if k.account_id == account_id]

    async def delete(self, user_id: str, account_id: str, connection_id: str) -> bool:
        """Revoke (delete) the user's key; False when it is not one of theirs."""
        deleted = await self._store.delete(user_id, account_id, connection_id)
        if deleted:
            logger.info(f"[InboxKey] deleted user={user_id[:8]} client=key:{connection_id[:8]}")
        return deleted

    async def resolve(self, raw_key: str) -> Optional[InboxKey]:
        """The stored key a presented credential is, or None: a malformed one costs no read."""
        if not has_inbox_key_shape(raw_key):
            return None
        return await self._store.get(self.digest(raw_key))

    async def current(self, key_digest: str) -> Optional[InboxKey]:
        """The key re-read by its digest (a call's re-check); None once deleted."""
        return await self._store.get(key_digest)

    async def note_use(self, key: InboxKey) -> None:
        """Stamp `last_used_at` unless it is already stamped today. Best effort: a failed stamp is logged and the
        call goes on."""
        now = self._clock()
        if used_on(key.last_used_at, now):
            return
        try:
            await self._store.touch(key.key_digest, now)
        except Exception as exc:
            logger.warning(f"[InboxKey] last use not stamped client=key:{key.connection_id[:8]}: "
                           f"{type(exc).__name__}")
