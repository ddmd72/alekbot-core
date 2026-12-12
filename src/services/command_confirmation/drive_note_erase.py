"""DriveNoteEraseConfirmation — `$drive-notes erase CODE`, `$drive-notes erase-all CODE` and their confirm button
(DRIVE_FILE_NOTES_RFC §4.8, decision `confirm_command_button.md`).

`DriveNoteService.erase` redeems the code (once: it is spent on redemption) and erases the notes of that request. A code
is the owner's own (stored under his user id) and expires after ERASE_CODE_TTL. Answers:
- erased: the count (`render_drive_note_erased`), the button gone;
- a partial erase (CONFLICT): how many are left, the button gone (the code is spent; the owner asks again);
- no such request (wrong, expired, used or someone else's code): `DRIVE_NOTES_NO_SUCH_REQUEST`, the button gone;
- any other refusal (no erase store wired) or an unexpected error (logged): `DRIVE_NOTES_UNAVAILABLE`, the button kept.
"""
from typing import TYPE_CHECKING, Callable, Optional, Tuple

from ...domain.confirm_command import DRIVE_NOTES_ERASE, DRIVE_NOTES_ERASE_ALL, ConfirmationResult, Family
from ...domain.drive_note import DriveNoteRefused, NoteRefusal
from ...domain.drive_note_receipt import render_drive_note_erased
from ...domain.ui_messages import UIMessage
from ...ports.command_confirmation_port import CommandConfirmationPort
from ...utils.logger import logger

if TYPE_CHECKING:
    from ..drive_note_service import DriveNoteService


class DriveNoteEraseConfirmation(CommandConfirmationPort):

    def __init__(self, notes: "DriveNoteService") -> None:
        self._notes = notes

    @property
    def families(self) -> Tuple[Family, ...]:
        return (DRIVE_NOTES_ERASE, DRIVE_NOTES_ERASE_ALL)

    async def confirm(
        self, user_id: str, account_id: str, code: str, session_id: str, strings: Callable[[UIMessage], str],
        channel_id: Optional[str] = None,
    ) -> ConfirmationResult:
        try:
            count = await self._notes.erase(user_id, code)
        except DriveNoteRefused as e:
            logger.info("ℹ️ [DriveNoteErase] erase refused for user %s: %s", user_id[:8], e.reason.value)
            if e.reason is NoteRefusal.CONFLICT:
                return ConfirmationResult(render_drive_note_erased(
                    int(e.detail.get("erased", 0)), int(e.detail.get("left", 0)), strings,
                    str(e.detail.get("scope") or "")))
            if e.reason is NoteRefusal.NO_SUCH_ERASE_REQUEST:
                return ConfirmationResult(strings(UIMessage.DRIVE_NOTES_NO_SUCH_REQUEST))
            return ConfirmationResult(strings(UIMessage.DRIVE_NOTES_UNAVAILABLE), keep_button=True)
        except Exception as e:
            logger.error("❌ [DriveNoteErase] erase failed for user %s: %s", user_id[:8], e, exc_info=True)
            return ConfirmationResult(strings(UIMessage.DRIVE_NOTES_UNAVAILABLE), keep_button=True)
        return ConfirmationResult(render_drive_note_erased(count, 0, strings))
