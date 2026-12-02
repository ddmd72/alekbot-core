"""ProjectCloseReminders — after the owner's close of a project, the reminders it still has are listed in his primary
chat (`domain/project_close_reminders.py`: why, and the shape of the history pair).

The close changes none of them. This reads the owner's active reminders, keeps the project's own
(`AgentNote.project_slug`), phrases each one's next firing in his zone and its repetition, and hands them to
`UserNotificationService.post_closed_project_reminders`, which posts the message and stores the pair. A project with no
open reminder gets no message. Never raises: the close stands whatever happens here (failures are logged).
"""
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Callable, Optional
from zoneinfo import ZoneInfo

from ..domain.project_close_reminders import close_reminder, open_reminders_of
from ..ports.agent_note_port import AgentNotePort
from ..ports.recurrence_port import RecurrencePort
from ..ports.user_repository import UserRepository
from ..utils.logger import logger

if TYPE_CHECKING:
    from .user_notification_service import UserNotificationService


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ProjectCloseReminders:
    """See the module docstring."""

    def __init__(self, *, notes: AgentNotePort, users: UserRepository, recurrence: Optional[RecurrencePort],
                 notifier: "UserNotificationService", clock: Callable[[], datetime] = _utcnow) -> None:
        self._notes = notes
        self._users = users
        self._recurrence = recurrence
        self._notifier = notifier
        self._clock = clock

    async def tell(self, user_id: str, slug: str) -> bool:
        """List the open reminders of the closed project `slug` in the owner's primary chat; True when posted."""
        try:
            notes = open_reminders_of(await self._notes.list_active_notes(user_id, as_of=self._clock()), slug)
            if not notes:
                logger.info("[ProjectClose] %s of %s has no open reminder; nothing posted", slug, user_id[:8])
                return False
            zone = await self._zone(user_id)
            describe = self._recurrence.describe if self._recurrence is not None else None
            reminders = [close_reminder(n, zone, describe) for n in notes]
            return await self._notifier.post_closed_project_reminders(user_id, slug, reminders)
        except Exception:
            logger.error("[ProjectClose] open reminders of closed %s not told to %s", slug, user_id[:8], exc_info=True)
            return False

    async def _zone(self, user_id: str) -> ZoneInfo:
        """The owner's zone; UTC when his profile or its zone cannot be read (logged)."""
        try:
            user = await self._users.get_user(user_id)
            return ZoneInfo(user.config.timezone if user is not None and user.config.timezone else "UTC")
        except Exception:
            logger.warning("[ProjectClose] zone of %s unreadable; reminders listed in UTC", user_id[:8], exc_info=True)
            return ZoneInfo("UTC")
