"""Whether a project's owner may still hold the project's session open to other members (PROJECT_CHANNELS_RFC §5.1):
the stored owner, read fresh, must exist, be active and still be on the access whitelist. A member's message is stored
only then; the same two checks the chat gate makes for a sender (`IAMService.authorize`).
"""
from ..ports.user_repository import UserRepository
from ..ports.whitelist_repository import WhitelistRepository
from ..utils.logger import logger


class ProjectOwnerAccess:
    def __init__(self, users: UserRepository, whitelist: WhitelistRepository) -> None:
        self._users = users
        self._whitelist = whitelist

    async def allowed(self, owner_id: str) -> bool:
        """True when the stored owner is active and whitelisted now; a missing owner, an inactive one, a revoked email
        or any read error is False (a raise is a refusal, never access)."""
        try:
            owner = await self._users.get_user(owner_id)
            if owner is None or not owner.is_active or not owner.email:
                return False
            return (await self._whitelist.get_whitelist()).is_allowed(owner.email)
        except Exception:
            logger.error("[ProjectOwnerAccess] owner access check failed for %s", owner_id[:8], exc_info=True)
            return False
