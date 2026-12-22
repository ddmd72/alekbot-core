"""
Firestore implementation of WhitelistRepository.

Stores whitelist configuration in Firestore with atomic operations.
Swappable implementation - can be replaced with YAML, PostgreSQL, etc.
"""

from typing import Any, Dict, Iterable, Set, Tuple

from google.cloud import firestore

from ..domain.whitelist import WhitelistEntry
from ..ports.whitelist_repository import WhitelistRepository
from ..config.environment import EnvironmentConfig
from ..utils.logger import logger
from ..utils.firestore_transaction import run_transaction


class FirestoreWhitelistRepository(WhitelistRepository):
    """
    Firestore adapter for whitelist storage.
    
    Storage Schema:
    - Collection: {env}_whitelist (e.g., "dev_whitelist", "prod_whitelist")
    - Document: "config" (singleton document)
    - Fields:
        - allowed_emails: List[str] (array of email addresses)
        - allowed_domains: List[str] (array of domains)
        - updated_at: Timestamp (server timestamp)
    
    Example Document:
    ```
    {
        "allowed_emails": ["user@example.com"],
        "allowed_domains": ["example.com"],
        "updated_at": Timestamp(2026, 2, 5, 18, 0, 0)
    }
    ```
    
    Implementation Notes:
    - No caching (always reads fresh from DB for security)
    - Returns empty whitelist if document doesn't exist (secure default)
    - apply_changes reads the document, compares its normalized lists with the expected entry and writes both lists
      back (sorted, lowercased) with `updated_at`, in one transaction
    """
    
    def __init__(self, db_client, env_config: EnvironmentConfig):
        """
        Initialize Firestore whitelist repository.
        
        Args:
            db_client: Firestore client instance
            env_config: Environment configuration (for collection naming)
        """
        self.db = db_client
        self.env_config = env_config
        
        # collection naming (decisions/collection_prefix_retained.md): Use semantic collection naming
        # Dev: development_domain_whitelist_v1
        # Prod: domain_whitelist_v1
        collection_name = env_config.domain_whitelist_collection
        self.collection = self.db.collection(collection_name)
        self.doc_id = "config"  # Singleton document
        
        logger.info(f"📂 Whitelist Repository initialized. Collection: {collection_name}")
    
    async def get_whitelist(self) -> WhitelistEntry:
        """
        Retrieve whitelist configuration from Firestore.
        
        Returns:
            WhitelistEntry with allowed emails and domains
            
        Note:
            Returns empty whitelist (no access) if document doesn't exist.
            This is secure default - deny all if not configured.
        """
        doc = await self.collection.document(self.doc_id).get()
        
        if not doc.exists:
            logger.warning(
                "⚠️ Whitelist config not found in Firestore. "
                "Returning empty whitelist (no one allowed)."
            )
            # Secure default: empty whitelist = no one allowed
            return WhitelistEntry(
                allowed_emails=set(),
                allowed_domains=set()
            )
        
        allowed_emails, allowed_domains = self._normalized(doc.to_dict())

        logger.debug(
            f"📋 Whitelist loaded: "
            f"{len(allowed_emails)} emails, {len(allowed_domains)} domains"
        )

        return WhitelistEntry(
            allowed_emails=allowed_emails,
            allowed_domains=allowed_domains
        )

    @staticmethod
    def _normalized(data: Dict[str, Any]) -> Tuple[Set[str], Set[str]]:
        # Convert lists to sets (domain model uses sets). Entries are lowercased and stripped on read, as the
        # writers do, because WhitelistEntry.is_allowed compares a lowercased email: an entry written in mixed
        # case outside this repository must still match.
        allowed_emails = {e.lower().strip() for e in data.get("allowed_emails", []) if e.strip()}
        allowed_domains = {d.lower().strip() for d in data.get("allowed_domains", []) if d.strip()}
        return allowed_emails, allowed_domains

    async def apply_changes(self, expected: WhitelistEntry, *, add_emails: Iterable[str] = (),
                            remove_emails: Iterable[str] = (), add_domains: Iterable[str] = (),
                            remove_domains: Iterable[str] = ()) -> bool:
        def norm(values: Iterable[str]) -> Set[str]:
            return {v.lower().strip() for v in values if v.strip()}

        ref = self.collection.document(self.doc_id)
        adds_e, rems_e, adds_d, rems_d = norm(add_emails), norm(remove_emails), norm(add_domains), norm(remove_domains)

        async def _apply(transaction: Any) -> bool:
            snap = await ref.get(transaction=transaction)
            emails, domains = self._normalized(snap.to_dict() or {}) if snap.exists else (set(), set())
            if emails != set(expected.allowed_emails) or domains != set(expected.allowed_domains):
                return False
            transaction.set(ref, {"allowed_emails": sorted((emails | adds_e) - rems_e),
                                  "allowed_domains": sorted((domains | adds_d) - rems_d),
                                  "updated_at": firestore.SERVER_TIMESTAMP}, merge=True)
            return True

        written: bool = await run_transaction(self.db, _apply, what="whitelist apply")
        logger.info(f"📋 Whitelist changed: written={written} emails +{len(adds_e)} -{len(rems_e)} "
                    f"domains +{len(adds_d)} -{len(rems_d)}")
        return written
