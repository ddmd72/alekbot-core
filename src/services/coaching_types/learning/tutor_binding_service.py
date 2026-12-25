"""The voice tutor's binding to one Learning project (owner decision R3;
`domain/coaching_types/learning/tutor_binding.py`).

One pointer on the user's record (`UserProfile.tutor_project`), written from three places:
- `learner_record`'s `bind_tutor` in a Learning project's run binds it there (`bind`): the answer names the project
  that lost the binding, which the bot tells the learner;
- a tutor call started for a course the caller chose binds it there (`bind`, through `CourseChoiceService.chosen`);
- the close of a project releases it when it names that project (`release`).
A course's summary says whether its project has them (`holds`), since only then can the tutor know whether to offer it.
A call does not read it here: hook 6 is asked with what the host's `services/voice_bound_project.py` reads (P8), and a tutor
call that names no course with `CourseChoiceService.course_of_call`.

Public interface:
    TutorBindingService(users)
    bind(user_id, slug) -> TutorBinding         backend errors propagate
    release(user_id, slug) -> bool              never raises (logged)
    holds(user_id, slug) -> Optional[bool]      whether the calls are bound to `slug`; None: not known (logged)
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

    async def holds(self, user_id: str, slug: str) -> Optional[bool]:
        """Whether the tutor's calls are bound to `slug`. Never raises: a failed read is logged and answers None."""
        try:
            user = await self._users.get_user(user_id)
        except Exception:
            logger.error("[TutorBinding] %s: binding to %s not read", user_id[:8], slug, exc_info=True)
            return None
        return user is not None and user.tutor_project == slug

    async def release(self, user_id: str, slug: str) -> bool:
        """The binding cleared when it names `slug` (the project closed). Never raises: a failure is logged, and the
        close stands either way (a call then finds a closed project and runs without it)."""
        try:
            return await self._users.clear_tutor_project(user_id, slug)
        except Exception:
            logger.error("[TutorBinding] %s: binding to %s not released", user_id[:8], slug, exc_info=True)
            return False
