"""InboxScheduleSettingsService — one owner inbox type's schedule in the owner's own Cabinet Settings (VOICE_NOTES_RFC
§9.10; the "Voice notes" row of Settings → Voice for the voice-note type).

- `view(user_id)` — the settings that apply to the user's type now: resolved field by field over the levels
  (`ConfigurationService.resolve`) with a broken group replaced by the type's built-in (`InboxTypePolicy.effective`),
  as `inbox_schedule_edit.schedule_view` forms them.
- `change(user_id, body)` — make `body` the type's whole schedule at the USER level (`inbox_schedule_edit.schedule_edit`:
  the chosen schedule's own fields are set, the other schedule's are removed, every value checked by its registry
  declaration), written as one compare-and-set on the user's document against what this call read; then the new view.

It writes only this type's members of the inbox families and the inbox-wide quiet hours, at the USER level of the
signed-in user: the route hands it `g.user_id`, never a user from the request.
"""
from typing import TYPE_CHECKING, Any, Dict, Tuple

from ..domain.field_update import UNSET, stored_at
from ..domain.inbox_schedule_edit import (
    EditRefusal, ScheduleChange, ScheduleChangeRefusal, schedule_edit, schedule_view,
)
from ..domain.owner_inbox_policy import InboxTypePolicy
from ..domain.setting_registry import INBOX_SCHEDULE
from ..ports.user_repository import UserRepository
from ..utils.logger import logger

if TYPE_CHECKING:
    from .configuration_service import ConfigurationService


class InboxScheduleSettingsService:

    def __init__(self, *, users: UserRepository, configuration: "ConfigurationService", type_id: str,
                 policy: InboxTypePolicy) -> None:
        self._users = users
        self._configuration = configuration
        self._type_id = type_id
        self._policy = policy

    async def view(self, user_id: str) -> Dict[str, Any]:
        resolved = await self._configuration.resolve(user_id, self._type_id)
        return schedule_view(self._policy.effective(resolved))

    async def change(self, user_id: str, body: Any) -> ScheduleChange:
        members = self._configuration.built_in.family(INBOX_SCHEDULE.key)
        edit = schedule_edit(self._type_id, body, members)
        if isinstance(edit, EditRefusal):
            logger.info(f"[InboxSettings] type={self._type_id} user={user_id[:8]} edit refused: {edit.value}")
            return ScheduleChange(invalid=edit)
        user = await self._users.get_user(user_id)
        if user is None:
            return ScheduleChange(refused=ScheduleChangeRefusal.NOT_FOUND)
        stored = user.model_dump()
        updates: Dict[str, Tuple[Any, Any]] = {}
        for path, new in edit.user_paths().items():
            old = stored_at(stored, path)
            if (new is UNSET and old is None) or new == old:
                continue
            updates[path] = (old, new)
        if updates and not await self._users.compare_and_set_fields(user_id, updates):
            logger.warning(f"[InboxSettings] type={self._type_id} user={user_id[:8]} edit stale: the stored values moved")
            return ScheduleChange(refused=ScheduleChangeRefusal.STALE)
        changed = ", ".join(f"{path}{' removed' if new is UNSET else ''}" for path, (_old, new) in sorted(updates.items()))
        logger.info(f"[InboxSettings] type={self._type_id} user={user_id[:8]} schedule={body['schedule']} "
                    f"written: {changed or 'nothing'}")
        return ScheduleChange(view=await self.view(user_id))
