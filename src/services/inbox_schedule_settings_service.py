"""InboxScheduleSettingsService — each owner inbox box's schedule in the owner's own Cabinet Settings (VOICE_NOTES_RFC
§9.10; the rows of Settings → Inbox, one per box).

The boxes are the registered item types this process built, by their policy, in registration order. No store of its
own: a box's schedule is its member of the per-type inbox families at the USER level of the user's profile, resolved over
the levels by the configuration service, as the tick reads it.

- `boxes` — the box ids, in registration order.
- `views(user_id)` — per box, the settings that apply to the user now: resolved field by field over the levels
  (`ConfigurationService.resolve`) with a broken group replaced by the type's built-in (`InboxTypePolicy.effective`),
  as `inbox_schedule_edit.schedule_view` forms them.
- `change(user_id, type_id, body)` — make `body` the box's whole schedule at the USER level
  (`inbox_schedule_edit.schedule_edit`: the chosen schedule's own fields are set, the other schedule's are removed,
  every value checked by its registry declaration), written as one compare-and-set on the user's document against what
  this call read; then the box's new view. A box this process does not serve is refused as `NOT_FOUND`.

It writes only the named box's members of the inbox families and the inbox-wide quiet hours, at the USER level of the
signed-in user: the route hands it `g.user_id`, never a user from the request.
"""
from typing import TYPE_CHECKING, Any, Dict, Mapping, Tuple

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

    def __init__(self, *, users: UserRepository, configuration: "ConfigurationService",
                 policies: Mapping[str, InboxTypePolicy]) -> None:
        self._users = users
        self._configuration = configuration
        self._policies = dict(policies)

    @property
    def boxes(self) -> Tuple[str, ...]:
        """The box ids this service serves, in registration order."""
        return tuple(self._policies)

    async def views(self, user_id: str) -> Dict[str, Dict[str, Any]]:
        """Every box's schedule that applies to the user now, by box id in registration order."""
        return {type_id: await self._view(user_id, type_id) for type_id in self._policies}

    async def change(self, user_id: str, type_id: str, body: Any) -> ScheduleChange:
        if type_id not in self._policies:
            return ScheduleChange(refused=ScheduleChangeRefusal.NOT_FOUND)
        members = self._configuration.built_in.family(INBOX_SCHEDULE.key)
        edit = schedule_edit(type_id, body, members)
        if isinstance(edit, EditRefusal):
            logger.info(f"[InboxSettings] type={type_id} user={user_id[:8]} edit refused: {edit.value}")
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
            logger.warning(f"[InboxSettings] type={type_id} user={user_id[:8]} edit stale: the stored values moved")
            return ScheduleChange(refused=ScheduleChangeRefusal.STALE)
        changed = ", ".join(f"{path}{' removed' if new is UNSET else ''}" for path, (_old, new) in sorted(updates.items()))
        logger.info(f"[InboxSettings] type={type_id} user={user_id[:8]} schedule={body['schedule']} "
                    f"written: {changed or 'nothing'}")
        return ScheduleChange(view=await self._view(user_id, type_id))

    async def _view(self, user_id: str, type_id: str) -> Dict[str, Any]:
        resolved = await self._configuration.resolve(user_id, type_id)
        return schedule_view(self._policies[type_id].effective(resolved))
