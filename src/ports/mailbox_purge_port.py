"""MailboxPurgePort — delete everything derived from one user's mailbox (`decisions/disconnect_purge_24h.md`).

A mailbox's derived data spans four stores (docs/05_building_blocks/email/ENGINEERING.md, Owned data): the
mail documents (record, card, card vector), the indexing jobs, the reader's page budget and the indexing state. One
boundary operation deletes them all; the indexing state, which holds the deletion window, goes last, so a purge that
stops half-way is found and finished by the next sweep. Memory facts and chat history are never touched.
"""
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Dict, Optional


class MailboxPurgePort(ABC):

    @abstractmethod
    async def purge_user(self, user_id: str, provider: str, *, due_at: Optional[datetime] = None) -> Dict[str, int]:
        """Delete the user's mail documents (every provider), indexing jobs and reader page budget, then the indexing
        state of `provider`. Repeatable: a second call deletes nothing and answers zeros. Returns the counts deleted by
        store (`mail`, `jobs`, `reader_pages`, `state`). With `due_at` (the window's end), every step first re-reads the
        indexing state and stops when its deletion window is gone or ends after `due_at` (a reconnect closed it): the
        answer then also carries `aborted: 1`. Raises on a backend error; what was deleted stays deleted."""
