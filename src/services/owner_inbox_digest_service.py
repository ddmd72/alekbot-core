"""OwnerInboxDigestService: the owner inbox's digest, the one literal message that shows a run's proposed items in the
owner's primary chat (VOICE_NOTES_RFC §9.6, §10.6).

- `deliver_run(result)` is the delivery hook the `owner_inbox_process` runner awaits after a run: one digest per run, the
  proposed items of the types whose detail is `full` numbered and grouped by type, a `summary_only` type as one count line,
  and every failed item not yet shown as failed since it failed (a failure shows once, with Retry only). At most
  `digest_max_items` items are shown with their text; the rest become "and N more in the Cabinet". The digest is
  posted through the notification service (the primary chat rule) and recorded in the delivery ledger with its numbered
  entries, so a reply can be matched to it and a decision from any surface can redraw it.
- `redraw(item_id)` rebuilds every message that showed the item from the items as they are now: an entry that was decided,
  replaced or purged shows that outcome in place of its options, the others keep theirs.

The digest is never written to a chat history or a model's context: it is posted and edited as literal rich content. Quiet
hours are the core's (a scheduled run is moved out of them); this service posts when the run that produced the digest ends.
Nothing here raises: a lost digest leaves its items proposed, visible in the Cabinet; logs carry ids and class names only.
"""
import uuid
from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Callable, Dict, List, Mapping, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

from ..domain.messaging import RichContent
from ..domain.owner_inbox import InboxRunResult, OwnerInboxItem, OwnerInboxState
from ..domain.owner_inbox_delivery import InboxShowing, ShowingKind, ShownEntry
from ..domain.owner_inbox_digest import (
    DIGEST_CONTENT_TYPE,
    OPTION_LABEL_MESSAGES,
    OUTCOME_MESSAGES,
    TYPE_NAMES,
    DigestEntry,
    DigestOption,
    InboxDigest,
    OutcomeKind,
    chat_options,
    entry_outcome,
    number_entries,
)
from ..domain.owner_inbox_policy import RETRY_OPTION, ChatDetail, OptionEffect
from ..domain.ui_messages import UIMessage
from ..ports.owner_inbox_delivery_ledger import InboxDeliveryLedger
from ..ports.owner_inbox_item_type_port import InboxItemTypePort
from ..ports.owner_inbox_repository import OwnerInboxRepository
from ..ports.owner_inbox_settings_port import InboxSettingsPort
from ..utils.logger import logger

if TYPE_CHECKING:
    from .owner_inbox_showing_purge import OwnerInboxShowingPurge
    from .owner_timezone_resolver import OwnerTimezoneResolver
    from .user_notification_service import UserNotificationService

Strings = Callable[[UIMessage], str]
FALLBACK_CHARS = 3000       # the fallback text of the posted content (notifications, clients without rich support)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class OwnerInboxDigestService:
    def __init__(self, store: OwnerInboxRepository, types: Mapping[str, InboxItemTypePort], ledger: InboxDeliveryLedger,
                 settings: InboxSettingsPort, owner_zones: "OwnerTimezoneResolver",
                 notifications: "UserNotificationService", cabinet_url: str, purge: "OwnerInboxShowingPurge",
                 clock: Callable[[], datetime] = _utcnow) -> None:
        self._store = store
        self._types = types
        self._ledger = ledger
        self._settings = settings
        self._owner_zones = owner_zones
        self._notifications = notifications
        self._cabinet_url = cabinet_url
        self._purge = purge
        self._clock = clock

    # ------------------------------------------------------------------------------------------------ public

    async def strings(self, user_id: str) -> Strings:
        """The owner's UI strings (his language, never the message's). Without localization a string is its key."""
        lookup = await self._notifications.ui_strings(user_id)
        return lookup if lookup is not None else (lambda message: message.value)

    async def deliver_run(self, result: InboxRunResult) -> None:
        """The hook of the `owner_inbox_process` runner: `deliver`, with the answer dropped."""
        await self.deliver(result)

    async def deliver(self, result: InboxRunResult) -> bool:
        """Post the run's digest and record it. True when a digest was posted; False when there was nothing to show, no
        channel to post to, or an error (logged)."""
        try:
            return await self._deliver(result)
        except Exception as exc:
            logger.error(f"❌ [OwnerInboxDigest] user={result.user_id[:8]} the digest was not delivered: "
                         f"{type(exc).__name__}")
            return False

    async def redraw(self, item_id: str) -> None:
        """Redraw every message that showed the item. A message that cannot be updated is logged and left."""
        try:
            showings = await self._ledger.showing_item(item_id)
        except Exception as exc:
            logger.error(f"❌ [OwnerInboxDigest] id={item_id[:8]} the showings were not read: {type(exc).__name__}")
            return
        for showing in showings:
            try:
                await self._redraw(showing)
            except Exception as exc:
                logger.error(f"❌ [OwnerInboxDigest] id={item_id[:8]} showing={showing.showing_id[:8]} not redrawn: "
                             f"{type(exc).__name__}")

    # ------------------------------------------------------------------------------------------------ delivery

    async def _deliver(self, result: InboxRunResult) -> bool:
        user_id = result.user_id
        shown, summary_counts = await self._items_to_show(result)
        if not shown and not summary_counts:
            return False
        strings = await self.strings(user_id)
        first = (shown or list(result.proposed))[0]       # summary counts come from proposed items, so one exists
        limit = (await self._settings.resolve(user_id, first.type_id)).digest_max_items
        numbered = number_entries(shown)
        kept, rest = numbered[:limit], numbered[limit:]
        account_id = first.account_id
        tz = await self._zone(account_id)
        today = self._clock().astimezone(tz).date()
        entries = [await self._entry(number, item.type_id, item.revision, item.item_id, item.state is OwnerInboxState.FAILED,
                                     item, strings, tz, today) for number, item in kept]
        summary_lines = tuple(strings(UIMessage.OWNER_INBOX_SUMMARY_LINE).format(
            count=count, type=self._type_name(type_id, strings), url=self._cabinet_url)
            for type_id, count in summary_counts.items())
        more = strings(UIMessage.OWNER_INBOX_MORE_LINE).format(count=len(rest), url=self._cabinet_url) if rest else ""
        header_count = len(entries) + sum(summary_counts.values()) + len(rest)
        digest = self._digest(strings, header_count, entries, summary_lines, more)
        ref = await self._notifications.post_rich_content(user_id, self._content(digest))
        if ref is None:
            return False
        shown_at = self._clock()
        cut = digest.cut_numbers(ref.platform)
        try:
            await self._ledger.record(InboxShowing(
                showing_id=uuid.uuid4().hex, user_id=user_id, account_id=account_id, kind=ShowingKind.DIGEST, ref=ref,
                shown_at=shown_at, header_count=header_count, summary_lines=summary_lines, more_line=more,
                entries=tuple(ShownEntry(number, item.item_id, item.revision, item.type_id,
                                         item.state is OwnerInboxState.FAILED, number in cut) for number, item in kept),
            ))
        except Exception as exc:
            logger.error(f"❌ [OwnerInboxDigest] user={user_id[:8]} the digest was posted but not recorded: "
                         f"{type(exc).__name__}")
        logger.info(f"[OwnerInboxDigest] user={user_id[:8]} posted entries={len(entries)} summaries={len(summary_lines)} "
                    f"more={len(rest)}")
        return True

    async def _items_to_show(self, result: InboxRunResult) -> Tuple[List[OwnerInboxItem], Dict[str, int]]:
        """The items that get a numbered entry (proposed items of the `full` types, every failed item not yet shown as
        failed) and, per `summary_only` type, the count of its proposed items."""
        entries: List[OwnerInboxItem] = []
        summary_counts: Dict[str, int] = {}
        for item in result.proposed:
            item_type = self._types.get(item.type_id)
            if item_type is None:
                continue
            if item_type.policy.invariants.chat_detail is ChatDetail.SUMMARY_ONLY:
                summary_counts[item.type_id] = summary_counts.get(item.type_id, 0) + 1
            else:
                entries.append(item)
        known = {item.item_id for item in entries}
        for item in await self._store.list_items(result.user_id, {OwnerInboxState.FAILED}):
            if item.item_id not in known and item.type_id in self._types and not await self._failure_was_shown(item):
                entries.append(item)
        return entries, summary_counts

    async def _failure_was_shown(self, item: OwnerInboxItem) -> bool:
        for showing in await self._ledger.showing_item(item.item_id):
            if any(e.item_id == item.item_id and e.failed for e in showing.entries) and showing.shown_at >= item.state_at:
                return True
        return False

    # ------------------------------------------------------------------------------------------------ redraw

    async def _redraw(self, showing: InboxShowing) -> None:
        if showing.kind is not ShowingKind.DIGEST:
            return
        strings = await self.strings(showing.user_id)
        tz = await self._zone(showing.account_id)
        day = showing.shown_at.astimezone(tz).date()
        entries: List[DigestEntry] = []
        for shown in showing.entries:
            item = await self._store.get(shown.item_id)
            entries.append(await self._entry(shown.number, shown.type_id, shown.revision, shown.item_id, shown.failed,
                                             item, strings, tz, day))
        digest = self._digest(strings, showing.header_count, entries, showing.summary_lines, showing.more_line)
        # What was shown cut stays cut: an entry never gains an accepting option the owner did not see the text for.
        digest = digest.with_cut(digest.cut_numbers(showing.ref.platform) | {e.number for e in showing.entries if e.cut})
        if not await self._notifications.update_rich_content(showing.ref, self._content(digest)):
            logger.warning(f"[OwnerInboxDigest] showing={showing.showing_id[:8]} the message could not be updated")
        await self._purge.settle(showing)

    # ------------------------------------------------------------------------------------------------ building

    async def _entry(self, number: int, type_id: str, shown_revision: int, item_id: str, failed: bool,
                     item: Optional[OwnerInboxItem], strings: Strings, tz: ZoneInfo, day: date) -> DigestEntry:
        item_type = self._types.get(type_id)
        outcome = entry_outcome(item.state if item is not None else None, item.revision if item is not None else 0,
                                shown_revision)
        lines: Tuple[str, ...] = ()
        options: Tuple[DigestOption, ...] = ()
        if item is not None and item_type is not None:
            if outcome is None:
                lines = (strings(UIMessage.OWNER_INBOX_FAILED_LINE),) if failed else await self._render(item_type, item)
                options = tuple(DigestOption(name=name, label=strings(OPTION_LABEL_MESSAGES[self._effect_key(item_type, name)]),
                                         accepts=self._effect_key(item_type, name) == OptionEffect.ACCEPT.value)
                                for name in chat_options(item, item_type.policy.invariants))
            elif not failed and outcome not in (OutcomeKind.REPLACED, OutcomeKind.GONE):
                lines = await self._render(item_type, item)
        time_label = self._time_label(item.occurred_at, tz, day) if item is not None else ""
        return DigestEntry(
            number=number, item_id=item_id, revision=shown_revision, type_id=type_id,
            type_name=self._type_name(type_id, strings), time_label=time_label, lines=lines, options=options,
            outcome=strings(OUTCOME_MESSAGES[outcome]) if outcome is not None else "")

    @staticmethod
    def _effect_key(item_type: InboxItemTypePort, name: str) -> str:
        if name == RETRY_OPTION:
            return RETRY_OPTION
        option = item_type.policy.invariants.option(name)
        return option.effect.value if option is not None else RETRY_OPTION

    async def _render(self, item_type: InboxItemTypePort, item: OwnerInboxItem) -> Tuple[str, ...]:
        """The item's lines; none for a `summary_only` type (its text never reaches chat) or when the type cannot render."""
        if item_type.policy.invariants.chat_detail is ChatDetail.SUMMARY_ONLY:
            return ()
        try:
            return tuple(await item_type.render(item))
        except Exception as exc:
            logger.error(f"❌ [OwnerInboxDigest] type={item.type_id} id={item.label} render failed: {type(exc).__name__}")
            return ()

    def _digest(self, strings: Strings, count: int, entries: Sequence[DigestEntry], summary_lines: Sequence[str],
                more_line: str) -> InboxDigest:
        cabinet = strings(UIMessage.OWNER_INBOX_CABINET_WORD)
        return InboxDigest(
            header=strings(UIMessage.OWNER_INBOX_DIGEST_HEADER).format(count=count), entries=tuple(entries),
            summary_lines=tuple(summary_lines), more_line=more_line,
            reply_hint=strings(UIMessage.OWNER_INBOX_REPLY_HINT).format(cabinet=cabinet))

    @staticmethod
    def _content(digest: InboxDigest) -> RichContent:
        return RichContent(content_type=DIGEST_CONTENT_TYPE, data=digest.to_data(),
                           fallback_text=digest.plain_text(FALLBACK_CHARS))

    @staticmethod
    def _type_name(type_id: str, strings: Strings) -> str:
        message = TYPE_NAMES.get(type_id)
        return strings(message) if message is not None else type_id

    async def _zone(self, account_id: str) -> ZoneInfo:
        return ZoneInfo((await self._owner_zones.resolve(account_id)).zone)

    @staticmethod
    def _time_label(at: datetime, tz: ZoneInfo, day: date) -> str:
        local = at.astimezone(tz)
        clock = local.strftime("%H:%M")
        return clock if local.date() == day else f"{local.date().isoformat()} {clock}"
