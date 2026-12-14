from typing import Protocol

from ..domain.owner_inbox_policy import InboxSettings


class InboxSettingsPort(Protocol):
    """One type's owner inbox settings for one user, resolved field by field (VOICE_NOTES_RFC §9.10): the most specific
    level that sets each field (USER, else SYSTEM, else the type's built-in), the inbox-wide `quiet_hours` and
    `digest_max_items` included. A stored value outside its declaration is skipped by the resolver, so every field
    arrives in range; the cross-field checks run after (`InboxTypePolicy.effective`). Read fresh on every call, so an
    edit applies at the next tick. The settings unit implements it on `ConfigurationService`."""

    async def resolve(self, user_id: str, type_id: str) -> InboxSettings:
        ...
