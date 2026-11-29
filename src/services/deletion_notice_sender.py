"""DeletionNoticeSender — the user's one chat notice that a disconnected mailbox or drive is deleted in 24 hours
(`decisions/disconnect_purge_24h.md`), for `DataPurgeWindowService`.

The text is a fixed UI string in the user's UI language (`DATA_DELETION_NOTICE` with `what` and `hours`), sent
literally (`notify_raw(literal=True)`: never through the formatter). The caller's flag goes up before the send and comes
down only when nothing can have been sent, the rule of every once-per-transition notice here.

Public interface:
    DeletionNoticeSender(users, notifier, localization, language=None)
    await send(user_id, hours, what, fields, flag) -> int     1 when delivered
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, Optional

from ..domain.language import LanguageCode
from ..domain.ui_messages import UIMessage
from ..ports.user_repository import UserRepository
from ..utils.logger import logger

if TYPE_CHECKING:
    from ..ports.language_service_port import LanguageServicePort
    from .localization_service import LocalizationService
    from .user_notification_service import UserNotificationService


class DeletionNoticeSender:
    def __init__(self, users: UserRepository, notifier: "UserNotificationService",
                 localization: "LocalizationService", language: Optional["LanguageServicePort"] = None) -> None:
        self._users = users
        self._notifier = notifier
        self._localization = localization
        self._language = language

    async def send(self, user_id: str, hours: int, what: UIMessage, fields: Dict[str, str],
                   flag: Callable[[bool], Awaitable[Any]]) -> int:
        profile = await self._users.get_user(user_id)
        if profile is None:
            return 0
        lang = await self._ui_language(user_id)
        text = self._localization.get_ui_string(lang, UIMessage.DATA_DELETION_NOTICE).format(
            what=self._localization.get_ui_string(lang, what).format(**fields), hours=hours)
        await flag(True)
        try:
            sent = await self._notifier.notify_raw(user_id, profile.account_id or "", text, literal=True)
        except Exception:
            await flag(False)
            raise
        if not sent:
            await flag(False)
            return 0
        return 1

    async def _ui_language(self, user_id: str) -> LanguageCode:
        if self._language is None:
            return LanguageCode.EN
        try:
            return await self._language.resolve_ui_language(user_id)
        except Exception:
            logger.warning(f"[PurgeWindow] UI language lookup failed for {user_id[:8]}", exc_info=True)
            return LanguageCode.EN
