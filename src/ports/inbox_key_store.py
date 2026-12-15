"""Storage contract for the owner inbox's keys (`domain/inbox_key.py`).

Implemented by FirestoreInboxKeyStore. Used by InboxKeyService.
"""
from abc import ABC, abstractmethod
from datetime import datetime
from typing import List, Optional

from ..domain.inbox_key import InboxKey


class InboxKeyStore(ABC):
    """Keys keyed by `key_digest` (the keyed digest of the raw key: the raw key never reaches the store).

    Holds for every method:
    - Tenancy: a key is read by digest only (`get`, the one lookup a presented key makes); listing and deleting take the
      user (and the account), and a foreign key is never listed or deleted.
    - Revocation is deletion: a deleted key reads as absent.
    - Datetimes read back tz-aware UTC.
    - Errors: backend errors propagate.
    """

    @abstractmethod
    async def create(self, key: InboxKey) -> None:
        """Store a new key. Never overwrites (an existing digest raises the backend's conflict)."""

    @abstractmethod
    async def get(self, key_digest: str) -> Optional[InboxKey]:
        """The key under that digest, or None."""

    @abstractmethod
    async def list_keys(self, user_id: str) -> List[InboxKey]:
        """Every key of the user, oldest `created_at` first."""

    @abstractmethod
    async def delete(self, user_id: str, account_id: str, connection_id: str) -> bool:
        """Delete the user's key of that account with that connection id; False when there is none (nothing
        deleted)."""

    @abstractmethod
    async def touch(self, key_digest: str, now: datetime) -> None:
        """Set `last_used_at = now` on the key; an absent key is a no-op (never re-created)."""
