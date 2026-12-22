"""The voice tutor's binding to one Learning project (owner decision R3;
`domain/coaching_types/learning/tutor_binding.py`).

Two writers, one pointer on the user's record (`UserProfile.tutor_project`):
- `learner_record`'s `bind_tutor` in a Learning project's run binds it there (`bind`): the answer names the project
  that lost the binding, which the bot tells the learner;
- the close of a project releases it when it names that project (`release`).
A tutor call no longer reads it here: the host's `services/voice_bound_project.py` reads the pointer for hook 6 (P8).
`bound_project` has no production caller left; only tests read the pointer through it.

Public interface:
    TutorBindingService(users)
    bind(user_id, slug) -> TutorBinding         backend errors propagate
    release(user_id, slug) -> bool              never raises (logged)
    bound_project(user_id) -> Optional[str]     backend errors propagate
"""
from typing import Optional

from ....domain.coaching_types.learning.tutor_binding import TutorBinding
from ....ports.user_repository import UserRepository
from ....utils.logger import logger


class TutorBindingService:
    def __init__(self, users: UserRepository) -> None:
        self._users = users

    async def bind(self, user_id: str, slug: str) -> TutorBinding:
        """Bind the tutor's calls to `slug`, releasing whichever project held them (one pointer, one binding)."""
        outcome = await self._users.bind_tutor_project(user_id, slug)
        if not outcome.bound:
            logger.warning("[TutorBinding] %s: no such user; %s not bound", user_id[:8], slug)
        elif outcome.previous not in (None, slug):
            logger.info("[TutorBinding] %s moved from %s to %s", user_id[:8], outcome.previous, slug)
        return outcome

    async def release(self, user_id: str, slug: str) -> bool:
        """The binding cleared when it names `slug` (the project closed). Never raises: a failure is logged, and the
        close stands either way (a call then finds a closed project and runs without it)."""
        try:
            return await self._users.clear_tutor_project(user_id, slug)
        except Exception:
            logger.error("[TutorBinding] %s: binding to %s not released", user_id[:8], slug, exc_info=True)
            return False

    async def bound_project(self, user_id: str) -> Optional[str]:
        """The project the tutor's calls are bound to, or None."""
        user = await self._users.get_user(user_id)
        return user.tutor_project if user is not None else None
