"""FirestoreMailboxPurge — the mailbox purge over the four Gmail collections (`MailboxPurgePort`).

Collections (`EnvironmentConfig`): `domain_email_facts_collection` and `email_indexing_jobs_collection` are deleted by an
equality query on `user_id`, in batches of `_BATCH` until none is left (single-field indexes serve it);
`email_reader_pages_collection` is one document per user (id `user_id`); the indexing state is the document
`{user_id}_{provider}` of `email_indexing_state_collection`, deleted last. With `due_at` the state's
`deletion_after` is re-read before each step and between delete pages.
"""
from datetime import datetime
from typing import Any, Dict, Optional

from google.cloud.firestore import FieldFilter

from ..config.environment import EnvironmentConfig
from ..domain.data_purge_window import aware
from ..ports.mailbox_purge_port import MailboxPurgePort
from ..utils.logger import logger

_BATCH = 400


class FirestoreMailboxPurge(MailboxPurgePort):

    def __init__(self, db_client: Any, env_config: EnvironmentConfig) -> None:
        """The collections are resolved at the purge, not here: building the adapter reads neither argument."""
        self._db = db_client
        self._env = env_config

    async def purge_user(self, user_id: str, provider: str, *, due_at: Optional[datetime] = None) -> Dict[str, int]:
        if not user_id:
            raise ValueError("a mailbox purge needs a user id")
        env = self._env
        mail, jobs, pages, states = (self._db.collection(name) for name in (
            env.domain_email_facts_collection, env.email_indexing_jobs_collection,
            env.email_reader_pages_collection, env.email_indexing_state_collection))
        state_ref = states.document(f"{user_id}_{provider}")
        counts: Dict[str, int] = {}

        async def go_on() -> bool:
            if due_at is None or await self._still_due(state_ref, due_at):
                return True
            counts["aborted"] = 1
            logger.info(f"🗑️ Mailbox purge for user={user_id[:8]} stopped: its window is closed or not due")
            return False

        if await go_on():
            counts["mail"] = await self._delete_by_user(mail, user_id, state_ref, due_at)
        if "aborted" not in counts and await go_on():
            counts["jobs"] = await self._delete_by_user(jobs, user_id, state_ref, due_at)
        if "aborted" not in counts and await go_on():
            counts["reader_pages"] = await self._delete_doc(pages, user_id)
        if "aborted" not in counts and await go_on():
            counts["state"] = await self._delete_doc(states, f"{user_id}_{provider}")
        logger.info(f"🗑️ Mailbox purge for user={user_id[:8]}: {counts}")
        return counts

    @staticmethod
    async def _still_due(state_ref: Any, due_at: datetime) -> bool:
        """The state still carries a deletion window that ends at or before `due_at` (a reconnect closes it)."""
        snap = await state_ref.get()
        after = (snap.to_dict() or {}).get("deletion_after") if snap.exists else None
        return after is not None and aware(after) <= aware(due_at)

    async def _delete_by_user(self, collection: Any, user_id: str, state_ref: Any = None,
                              due_at: Optional[datetime] = None) -> int:
        deleted = 0
        while True:
            if deleted and due_at is not None and not await self._still_due(state_ref, due_at):
                return deleted   # re-checked between pages too; the caller's next step sees it and stops
            snaps = await collection.where(filter=FieldFilter("user_id", "==", user_id)).limit(_BATCH).get()
            if not snaps:
                return deleted
            batch = self._db.batch()
            for snap in snaps:
                batch.delete(snap.reference)
            await batch.commit()
            deleted += len(snaps)

    @staticmethod
    async def _delete_doc(collection: Any, doc_id: str) -> int:
        ref = collection.document(doc_id)
        if not (await ref.get()).exists:
            return 0
        await ref.delete()
        return 1
