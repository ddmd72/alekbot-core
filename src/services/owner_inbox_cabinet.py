"""OwnerInboxCabinet: what the Cabinet's Inbox tab lists and does (VOICE_NOTES_RFC §9.8).

`notes` is the owner's items of every registered type that the tab lists (new, processing, handed, failed; a discarded
or expired one never), newest first by when the thing happened (a note's recording time), each rendered by its type, a
new one with its type's effective schedule and next scheduled run (the stored `due_at`, which `$inbox status` reads
too). A handed item is listed until its purge (30 days after it was handed). `process_now` queues one run of a type
through `OwnerInboxService.process_now` (the `owner_inbox_process` task, the run `$inbox` queues). `retry` puts a failed
item back where its failed step starts (`OwnerInboxService.retry`). `boxes` is every registered type with its run as
the tab shows it (`box_run`: idle, queued, running with its progress, interrupted) and its last run's result, read from
the pair's schedule state. A bad item never fails the page: an unregistered type
is skipped, a render that raises leaves the item with no lines. The log names ids and kinds, never an item's text.
"""
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Callable, Dict, List, Mapping, Optional, Tuple

from ..domain.owner_inbox import OwnerInboxItem, OwnerInboxState, RetryOutcome
from ..domain.owner_inbox_cabinet_view import (
    LISTED_STATES,
    CabinetBox,
    CabinetInboxEntry,
    CabinetProcessResult,
    CabinetStatus,
    box_run,
    status_of,
)
from ..ports.owner_inbox_item_type_port import InboxItemTypePort
from ..ports.owner_inbox_repository import OwnerInboxRepository
from ..ports.owner_inbox_settings_port import InboxSettingsPort
from ..utils.logger import logger

if TYPE_CHECKING:
    from .owner_inbox_service import OwnerInboxService


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class OwnerInboxCabinet:
    def __init__(self, store: OwnerInboxRepository, types: Mapping[str, InboxItemTypePort],
                 service: "OwnerInboxService", settings: InboxSettingsPort,
                 clock: Callable[[], datetime] = _utcnow) -> None:
        self._store = store
        self._types = types
        self._service = service
        self._settings = settings
        self._clock = clock

    async def boxes(self, user_id: str) -> List[CabinetBox]:
        """Every registered type, in registration order, with its run now (`box_run`) and its last results."""
        now = self._clock()
        found: List[CabinetBox] = []
        for type_id in self._types:
            schedule = await self._store.schedule(user_id, type_id)
            found.append(CabinetBox(
                type_id=type_id, run=box_run(schedule, now),
                last_result=schedule.last_result if schedule is not None else None,
                last_run_at=schedule.last_run_at if schedule is not None else None))
        return found

    async def notes(self, user_id: str) -> List[CabinetInboxEntry]:
        """The items the tab lists, newest first by `occurred_at`."""
        items = await self._store.list_items(user_id, LISTED_STATES)
        schedules: Dict[str, Tuple[Optional[str], Optional[datetime]]] = {}
        entries: List[CabinetInboxEntry] = []
        for item in sorted(items, key=lambda i: (i.occurred_at, i.item_id), reverse=True):
            type_ = self._types.get(item.type_id)
            status = status_of(item.state)
            if type_ is None or status is None:
                if type_ is None:
                    logger.warning(f"⚠️ [OwnerInbox] Cabinet skips item {item.label}: type {item.type_id} is not "
                                   f"registered")
                continue
            schedule, next_run = None, None
            if status is CabinetStatus.NEW:
                if item.type_id not in schedules:
                    schedules[item.type_id] = await self._schedule(user_id, type_)
                schedule, next_run = schedules[item.type_id]
            entries.append(CabinetInboxEntry(
                item_id=item.item_id, type_id=item.type_id, status=status, occurred_at=item.occurred_at,
                received_at=item.received_at, status_at=item.state_at, lines=await self._lines(type_, item),
                schedule=schedule, next_run_at=next_run,
                failed_step=item.failed_step.value if item.failed_step is not None else None))
        return entries

    async def process_now(self, user_id: str, type_id: str) -> CabinetProcessResult:
        """Queue one run of the type's new items for the owner. A type with no new item (none, or only items still being
        prepared) queues nothing."""
        if type_id not in self._types:
            result = CabinetProcessResult.UNKNOWN_TYPE
        elif not await self._store.list_items(user_id, {OwnerInboxState.PENDING}, type_id, limit=1):
            result = CabinetProcessResult.NOTHING
        elif await self._service.process_now(user_id, type_id):
            result = CabinetProcessResult.STARTED
        else:
            result = CabinetProcessResult.NOT_STARTED
        logger.info(f"[OwnerInbox] Cabinet process now by user {user_id[:8]}: type={type_id[:40]} result={result.value}")
        return result

    async def retry(self, user_id: str, item_id: str) -> RetryOutcome:
        """Retry the owner's failed item."""
        outcome = await self._service.retry(item_id, user_id=user_id)
        logger.info(f"[OwnerInbox] Cabinet retry of {item_id[:8]} by user {user_id[:8]}: {outcome.value}")
        return outcome

    async def _schedule(self, user_id: str, type_: InboxItemTypePort) -> Tuple[Optional[str], Optional[datetime]]:
        """The type's effective schedule for the owner and its stored next run; (None, None) when unreadable (logged):
        the page still lists the note."""
        try:
            settings = type_.policy.effective(await self._settings.resolve(user_id, type_.type_id))
            state = await self._store.schedule(user_id, type_.type_id)
        except Exception as exc:
            logger.error(f"❌ [OwnerInbox] Cabinet could not read the schedule of {type_.type_id} for user "
                         f"{user_id[:8]}: {type(exc).__name__}")
            return None, None
        return settings.schedule.value, state.due_at if state is not None else None

    @staticmethod
    async def _lines(type_: InboxItemTypePort, item: OwnerInboxItem) -> Tuple[str, ...]:
        try:
            return tuple(await type_.render(item))
        except Exception as exc:
            logger.error(f"❌ [OwnerInbox] Cabinet could not render item {item.label}: {type(exc).__name__}")
            return ()
