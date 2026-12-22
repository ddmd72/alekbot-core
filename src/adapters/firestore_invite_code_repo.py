import re
from typing import List, Optional
from google.cloud.firestore import FieldFilter
from ..domain.invite_code import InviteCode, InviteType, invite_hint, normalise_invite_code
from ..domain.secret_digest import keyed_digest
from ..ports.invite_code_repository import InviteCodeRepository
from ..config.environment import EnvironmentConfig
from ..utils.logger import logger
from ..utils.timer import log_execution_time
from ..utils.firestore_transaction import run_transaction


_PURPOSE = "invite"
_DOC_ID = re.compile(r"[0-9a-f]{64}")   # the hex keyed digest: any other id never reaches a document path


class FirestoreInviteCodeRepository(InviteCodeRepository):
    """
    Firestore implementation of InviteCodeRepository.

    The doc id is the keyed digest of the normalised code (SECRETS_AT_REST_RFC §2.5); no field holds the code, only
    its non-secret hint. A lookup rebuilds the invite from the presented value. The doc id is also the invite's
    `invite_id`: a digest cannot be turned back into the code that redeems it.

    create, claim, delete_unused and replace_unused are one transaction each, run through `run_transaction`
    (`src/utils/firestore_transaction.py`): a contended read or commit re-runs it within a time bound, then raises
    `StoreContentionError`.
    """

    def __init__(self, db_client, env_config: EnvironmentConfig, *, digest_key: bytes):
        self._digest_key = digest_key
        self.db = db_client
        self.env_config = env_config
        
        # Use dynamic collection name
        collection_name = env_config.domain_invite_codes_collection
        self.collection = self.db.collection(collection_name)
        
        logger.info(f"📂 InviteCode Repository initialized. Collection: {collection_name}")

    def _to_firestore(self, invite_code: InviteCode) -> dict:
        """Convert InviteCode domain entity to Firestore document."""
        data = {
            "hint": invite_code.hint or (invite_hint(invite_code.code) if invite_code.code else None),
            "user_id": invite_code.user_id,
            "account_id": invite_code.account_id,
            "type": invite_code.type.value,
            "expires_at": invite_code.expires_at,
            "created_at": invite_code.created_at,
            "role": invite_code.role,
        }
        
        if invite_code.platform:
            data["platform"] = invite_code.platform

        if invite_code.email:
            data["email"] = invite_code.email

        if invite_code.used_at:
            data["used_at"] = invite_code.used_at
            
        if invite_code.used_by_user_id:
            data["used_by_user_id"] = invite_code.used_by_user_id

        if invite_code.completed_at:
            data["completed_at"] = invite_code.completed_at

        if invite_code.purge_after:
            data["purge_after"] = invite_code.purge_after

        return data

    def _doc_id(self, code: Optional[str]) -> str:
        if not code:
            raise ValueError("An invite code is required to address its document")
        return keyed_digest(self._digest_key, _PURPOSE, normalise_invite_code(code))

    def _from_firestore(self, doc_dict: dict, doc_id: str, code: Optional[str] = None) -> InviteCode:
        """Convert Firestore document to InviteCode domain entity."""
        # Convert string type back to Enum
        invite_type = InviteType(doc_dict["type"])
        
        return InviteCode(
            code=normalise_invite_code(code) if code else None,
            hint=doc_dict.get("hint"),
            user_id=doc_dict["user_id"],
            account_id=doc_dict["account_id"],
            type=invite_type,
            expires_at=doc_dict["expires_at"],
            created_at=doc_dict["created_at"],
            platform=doc_dict.get("platform"),
            role=doc_dict.get("role", "MEMBER"),
            email=doc_dict.get("email"),   # absent on invites stored before the field existed
            used_at=doc_dict.get("used_at"),
            used_by_user_id=doc_dict.get("used_by_user_id"),
            completed_at=doc_dict.get("completed_at"),
            purge_after=doc_dict.get("purge_after"),
            invite_id=doc_id,
        )

    @log_execution_time
    async def create(self, invite_code: InviteCode) -> InviteCode:
        """Create a new invite code; refuse (ValueError) a code that is already stored, keeping the stored invite."""
        doc_id = self._doc_id(invite_code.code)
        ref = self.collection.document(doc_id)
        data = self._to_firestore(invite_code)

        async def _create(transaction) -> bool:
            if (await ref.get(transaction=transaction)).exists:
                return False
            transaction.set(ref, data)
            return True

        if not await run_transaction(self.db, _create, what="invite create"):
            logger.error("Invite code collision: a new code matches a stored invite; refused")
            raise ValueError("Invite code already exists")
        invite_code.invite_id = doc_id
        logger.debug("Created an invite code")
        return invite_code

    @log_execution_time
    async def get_by_code(self, code: str) -> Optional[InviteCode]:
        """Retrieve an invite code by its code string."""
        if not normalise_invite_code(code or ""):
            return None
        doc_id = self._doc_id(code)
        doc = await self.collection.document(doc_id).get()
        if doc.exists:
            return self._from_firestore(doc.to_dict(), doc_id, code)
        return None

    @log_execution_time
    async def get_by_id(self, invite_id: str) -> Optional[InviteCode]:
        """Retrieve an invite by its handle (the doc id); a malformed id reads nothing."""
        if not isinstance(invite_id, str) or not _DOC_ID.fullmatch(invite_id):
            return None
        doc = await self.collection.document(invite_id).get()
        return self._from_firestore(doc.to_dict(), invite_id) if doc.exists else None

    @staticmethod
    def _deletable(snap, user_id: str, account_id: str) -> bool:
        """delete_unused's rule on the snapshot read in the transaction: present, unused, the caller's."""
        if not snap.exists:
            return False
        doc = snap.to_dict()
        return (doc.get("used_at") is None and doc.get("user_id") == user_id
                and doc.get("account_id") == account_id)

    @log_execution_time
    async def delete_unused(self, invite_id: str, user_id: str, account_id: str) -> bool:
        """Delete the creator's unused invite in one transaction; claim's transaction reads the same document, so a
        concurrent claim and delete serialize and the loser sees the winner's state."""
        if not isinstance(invite_id, str) or not _DOC_ID.fullmatch(invite_id):
            return False
        ref = self.collection.document(invite_id)

        async def _delete(transaction) -> bool:
            if not self._deletable(await ref.get(transaction=transaction), user_id, account_id):
                return False
            transaction.delete(ref)
            return True

        deleted: bool = await run_transaction(self.db, _delete, what="invite delete")
        return deleted

    @log_execution_time
    async def replace_unused(self, invite_id: str, user_id: str, account_id: str, new_invite: InviteCode) -> bool:
        """Delete the old invite and store the new one in one transaction (both reads before either write)."""
        if not isinstance(invite_id, str) or not _DOC_ID.fullmatch(invite_id):
            return False
        old_ref = self.collection.document(invite_id)
        new_id = self._doc_id(new_invite.code)
        new_ref = self.collection.document(new_id)
        data = self._to_firestore(new_invite)

        async def _replace(transaction) -> bool:
            old_snap = await old_ref.get(transaction=transaction)
            new_snap = await new_ref.get(transaction=transaction)
            if not self._deletable(old_snap, user_id, account_id) or new_snap.exists:
                return False
            transaction.delete(old_ref)
            transaction.set(new_ref, data)
            return True

        replaced: bool = await run_transaction(self.db, _replace, what="invite replace")
        if replaced:
            new_invite.invite_id = new_id
        return replaced

    @log_execution_time
    async def update(self, invite_code: InviteCode) -> InviteCode:
        """Update an existing invite code."""
        doc_id = self._doc_id(invite_code.code)
        await self.collection.document(doc_id).set(self._to_firestore(invite_code))

        logger.debug("Updated an invite code")
        return invite_code

    @log_execution_time
    async def claim(self, invite_code: InviteCode) -> bool:
        """Write invite_code's use onto the stored invite only while the stored one is unused (one transaction)."""
        ref = self.collection.document(self._doc_id(invite_code.code))

        async def _claim(transaction) -> bool:
            snap = await ref.get(transaction=transaction)
            if not snap.exists or snap.to_dict().get("used_at") is not None:
                return False
            transaction.update(ref, {"used_at": invite_code.used_at, "used_by_user_id": invite_code.used_by_user_id})
            return True

        claimed: bool = await run_transaction(self.db, _claim, what="invite claim")
        return claimed

    @log_execution_time
    async def complete(self, invite_code: InviteCode) -> None:
        """Write the accept's completion stamp and new purge time alone (a field update: NotFound on an absent code)."""
        fields = {"completed_at": invite_code.completed_at}
        if invite_code.purge_after:
            fields["purge_after"] = invite_code.purge_after
        await self.collection.document(self._doc_id(invite_code.code)).update(fields)

    @log_execution_time
    async def list_by_user(self, user_id: str) -> List[InviteCode]:
        """List all invite codes created by a specific user."""
        query = self.collection.where(filter=FieldFilter("user_id", "==", user_id))
        docs = query.stream()
        
        results = []
        async for doc in docs:
            results.append(self._from_firestore(doc.to_dict(), doc.id))
            
        return results
