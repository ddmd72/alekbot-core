from typing import Any, Dict, List, Optional, Sequence
from datetime import datetime, timezone
from google.cloud import firestore
from google.cloud.firestore import FieldFilter
from google.cloud.firestore_v1.field_path import FieldPath
from ..domain.field_update import UNSET, FieldUpdates, expectations_hold
from ..domain.tutor_binding import TutorBinding
from ..domain.user import PerformanceTier, UserProfile
from ..ports.user_repository import UserRepository
from ..ports.account_repository import AccountRepository
from ..config.environment import EnvironmentConfig
from ..utils.logger import logger
from ..utils.timer import log_execution_time

_TUTOR_PROJECT = "tutor_project"   # `UserProfile.tutor_project`: the voice tutor's one bound project


def _sanitize_user_doc(data: Dict[str, Any]) -> Dict[str, Any]:
    """Drop complexity_settings_overrides entries that are not a map or whose tier is a string naming no tier.

    An entry is sparse (CONFIG_OVERRIDE_HIERARCHY_RFC §5 S4): a level may store only a complexity's thinking effort or
    provider, so a missing or null tier is "not set" and the entry stays. Firestore console allows saving empty strings
    and any other text; such a tier marks a misconfigured entry, dropped here (as before the entries became sparse) so
    a single misconfigured override cannot block the user from sending any message.
    """
    config = data.get("config")
    if not isinstance(config, dict):
        return data
    overrides = config.get("complexity_settings_overrides")
    if not isinstance(overrides, dict):
        return data
    tiers = {tier.value for tier in PerformanceTier}
    clean = {k: v for k, v in overrides.items() if isinstance(v, dict) and (v.get("tier") is None or v["tier"] in tiers)}
    if len(clean) != len(overrides):
        dropped = set(overrides) - set(clean)
        logger.warning(f"Dropping invalid complexity_settings_overrides keys (invalid tier): {dropped}")
        data = {**data, "config": {**config, "complexity_settings_overrides": clean}}
    return data


def _value_at(data: Dict[str, Any], path: str) -> Any:
    """The value at a dotted path of a dumped profile; ValueError when the path names no field."""
    value: Any = data
    for key in path.split("."):
        if not isinstance(value, dict) or key not in value:
            raise ValueError(f"update_user_fields: {path!r} is not a profile field")
        value = value[key]
    return value


class FirestoreUserRepository(UserRepository):
    """
    Firestore implementation of UserRepository.

    Firestore mechanics (the port states the observable contract): collection `EnvironmentConfig.domain_users_collection`,
    document id `user_id`, body `UserProfile.model_dump()` written with a plain `set` (no precondition) by create_user;
    unlink_platform_identity (the `platform_identities.<platform>` path, `DELETE_FIELD`) and
    update_user_fields (the given dotted paths) are an `update` of those paths and `updated_at` (a missing document
    raises NotFound). Lookups are single-field equality queries with `limit(1)`
    (`platform_identities.<platform>` is a dotted path). link_platform_identity reads the user and queries the identity
    inside one transaction, then sets the whole document. compare_and_set_fields reads and updates the named paths in
    one transaction (the paths escaped by `FieldPath`). list_users is a full scan; list_users_of_account one equality on
    `account_id`.
    """
    
    def __init__(self, db_client, env_config: EnvironmentConfig, account_repo: AccountRepository):
        self.db = db_client
        self.env_config = env_config
        self.account_repo = account_repo

        # Use dynamic collection name (decisions/collection_prefix_retained.md)
        collection_name = env_config.domain_users_collection
        self.users_col = self.db.collection(collection_name)

        logger.info(f"📂 User Repository initialized. Collection: {collection_name}")

    @log_execution_time
    async def get_user(self, user_id: str) -> Optional[UserProfile]:
        doc = await self.users_col.document(user_id).get()
        if doc.exists:
            return UserProfile(**_sanitize_user_doc(doc.to_dict()))
        return None

    @log_execution_time
    async def get_user_by_platform_id(self, platform: str, platform_user_id: str) -> Optional[UserProfile]:
        """
        Find user by platform identity using Firestore query.
        Query: where(f"platform_identities.{platform}", "==", platform_user_id)
        """
        # Note: This requires a composite index if we query by multiple fields,
        # but for single field equality it works out of the box.
        field_path = f"platform_identities.{platform}"

        query = self.users_col.where(filter=FieldFilter(field_path, "==", platform_user_id)).limit(1)
        docs = query.stream()

        async for doc in docs:
            return UserProfile(**_sanitize_user_doc(doc.to_dict()))

        return None
    
    @log_execution_time
    async def get_user_by_email(self, email: str) -> Optional[UserProfile]:
        """
        Find user by email address.
        Query: where("email", "==", email)
        
        Note:
            Used for OAuth fallback when external_user_id lookup fails.
            Prevents duplicate user creation during mixed registration flows.
        """
        query = self.users_col.where(filter=FieldFilter("email", "==", email)).limit(1)
        docs = query.stream()

        async for doc in docs:
            logger.debug(f"🔍 Found user by email: {email} → {doc.id}")
            return UserProfile(**_sanitize_user_doc(doc.to_dict()))

        logger.debug(f"🔍 No user found for email: {email}")
        return None

    @log_execution_time
    async def get_user_by_external_id(self, external_user_id: str) -> Optional[UserProfile]:
        """
        Find user by OAuth external identity.

        OAuth Multi-Tenant Session 7: Repository implementation.
        Query: where("external_user_id", "==", external_user_id)

        Note: Requires Firestore index on external_user_id field for performance.
        Index will be created automatically on first query.

        Args:
            external_user_id: OAuth identity with provider prefix (e.g., "firebase|abc123")

        Returns:
            UserProfile if found, None otherwise
        """
        query = self.users_col.where(
            filter=FieldFilter("external_user_id", "==", external_user_id)
        ).limit(1)
        docs = query.stream()

        async for doc in docs:
            logger.debug(f"🔍 Found user by external_id: {external_user_id} → {doc.id}")
            return UserProfile(**_sanitize_user_doc(doc.to_dict()))

        logger.debug(f"🔍 No user found for external_id: {external_user_id}")
        return None

    @log_execution_time
    async def link_platform_identity(
        self,
        user_id: str,
        platform: str,
        platform_user_id: str
    ) -> UserProfile:
        """
        Link platform identity to existing user (Slack, Telegram, Phone, etc.).

        Runs inside a Firestore transaction: the "is platform_user_id already
        linked to someone else" check and the write happen atomically, closing
        a TOCTOU race where two concurrent binds of the same platform_user_id
        could otherwise both pass the check before either writes. More
        security-sensitive for phone binding (Task 11) than for Slack/Telegram,
        since OTP possession is the only proof of phone ownership.

        Args:
            user_id: Internal user UUID
            platform: Platform name ("slack", "telegram", "phone")
            platform_user_id: Platform-specific user ID

        Returns:
            Updated UserProfile with new platform identity

        Raises:
            ValueError: If user not found or identity already linked to another user
        """
        user_ref = self.users_col.document(user_id)
        field_path = f"platform_identities.{platform}"
        conflict_query = self.users_col.where(filter=FieldFilter(field_path, "==", platform_user_id)).limit(1)

        @firestore.async_transactional
        async def _transaction(transaction) -> UserProfile:
            user_snapshot = await user_ref.get(transaction=transaction)
            if not user_snapshot.exists:
                raise ValueError(f"User {user_id} not found")
            user = UserProfile(**_sanitize_user_doc(user_snapshot.to_dict()))

            async for existing_doc in conflict_query.stream(transaction=transaction):
                if existing_doc.id != user_id:
                    raise ValueError(
                        f"Platform identity {platform}:{platform_user_id} already linked to user {existing_doc.id}"
                    )

            user.platform_identities[platform] = platform_user_id
            user.updated_at = datetime.now(timezone.utc)
            transaction.set(user_ref, user.model_dump())
            return user

        transaction = self.db.transaction()
        user = await _transaction(transaction)

        logger.info(
            f"🔗 Linked platform identity: user {user_id} → {platform}:{platform_user_id}"
        )
        return user
    
    @log_execution_time
    async def unlink_platform_identity(
        self,
        user_id: str,
        platform: str
    ) -> UserProfile:
        """
        Unlink platform identity from user.

        Args:
            user_id: Internal user UUID
            platform: Platform name ("slack", "telegram")

        Returns:
            Updated UserProfile with platform identity removed

        Raises:
            ValueError: If user not found
        """
        # Check if user exists
        user = await self.get_user(user_id)
        if not user:
            raise ValueError(f"User {user_id} not found")

        # Remove platform identity if exists. A field-level update: a whole-document rewrite would undo a lock
        # (`is_active=False`) committed between the read and the write.
        if platform in user.platform_identities:
            del user.platform_identities[platform]
            user.updated_at = datetime.now(timezone.utc)

            await self.users_col.document(user_id).update({
                f"platform_identities.{platform}": firestore.DELETE_FIELD,
                "updated_at": user.updated_at,
            })

            logger.info(
                f"🔓 Unlinked platform identity: user {user_id} → {platform}"
            )
        else:
            logger.debug(f"Platform {platform} not linked to user {user_id}, nothing to unlink")

        return user

    async def create_user(self, user: UserProfile) -> UserProfile:
        await self.users_col.document(user.user_id).set(user.model_dump())
        logger.info(f"👤 Created new user: {user.user_id} ({user.display_name})")
        return user

    async def update_user_fields(self, user: UserProfile, fields: Sequence[str]) -> UserProfile:
        user.updated_at = datetime.now(timezone.utc)
        data = user.model_dump()
        changes: Dict[str, Any] = {path: _value_at(data, path) for path in fields}
        changes["updated_at"] = user.updated_at
        await self.users_col.document(user.user_id).update(changes)
        return user

    async def compare_and_set_fields(self, user_id: str, updates: FieldUpdates) -> bool:
        ref = self.users_col.document(user_id)
        changes: Dict[str, Any] = {FieldPath(*path.split(".")).to_api_repr(): (
            firestore.DELETE_FIELD if new is UNSET else new) for path, (_expected, new) in updates.items()}
        changes["updated_at"] = datetime.now(timezone.utc)

        @firestore.async_transactional
        async def _cas(transaction) -> bool:
            snap = await ref.get(transaction=transaction)
            if not snap.exists or not expectations_hold(snap.to_dict() or {}, updates):
                return False
            transaction.update(ref, changes)
            return True

        written: bool = await _cas(self.db.transaction())
        return written

    async def bind_tutor_project(self, user_id: str, slug: str) -> TutorBinding:
        ref = self.users_col.document(user_id)

        @firestore.async_transactional
        async def _bind(transaction) -> TutorBinding:
            snap = await ref.get(transaction=transaction)
            if not snap.exists:
                return TutorBinding(bound=False)
            previous = (snap.to_dict() or {}).get(_TUTOR_PROJECT)
            if previous != slug:
                transaction.update(ref, {_TUTOR_PROJECT: slug, "updated_at": datetime.now(timezone.utc)})
            return TutorBinding(bound=True, previous=previous if isinstance(previous, str) else None)

        outcome: TutorBinding = await _bind(self.db.transaction())
        logger.info("[TutorBinding] %s bound to %s (before: %s)", user_id[:8], slug, outcome.previous)
        return outcome

    async def clear_tutor_project(self, user_id: str, slug: str) -> bool:
        ref = self.users_col.document(user_id)

        @firestore.async_transactional
        async def _clear(transaction) -> bool:
            snap = await ref.get(transaction=transaction)
            if not snap.exists or (snap.to_dict() or {}).get(_TUTOR_PROJECT) != slug:
                return False
            transaction.update(ref, {_TUTOR_PROJECT: firestore.DELETE_FIELD, "updated_at": datetime.now(timezone.utc)})
            return True

        cleared: bool = await _clear(self.db.transaction())
        if cleared:
            logger.info("[TutorBinding] %s released %s", user_id[:8], slug)
        return cleared

    async def list_users(self) -> List[UserProfile]:
        return [UserProfile(**_sanitize_user_doc(doc.to_dict())) async for doc in self.users_col.stream()]

    async def list_users_of_account(self, account_id: str) -> List[UserProfile]:
        query = self.users_col.where(filter=FieldFilter("account_id", "==", account_id))
        return [UserProfile(**_sanitize_user_doc(doc.to_dict())) async for doc in query.stream()]

    async def delete_user(self, user_id: str) -> bool:
        # Production safety check
        if self.env_config.is_production:
            logger.warning(f"⚠️ Hard delete of user {user_id} requested in PRODUCTION")

        await self.users_col.document(user_id).delete()
        logger.info(f"🗑️ Deleted user: {user_id}")
        return True

    async def increment_usage(self, user_id: str, tokens: int, cost: float, requests: int = 1) -> None:
        """
        OAuth Multi-Tenant Session 8: Usage tracking moved to account level.
        User profile no longer has usage field - all billing is at account level.
        """
        user = await self.get_user(user_id)
        if not user:
            raise ValueError(f"User {user_id} not found")

        # OAuth refactor: Usage tracking moved to account level
        if user.account_id:
            await self.account_repo.increment_account_usage(
                account_id=user.account_id,
                tokens=tokens,
                cost=cost
            )
        else:
            logger.warning(f"User {user_id} has no account_id, cannot track usage")
