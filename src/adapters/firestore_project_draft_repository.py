"""
FirestoreProjectDraftRepository — project drafts of every kind, pending the owner's Save or `$project save`.

Collection: EnvironmentConfig.project_drafts_collection   doc id = {user_id}:{code}
  draft doc: the `ProjectDraft` fields (its `payload` a map), created_at, expires_at   (TTL policy on `expires_at`)
"""
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from google.api_core.exceptions import AlreadyExists
from pydantic import ValidationError

from ..domain.project_draft import ProjectDraft
from ..ports.project_draft_repository import ProjectDraftRepository
from ..utils.logger import logger

DRAFT_TTL = timedelta(days=7)
_STAMPS = ("created_at", "expires_at")


def _expired(data: dict, now: datetime) -> bool:
    expires_at = data.get("expires_at")
    if expires_at is None:
        return False
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return expires_at <= now


class FirestoreProjectDraftRepository(ProjectDraftRepository):
    """Firestore mechanics behind the port's contract. A TTL policy on `expires_at` removes old drafts; its sweep lags
    up to a day, so `get_draft` re-checks the expiry itself. `create_draft` is one `create` (AlreadyExists when the
    document exists). No query is issued, so no index is needed."""

    def __init__(self, db_client: Any, env_config: Any) -> None:
        self._drafts = db_client.collection(env_config.project_drafts_collection)

    def _ref(self, user_id: str, code: str) -> Any:
        return self._drafts.document(f"{user_id}:{code}")

    async def create_draft(self, user_id: str, code: str, draft: ProjectDraft) -> bool:
        now = datetime.now(timezone.utc)
        try:
            await self._ref(user_id, code).create({
                **draft.model_dump(mode="json"), "created_at": now, "expires_at": now + DRAFT_TTL})
            return True
        except AlreadyExists:
            return False

    async def get_draft(self, user_id: str, code: str) -> Optional[ProjectDraft]:
        snapshot = await self._ref(user_id, code).get()
        if not snapshot.exists:
            return None
        data = snapshot.to_dict() or {}
        if _expired(data, datetime.now(timezone.utc)):
            return None
        try:
            return ProjectDraft(**{k: v for k, v in data.items() if k not in _STAMPS})
        except ValidationError as e:
            logger.error("[ProjectDraft] corrupt draft %s…:%s skipped: %s", user_id[:8], code, e)
            return None

    async def delete_draft(self, user_id: str, code: str) -> None:
        await self._ref(user_id, code).delete()
