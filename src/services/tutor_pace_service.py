from typing import Optional

from src.domain.voice_call_pace import pace_of
from src.domain.voice_pace import VoicePace
from src.ports.user_repository import UserRepository
from src.utils.logger import logger


class TutorPaceService:
    """How fast Lelik speaks at the start of an ordinary tutor call: as the caller last asked him to
    (decisions/lelik_voice_modes.md § The speed of his voice). One value per user, in the user's profile
    (`UserBotConfig.tutor_pace`); a call of a course neither reads nor writes it, its tutor names the pace."""

    def __init__(self, user_repo: UserRepository) -> None:
        self._users = user_repo

    async def remembered(self, user_id: str) -> Optional[VoicePace]:
        """None: his usual speed. Never raises: a call opens at the usual speed rather than not at all."""
        try:
            user = await self._users.get_user(user_id)
            return pace_of(user.config.tutor_pace) if user is not None else None
        except Exception:
            logger.error(f"tutor pace: reading it failed for {user_id}, the call opens at the usual speed", exc_info=True)
            return None

    async def remember(self, user_id: str, pace: VoicePace) -> None:
        """Keep `pace` for the next call; the usual speed leaves nothing stored."""
        user = await self._users.get_user(user_id)
        if user is None:
            return
        user.config.tutor_pace = None if pace is VoicePace.NATURAL else pace.value
        await self._users.update_user_fields(user, ("config.tutor_pace",))
        logger.info(f"tutor pace: the next ordinary tutor call of {user_id} starts at {pace.value}")
