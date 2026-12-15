"""
The text of a drive-note erase request and the history lines of a note item (docs/10_rfcs/DRIVE_FILE_NOTES_RFC.md §4.8,
§4.9). A note receipt is no longer posted to the chat (decisions/chat_carries_conversation_only.md); only the erase
request, a call to action, is.

One pure renderer for every path that posts an erase request — ConversationHandler on a chat turn,
UserNotificationService on a call with Lelik, the `$drive-notes erase` commands — so the paths cannot drift. Input is
the DeliveryItem's data (`EraseRequestReceipt.delivery_data()`) and a lookup of localized UI strings
(`LocalizationPort.get_ui_string` bound to the owner's language).

Public interface:
    Strings = Callable[[UIMessage], str]
    render_drive_note_erase(data, strings) -> tuple[str, str]  the `drive_note_erase` request line, and the command alone
    render_drive_note_erased(erased, left, strings) -> str     the reply to a pasted erase code (S3's command)
    drive_note_call_event(item_type, data) -> str               the user turn of the history pair a call's post appends
    drive_note_late_event(item_type, data) -> str               the same for a late receipt on a chat turn
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Mapping, Optional, Tuple

from .drive_note import DRIVE_NOTE_ERASE_DELIVERY, ERASE_CODE_TTL, ERASE_SCOPE_ALL
from .ui_messages import UIMessage

Strings = Callable[[UIMessage], str]

_CALL_VERBS: Dict[str, str] = {"set": "saved", "clear": "removed", "restore": "restored by an undo"}

def _place(data: Mapping[str, Any], strings: Optional[Strings] = None) -> str:
    """Where the note is: the file's last known path, else its ref (a note with no snapshot). A whole-drive note
    (`drive`, §11.10) is `drive <name>` — localized when `strings` is given (the erase request), English in the history lines."""
    if data.get("drive") and data.get("path"):
        template = strings(UIMessage.DRIVE_NOTE_ON_DRIVE) if strings is not None else "drive {name}"
        return template.format(name=data["path"])
    return str(data.get("path") or data.get("ref") or data.get("note_ref") or "?")


def render_drive_note_erase(data: Mapping[str, Any], strings: Strings) -> Tuple[str, str]:
    """An erase request (§4.8): the line with the path and the version count (or the note count, for erase-all), and
    the command alone as a second message, the easiest thing to copy and paste back."""
    minutes = int(ERASE_CODE_TTL.total_seconds() // 60)
    if data.get("scope") == ERASE_SCOPE_ALL:
        line = strings(UIMessage.DRIVE_NOTE_ERASE_ALL_REQUEST).format(count=data.get("note_count") or 0,
                                                                     minutes=minutes)
    else:
        line = strings(UIMessage.DRIVE_NOTE_ERASE_REQUEST).format(path=_place(data, strings),
                                                                 versions=data.get("version_count") or 0,
                                                                 minutes=minutes)
    return line, f"`{data.get('command') or ''}`"


def render_drive_note_erased(erased: int, left: int, strings: Strings, scope: str = "") -> str:
    """The reply to a pasted erase code: the count erased, or — a partial erase — how many are left (the core's
    CONFLICT refusal detail `erased` / `left` / `scope`): after an erase-all the owner sends the command again (Smart
    cannot erase every note), after one note's erase he asks for it again."""
    if left:
        message = UIMessage.DRIVE_NOTE_ERASE_ALL_PARTIAL if scope == ERASE_SCOPE_ALL else UIMessage.DRIVE_NOTE_ERASE_PARTIAL
        return strings(message).format(erased=erased, left=left)
    return strings(UIMessage.DRIVE_NOTE_ERASED).format(count=erased)


def drive_note_call_event(item_type: str, data: Mapping[str, Any]) -> str:
    """The user turn of the history pair a receipt posted from a call appends (§4.9), so "undo that" later in the chat
    resolves the ref. Never carries the note's text or an erase code."""
    if item_type == DRIVE_NOTE_ERASE_DELIVERY:
        what = "all drive notes" if data.get("scope") == ERASE_SCOPE_ALL else f"the drive note on {_place(data)}"
        return (f"[System: during a call with Lelik, the owner asked to erase the history of {what}; the confirmation "
                "command was posted to the chat]")
    ref = data.get("ref") or data.get("note_ref") or ""
    verb = _CALL_VERBS.get(str(data.get("action") or ""), "saved")
    return (f"[System: drive note {verb} during a call with Lelik: {_place(data)} "
            f"ref={ref} v{data.get('version') or 0}]")


def drive_note_late_event(item_type: str, data: Mapping[str, Any]) -> str:
    """The user turn of the history pair a LATE receipt on a chat turn appends (design Δ10): the write landed after the
    answer was built, so the turn's `drive_note_context` never carried the ref; this line does, in chat wording. Never
    carries the note's text or an erase code."""
    if item_type == DRIVE_NOTE_ERASE_DELIVERY:
        what = "all drive notes" if data.get("scope") == ERASE_SCOPE_ALL else f"the drive note on {_place(data)}"
        return (f"[System: the owner asked to erase the history of {what}; the confirmation command was posted to the "
                "chat after the answer]")
    ref = data.get("ref") or data.get("note_ref") or ""
    verb = _CALL_VERBS.get(str(data.get("action") or ""), "saved")
    return (f"[System: drive note {verb} after the answer was sent: {_place(data)} "
            f"ref={ref} v{data.get('version') or 0}]")


def drive_note_call_posted(item_type: str, data: Mapping[str, Any]) -> str:
    """The model turn of that history pair: a neutral line saying what was posted (an erase request) or recorded (a
    note receipt, which is not posted), never the receipt (final review L-I2, C-I1): the consolidator reads a model
    message's `text`, and an erase cannot scrub chat history, so the note's words never enter session history at
    all."""
    if item_type == DRIVE_NOTE_ERASE_DELIVERY:
        return "[drive note erase request posted to the chat]"
    return f"[drive note receipt recorded, not posted: {_place(data)} v{data.get('version') or 0}]"


__all__ = [
    "Strings", "drive_note_call_event", "drive_note_call_posted", "drive_note_late_event",
    "render_drive_note_erase", "render_drive_note_erased",
]
