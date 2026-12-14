"""OwnerInboxChat: the owner's chat commands and replies of the inbox (VOICE_NOTES_RFC §9.6, §9.7, §10.6).

- `picker`: `$inbox`. The kinds that have pending items as a picker (Slack: checkboxes and an OK button; elsewhere numbered
  rows, answered by a reply "1 3" or the localized "all"); none pending says so.
- `status`: `$inbox status`. Counts per kind and state and each kind's next scheduled run.
- `run_picked`: the confirmed picker. One run over the picked kinds (the items that are pending now, whatever the picker
  showed), one digest, the picker redrawn "processing: ..." and then "done" or "nothing new".
- `answer_reply`: a reply to a digest or a picker, taken by code before any agent turn. A reply to a digest decides by the
  numbers it names: numbers accept (retry on a failed entry), the cabinet word and numbers defer; anything else gets the
  code-written line that names the forms that exist, and nothing is decided. A reply to anything else is not ours (None).

Nothing here is appended to a session or reaches a model (§10.6: unlike a memory review's answer, no pair is stored): every
string is the owner's UI language, written by code. A decision goes through `OwnerInboxDecisions`, so every message that
showed the item is redrawn. Corrections ("N: text") are not part of phase 1 (§16): such a reply gets the form line.
"""
import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Callable, Dict, List, Mapping, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

from ..domain.interactive_binding import InteractiveBinding
from ..domain.interactive_selection import MAX_ROWS, InteractiveSelection, SelectionRow
from ..domain.messaging import MessageRef
from ..domain.owner_inbox import OwnerInboxState
from ..domain.owner_inbox_delivery import PICKER_KEEP, InboxShowing, ShowingKind, ShownEntry, ShownRow
from ..domain.owner_inbox_digest import OWNER_INBOX_PICK_KIND, TYPE_NAMES, ReplyKind, chat_options, parse_digest_reply
from ..domain.owner_inbox_policy import RETRY_OPTION, OptionEffect
from ..domain.owner_inbox_proposal import DecisionKind, InboxSurface
from ..domain.ui_messages import UIMessage
from ..ports.interactive_message_port import InteractiveMessagePort
from ..ports.owner_inbox_delivery_ledger import InboxDeliveryLedger
from ..ports.owner_inbox_item_type_port import InboxItemTypePort
from ..ports.owner_inbox_repository import OwnerInboxRepository
from ..utils.logger import logger

if TYPE_CHECKING:
    from .owner_inbox_decisions import OwnerInboxDecisions
    from .owner_inbox_digest_service import OwnerInboxDigestService, Strings
    from .owner_inbox_service import OwnerInboxService
    from .owner_timezone_resolver import OwnerTimezoneResolver

_STATUS_STATES = frozenset({OwnerInboxState.PENDING, OwnerInboxState.PROPOSED, OwnerInboxState.DEFERRED,
                            OwnerInboxState.FAILED})


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class OwnerInboxChat:
    def __init__(self, service: "OwnerInboxService", store: OwnerInboxRepository,
                 types: Mapping[str, InboxItemTypePort], ledger: InboxDeliveryLedger,
                 decisions: "OwnerInboxDecisions", digests: "OwnerInboxDigestService",
                 interactive: InteractiveMessagePort, owner_zones: "OwnerTimezoneResolver",
                 clock: Callable[[], datetime] = _utcnow) -> None:
        self._service = service
        self._store = store
        self._types = types
        self._ledger = ledger
        self._decisions = decisions
        self._digests = digests
        self._interactive = interactive
        self._owner_zones = owner_zones
        self._clock = clock

    # ------------------------------------------------------------------------------------------------ `$inbox`

    async def picker(self, user_id: str, account_id: str, platform: str, channel_id: str) -> Optional[str]:
        """Post the picker of the kinds with pending items; None when it was posted, else the line to send (nothing
        waits, or the picker could not be posted)."""
        strings = await self._digests.strings(user_id)
        counts = await self._pending_counts(user_id)
        if not counts:
            return strings(UIMessage.OWNER_INBOX_PICKER_NOTHING_WAITING)
        showing_id = uuid.uuid4().hex
        selection = self._selection(strings, showing_id, counts)
        try:
            ref = await self._interactive.post_selection(platform, channel_id, selection)
            await self._ledger.record(InboxShowing(
                showing_id=showing_id, user_id=user_id, account_id=account_id, kind=ShowingKind.PICKER, ref=ref,
                shown_at=self._clock(), purge_after=self._clock() + PICKER_KEEP,
                rows=tuple(ShownRow(number, type_id) for number, (type_id, _) in enumerate(counts, start=1))))
        except Exception as exc:
            logger.error(f"❌ [OwnerInboxChat] user={user_id[:8]} the picker was not posted: {type(exc).__name__}")
            return strings(UIMessage.OWNER_INBOX_UNAVAILABLE)
        return None

    async def status(self, user_id: str, account_id: str) -> str:
        """Counts per kind and state, and each kind's next scheduled run in the owner's zone."""
        strings = await self._digests.strings(user_id)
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
                proposed=tally[OwnerInboxState.PROPOSED], deferred=tally[OwnerInboxState.DEFERRED],
                failed=tally[OwnerInboxState.FAILED], next=when))
        return "\n".join(lines)

    async def picker_selection(self, user_id: str, picker: InboxShowing) -> InteractiveSelection:
        """The picker as it stands now: its rows, the counts as of now."""
        strings = await self._digests.strings(user_id)
        counts = await self._pending_counts(user_id, [row.type_id for row in picker.rows], keep_empty=True)
        return self._selection(strings, picker.showing_id, counts)

    async def run_picked(self, user_id: str, account_id: str, type_ids: Sequence[str], picker: InboxShowing) -> str:
        """Run the picked kinds at once and post one digest; the picker says "processing" then "done" or "nothing new".
        Returns that last line. Never raises."""
        strings = await self._digests.strings(user_id)
        picked = [type_id for type_id in dict.fromkeys(type_ids) if type_id in self._types]
        names = ", ".join(self._type_name(type_id, strings) for type_id in picked)
        selection = await self.picker_selection(user_id, picker)
        await self._show(picker.ref, selection, strings(UIMessage.OWNER_INBOX_PICKER_PROCESSING).format(types=names), False)
        try:
            result = await self._service.run(user_id, picked) if picked else None
            posted = await self._digests.deliver(result) if result is not None else False
            line = strings(UIMessage.OWNER_INBOX_PICKER_DONE if posted else UIMessage.OWNER_INBOX_PICKER_NOTHING_NEW)
        except Exception as exc:
            logger.error(f"❌ [OwnerInboxChat] user={user_id[:8]} the picked run failed: {type(exc).__name__}")
            line = strings(UIMessage.OWNER_INBOX_UNAVAILABLE)
        await self._show(picker.ref, selection, line, False)
        return line

    async def keep_picker(self, user_id: str, picker: InboxShowing, note: str) -> None:
        """Show `note` on the picker and keep its controls (an OK with nothing ticked)."""
        await self._show(picker.ref, await self.picker_selection(user_id, picker), note, True)

    # ------------------------------------------------------------------------------------------------ replies

    async def answer_reply(self, user_id: str, account_id: str, platform: str, channel_id: str, message_id: str,
                           text: str) -> Optional[str]:
        """The answer to a reply to a message of the inbox, or None when the message is not one of its showings (or not
        this user's): the turn then goes on as an ordinary one."""
        showing = await self._ledger.by_message(user_id, MessageRef(platform, channel_id, message_id))
        if showing is None:
            return None
        strings = await self._digests.strings(user_id)
        if showing.kind is ShowingKind.PICKER:
            selection = self._selection(strings, showing.showing_id, [(row.type_id, 0) for row in showing.rows])
            picked = selection.rows_for_reply(text)
            if picked is None:
                return strings(UIMessage.OWNER_INBOX_PICKER_FORM).format(all=strings(UIMessage.OWNER_INBOX_ALL_WORD))
            return await self.run_picked(user_id, account_id, picked, showing)
        cabinet = strings(UIMessage.OWNER_INBOX_CABINET_WORD)
        reply = parse_digest_reply(text, count=len(showing.entries), cabinet_word=cabinet)
        if reply.kind is ReplyKind.UNKNOWN:
            return strings(UIMessage.OWNER_INBOX_REPLY_FORM).format(cabinet=cabinet)
        effect = OptionEffect.ACCEPT if reply.kind is ReplyKind.ACCEPT else OptionEffect.DEFER
        by_number = {entry.number: entry for entry in showing.entries}
        applied: List[int] = []
        stale: List[int] = []
        refused: List[int] = []
        cut: List[int] = []
        for number in reply.numbers:
            entry = by_number[number]
            if entry.cut and not entry.failed and effect is OptionEffect.ACCEPT:
                cut.append(number)      # not shown in full: only the Cabinet takes it
                continue
            option = await self._option_for(entry, effect)
            if option is None:
                refused.append(number)
                continue
            outcome = await self._decisions.decide(entry.item_id, entry.revision, option, InboxSurface.CHAT,
                                                   user_id=user_id)
            {DecisionKind.APPLIED: applied, DecisionKind.STALE: stale, DecisionKind.REFUSED: refused}[outcome.kind].append(
                number)
        lines = [strings(message).format(numbers=", ".join(str(n) for n in numbers), cabinet=cabinet)
                 for message, numbers in ((UIMessage.OWNER_INBOX_REPLY_APPLIED, applied),
                                          (UIMessage.OWNER_INBOX_REPLY_STALE, stale),
                                          (UIMessage.OWNER_INBOX_REPLY_REFUSED, refused),
                                          (UIMessage.OWNER_INBOX_REPLY_CUT, cut)) if numbers]
        return "\n".join(lines)

    async def _option_for(self, entry: ShownEntry, effect: OptionEffect) -> Optional[str]:
        """The decision a number stands for on this entry: retry on a failed entry (its only chat option, no defer), else
        the item's accepting (or deferring) option. An item whose proposal moved on still gets the type's option: the core
        answers stale."""
        if entry.failed:
            return RETRY_OPTION if effect is OptionEffect.ACCEPT else None
        item_type = self._types.get(entry.type_id)
        if item_type is None:
            return None
        invariants = item_type.policy.invariants
        item = await self._store.get(entry.item_id)
        for name in chat_options(item, invariants) if item is not None else ():
            option = invariants.option(name)
            if option is not None and option.effect is effect:
                return name
        return next((o.name for o in invariants.options if o.effect is effect), None)

    # ------------------------------------------------------------------------------------------------ plumbing

    async def _pending_counts(self, user_id: str, only: Optional[Sequence[str]] = None,
                              keep_empty: bool = False) -> List[Tuple[str, int]]:
        """`(type id, pending items)` in registration order, the kinds with none left out unless `keep_empty`."""
        counts: List[Tuple[str, int]] = []
        for type_id in self._types:
            if only is not None and type_id not in only:
                continue
            count = len(await self._store.list_items(user_id, {OwnerInboxState.PENDING}, type_id))
            if count or keep_empty:
                counts.append((type_id, count))
        return counts[:MAX_ROWS]

    def _selection(self, strings: "Strings", showing_id: str, counts: Sequence[Tuple[str, int]]) -> InteractiveSelection:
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
    def _type_name(type_id: str, strings: "Strings") -> str:
        message = TYPE_NAMES.get(type_id)
        return strings(message) if message is not None else type_id
