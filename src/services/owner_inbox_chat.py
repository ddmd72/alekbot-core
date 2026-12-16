"""OwnerInboxChat: the owner's chat commands of the inbox (VOICE_NOTES_RFC §9.7).

- `picker`: `$inbox`. The kinds that have new (pending) items, only a kind whose hand-over wakes the bot (`wakes_bot`), as
  a picker (Slack: checkboxes and an OK button; elsewhere numbered rows, answered by a reply "1 3" or the localized
  "all"); none pending says so.
- `status`: `$inbox status`. Per kind: the new and the failed items, and the next scheduled run.
- `run_picked`: the confirmed picker. Each picked kind that has new items gets its run **queued**
  (`OwnerInboxService.process_now`), never run in the chat request: a run hands the items to a whole turn of the bot,
  which must not nest in the owner's own turn nor lose its CPU once the request answers (repo trap). The picker is
  redrawn with a code-written line that the bot will go through them in this chat now (or that nothing is new).
- `answer_reply`: a reply to a picker (Telegram), taken by code before any agent turn; a reply to anything else is not
  ours (None).

Nothing here is appended to a session or reaches a model: every string is the owner's UI language, written by code.
"""
import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Callable, Dict, List, Mapping, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

from ..domain.interactive_binding import InteractiveBinding
from ..domain.interactive_selection import MAX_ROWS, InteractiveSelection, SelectionRow
from ..domain.messaging import MessageRef
from ..domain.owner_inbox import OwnerInboxState
from ..domain.owner_inbox_delivery import OWNER_INBOX_PICK_KIND, PICKER_KEEP, TYPE_NAMES, InboxShowing, ShownRow
from ..domain.ui_messages import UIMessage
from ..ports.interactive_message_port import InteractiveMessagePort
from ..ports.owner_inbox_delivery_ledger import InboxDeliveryLedger
from ..ports.owner_inbox_item_type_port import InboxItemTypePort
from ..ports.owner_inbox_repository import OwnerInboxRepository
from ..utils.logger import logger

if TYPE_CHECKING:
    from .owner_inbox_service import OwnerInboxService
    from .owner_timezone_resolver import OwnerTimezoneResolver
    from .user_notification_service import UserNotificationService

Strings = Callable[[UIMessage], str]
_STATUS_STATES = frozenset({OwnerInboxState.PENDING, OwnerInboxState.FAILED})


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class OwnerInboxChat:
    def __init__(self, service: "OwnerInboxService", store: OwnerInboxRepository,
                 types: Mapping[str, InboxItemTypePort], ledger: InboxDeliveryLedger,
                 notifications: "UserNotificationService", interactive: InteractiveMessagePort,
                 owner_zones: "OwnerTimezoneResolver", clock: Callable[[], datetime] = _utcnow) -> None:
        self._service = service
        self._store = store
        self._types = types
        self._ledger = ledger
        self._notifications = notifications
        self._interactive = interactive
        self._owner_zones = owner_zones
        self._clock = clock

    async def strings(self, user_id: str) -> Strings:
        """The owner's UI strings (his language, never the message's). Without localization a string is its key."""
        lookup = await self._notifications.ui_strings(user_id)
        return lookup if lookup is not None else (lambda message: message.value)

    # ------------------------------------------------------------------------------------------------ `$inbox`

    async def picker(self, user_id: str, account_id: str, platform: str, channel_id: str) -> Optional[str]:
        """Post the picker of the kinds with new items; None when it was posted, else the line to send (nothing
        waits, or the picker could not be posted)."""
        strings = await self.strings(user_id)
        counts = await self._pending_counts(user_id)
        if not counts:
            return strings(UIMessage.OWNER_INBOX_PICKER_NOTHING_WAITING)
        showing_id = uuid.uuid4().hex
        selection = self._selection(strings, showing_id, counts)
        try:
            ref = await self._interactive.post_selection(platform, channel_id, selection)
            shown_at = self._clock()
            await self._ledger.record(InboxShowing(
                showing_id=showing_id, user_id=user_id, account_id=account_id, ref=ref, shown_at=shown_at,
                purge_after=shown_at + PICKER_KEEP,
                rows=tuple(ShownRow(number, type_id) for number, (type_id, _) in enumerate(counts, start=1))))
        except Exception as exc:
            logger.error(f"❌ [OwnerInboxChat] user={user_id[:8]} the picker was not posted: {type(exc).__name__}")
            return strings(UIMessage.OWNER_INBOX_UNAVAILABLE)
        return None

    async def status(self, user_id: str, account_id: str) -> str:
        """Per kind: the new and the failed items, and the next scheduled run in the owner's zone."""
        strings = await self.strings(user_id)
        if not self._types:
            return strings(UIMessage.OWNER_INBOX_STATUS_NONE)
        tz = ZoneInfo((await self._owner_zones.resolve(account_id)).zone)
        lines: List[str] = []
        for type_id in self._types:
            tally: Dict[OwnerInboxState, int] = {state: 0 for state in _STATUS_STATES}
            for item in await self._store.list_items(user_id, _STATUS_STATES, type_id):
                tally[item.state] += 1
            schedule = await self._store.schedule(user_id, type_id)
            due = schedule.due_at if schedule is not None else None
            when = due.astimezone(tz).strftime("%Y-%m-%d %H:%M") if due is not None else strings(
                UIMessage.OWNER_INBOX_STATUS_NO_RUN)
            lines.append(strings(UIMessage.OWNER_INBOX_STATUS_LINE).format(
                type=self._type_name(type_id, strings), pending=tally[OwnerInboxState.PENDING],
                failed=tally[OwnerInboxState.FAILED], next=when))
        return "\n".join(lines)

    async def picker_selection(self, user_id: str, picker: InboxShowing) -> InteractiveSelection:
        """The picker as it stands now: its rows, the counts as of now."""
        strings = await self.strings(user_id)
        counts = await self._pending_counts(user_id, [row.type_id for row in picker.rows], keep_empty=True)
        return self._selection(strings, picker.showing_id, counts)

    async def run_picked(self, user_id: str, account_id: str, type_ids: Sequence[str], picker: InboxShowing) -> str:
        """Queue the run of each picked kind that has new items; the picker says the bot will go through them now, or
        that nothing is new, or that the inbox is unavailable when a run could not be queued. Returns that line. Never
        raises."""
        strings = await self.strings(user_id)
        picked = [type_id for type_id in dict.fromkeys(type_ids) if type_id in self._types]
        selection = await self.picker_selection(user_id, picker)
        try:
            waiting = [type_id for type_id in picked
                       if await self._store.list_items(user_id, {OwnerInboxState.PENDING}, type_id, limit=1)]
            queued = [type_id for type_id in waiting if await self._service.process_now(user_id, type_id)]
            if len(queued) < len(waiting):
                line = strings(UIMessage.OWNER_INBOX_UNAVAILABLE)
            elif queued:
                names = ", ".join(self._type_name(type_id, strings) for type_id in queued)
                line = strings(UIMessage.OWNER_INBOX_PICKER_QUEUED).format(types=names)
            else:
                line = strings(UIMessage.OWNER_INBOX_PICKER_NOTHING_NEW)
        except Exception as exc:
            logger.error(f"❌ [OwnerInboxChat] user={user_id[:8]} the picked runs were not queued: {type(exc).__name__}")
            line = strings(UIMessage.OWNER_INBOX_UNAVAILABLE)
        await self._show(picker.ref, selection, line, False)
        return line

    async def keep_picker(self, user_id: str, picker: InboxShowing, note: str) -> None:
        """Show `note` on the picker and keep its controls (an OK with nothing ticked)."""
        await self._show(picker.ref, await self.picker_selection(user_id, picker), note, True)

    # ------------------------------------------------------------------------------------------------ replies

    async def answer_reply(self, user_id: str, account_id: str, platform: str, channel_id: str, message_id: str,
                           text: str) -> Optional[str]:
        """The answer to a reply to a picker, or None when the message is not one of this user's pickers: the turn then
        goes on as an ordinary one."""
        picker = await self._ledger.by_message(user_id, MessageRef(platform, channel_id, message_id))
        if picker is None:
            return None
        strings = await self.strings(user_id)
        selection = self._selection(strings, picker.showing_id, [(row.type_id, 0) for row in picker.rows])
        picked = selection.rows_for_reply(text)
        if picked is None:
            return strings(UIMessage.OWNER_INBOX_PICKER_FORM).format(all=strings(UIMessage.OWNER_INBOX_ALL_WORD))
        return await self.run_picked(user_id, account_id, picked, picker)

    # ------------------------------------------------------------------------------------------------ plumbing

    async def _pending_counts(self, user_id: str, only: Optional[Sequence[str]] = None,
                              keep_empty: bool = False) -> List[Tuple[str, int]]:
        """`(type id, pending items)` in registration order, the kinds with none left out unless `keep_empty`."""
        counts: List[Tuple[str, int]] = []
        for type_id, item_type in self._types.items():
            if (only is not None and type_id not in only) or not item_type.policy.invariants.wakes_bot:
                continue                    # `$inbox` asks the bot to go through items: a type that never wakes it is not offered
            count = len(await self._store.list_items(user_id, {OwnerInboxState.PENDING}, type_id))
            if count or keep_empty:
                counts.append((type_id, count))
        return counts[:MAX_ROWS]

    def _selection(self, strings: Strings, showing_id: str, counts: Sequence[Tuple[str, int]]) -> InteractiveSelection:
        all_word = strings(UIMessage.OWNER_INBOX_ALL_WORD)
        return InteractiveSelection(
            prompt=strings(UIMessage.OWNER_INBOX_PICKER_PROMPT),
            rows=tuple(SelectionRow(id=type_id, label=f"{self._type_name(type_id, strings)} ({count})")
                       for type_id, count in counts),
            confirm_label=strings(UIMessage.OWNER_INBOX_PICKER_OK_LABEL),
            binding=InteractiveBinding(kind=OWNER_INBOX_PICK_KIND, id=showing_id),
            reply_hint=strings(UIMessage.OWNER_INBOX_PICKER_PLAIN_HINT).format(all=all_word), all_word=all_word)

    async def _show(self, ref: MessageRef, selection: InteractiveSelection, note: str, keep_controls: bool) -> None:
        try:
            await self._interactive.show_selection(ref, selection, note, keep_controls)
        except Exception as exc:
            logger.error(f"❌ [OwnerInboxChat] the picker was not redrawn: {type(exc).__name__}")

    @staticmethod
    def _type_name(type_id: str, strings: Strings) -> str:
        message = TYPE_NAMES.get(type_id)
        return strings(message) if message is not None else type_id
