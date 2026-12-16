"""OwnerInboxSkillSeed: an owner inbox type's default skill, given to the user once (VOICE_NOTES_RFC §10.2 step 3).

A type whose items the bot works through with a skill (the voice notes' `voice-notes`, an envelope box's own) seeds that
skill at the user's first prepared item: `SkillService.seed` writes it only when the user has no skill of that name,
and the `(user, type)` schedule state's marker `skill_seeded_at` is then set by a precondition write, so a skill the
owner later deleted is not restored and concurrent first prepares write it once. A refusal (the cap, the security
check) is marked with its reason and never blocks the item; a backend failure is logged, leaves the marker unset and the
item prepared: the next item retries. Moved out of the voice note type so every such type seeds the same way.
"""
from datetime import datetime
from typing import TYPE_CHECKING, Callable

from ..domain.owner_inbox import OwnerInboxItem
from ..domain.skill import Skill, SkillSeedOutcome
from ..ports.owner_inbox_repository import OwnerInboxRepository
from ..utils.logger import logger

if TYPE_CHECKING:
    from .skill_service import SkillService


class OwnerInboxSkillSeed:
    def __init__(self, *, skills: "SkillService", schedules: OwnerInboxRepository,
                 clock: Callable[[], datetime]) -> None:
        self._skills = skills
        self._schedules = schedules
        self._clock = clock

    async def once(self, item: OwnerInboxItem, skill: Skill, *, log_tag: str) -> None:
        """Seed `skill` for the item's user unless the type's marker says it was seeded; never raises. `log_tag` names
        the type in the log lines (`VoiceNote`, `InboxSecretary`)."""
        user = item.user_id
        try:
            state = await self._schedules.schedule(user, item.type_id)
            if state is not None and state.skill_seeded_at is not None:
                return
            result = await self._skills.seed(user, item.account_id, skill)
            refusal = result.reason if result.outcome is SkillSeedOutcome.REFUSED else None
            marked = await self._schedules.mark_skill_seeded(user, item.type_id, self._clock(), refusal)
            logger.info(f"[{log_tag}] user={user[:8]} skill seed {result.outcome.value}, marker "
                        f"{'set' if marked else 'already set or no schedule'}")
        except Exception as exc:     # a backend failure must not fail the item: the marker stays unset, the next retries
            logger.error(f"❌ [{log_tag}] user={user[:8]} skill seed failed and is retried at the next item: "
                         f"{type(exc).__name__}: {exc}")
