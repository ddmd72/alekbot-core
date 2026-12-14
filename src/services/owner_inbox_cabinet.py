"""OwnerInboxCabinet: what the Cabinet's Inbox tab lists and how it decides (VOICE_NOTES_RFC §9.8).

`waiting_items` are the user's items that arrived and are not processed yet (`received`, `pending`: the states before a
proposal), grouped by type in registration order, each group with the type's next scheduled run (the stored `due_at`,
which `$inbox status` reads too); `process_now` queues one processing run of a type through
`OwnerInboxService.process_now` (the `owner_inbox_process` task, whose runner runs and delivers as `$inbox` does).
`open_items` are the user's proposed, deferred and failed items of every registered type, newest first, each rendered by
its type; `decided_items` are the items decided in the last 30 days (the store holds a final item exactly that long, so
listing the final states is the 30-day list) with their outcome, except a discarded item, which the tab never shows.
`decide` checks existence and ownership itself, maps only the kind of the outcome, and decides through
`OwnerInboxDecisions` with the Cabinet surface, so every chat message that showed the item is redrawn. A bad item never
fails the page: an unregistered type is skipped, a render that raises leaves the item with no lines. The log names ids and kinds, never an item's text.
"""
from typing import TYPE_CHECKING, List, Mapping

from ..domain.owner_inbox import OwnerInboxItem, OwnerInboxState
from ..domain.owner_inbox_cabinet_view import (
    CabinetAnswer,
    CabinetAnswerResult,
    CabinetInboxEntry,
    CabinetProcessResult,
    CabinetWaitingGroup,
    CabinetWaitingItem,
    cabinet_controls,
)
from ..domain.owner_inbox_proposal import DecisionKind, InboxSurface
from ..ports.owner_inbox_item_type_port import InboxItemTypePort
from ..ports.owner_inbox_repository import OwnerInboxRepository
from ..utils.logger import logger

if TYPE_CHECKING:
    from .owner_inbox_decisions import OwnerInboxDecisions
    from .owner_inbox_service import OwnerInboxService

_WAITING = frozenset({OwnerInboxState.RECEIVED, OwnerInboxState.PENDING})
_OPEN = frozenset({OwnerInboxState.PROPOSED, OwnerInboxState.DEFERRED, OwnerInboxState.FAILED})
# A discarded item is in neither list (owner, 2026-12-14: what he discarded is gone for him); it stays stored until its
# purge, and only an admin restores one.
_DECIDED = frozenset({OwnerInboxState.ACCEPTED, OwnerInboxState.DONE, OwnerInboxState.EXPIRED})


class OwnerInboxCabinet:
    def __init__(self, store: OwnerInboxRepository, types: Mapping[str, InboxItemTypePort],
                 decisions: "OwnerInboxDecisions", service: "OwnerInboxService") -> None:
        self._store = store
        self._types = types
        self._decisions = decisions
        self._service = service

    async def waiting_items(self, user_id: str) -> List[CabinetWaitingGroup]:
        """The items not processed yet, one group per registered type that has any, in registration order."""
        items = await self._store.list_items(user_id, _WAITING)
        groups: List[CabinetWaitingGroup] = []
        for type_id in self._types:
            mine = sorted((i for i in items if i.type_id == type_id), key=lambda i: i.received_at, reverse=True)
            if not mine:
                continue
            schedule = await self._store.schedule(user_id, type_id)
            groups.append(CabinetWaitingGroup(
                type_id=type_id, next_run_at=schedule.due_at if schedule is not None else None,
                items=tuple(CabinetWaitingItem(item_id=i.item_id, state=i.state.value, received_at=i.received_at,
                                               occurred_at=i.occurred_at) for i in mine)))
        return groups

    async def process_now(self, user_id: str, type_id: str) -> CabinetProcessResult:
        """Queue one run of the type's pending items for the owner. A type with no pending item (none, or only items still
        being prepared) queues nothing."""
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

    async def open_items(self, user_id: str) -> List[CabinetInboxEntry]:
        """The items waiting for the owner, newest received first."""
        items = await self._store.list_items(user_id, _OPEN)
        entries = [await self._entry(item, controls=True) for item in sorted(items, key=lambda i: i.received_at,
                                                                              reverse=True)]
        return [e for e in entries if e is not None]

    async def decided_items(self, user_id: str) -> List[CabinetInboxEntry]:
        """The items decided in the last 30 days but discarded ones (an accepted one is waiting for its execution), newest
        decided first."""
        items = await self._store.list_items(user_id, _DECIDED)
        entries = [await self._entry(item, controls=False) for item in sorted(items, key=lambda i: i.state_at,
                                                                               reverse=True)]
        return [e for e in entries if e is not None]

    async def decide(self, user_id: str, item_id: str, revision: int, option: str) -> CabinetAnswer:
        """Decide `option` on the item as quoted at `revision`. Not found, another user's, an item no longer waiting (stale)
        and an option the item does not carry in the Cabinet are answered here; the core decides the rest."""
        item = await self._store.get(item_id)
        if item is None:
            return self._answer(item_id, option, CabinetAnswer(CabinetAnswerResult.NOT_FOUND))
        if item.user_id != user_id:
            return self._answer(item.label, option, CabinetAnswer(CabinetAnswerResult.OTHER_USER))
        type_ = self._types.get(item.type_id)
        if type_ is not None and item.state not in _OPEN:          # decided elsewhere since the page showed it
            return self._answer(item.label, option, CabinetAnswer(CabinetAnswerResult.STALE))
        if type_ is None or option not in cabinet_controls(item, type_.policy.invariants):
            return self._answer(item.label, option, CabinetAnswer(CabinetAnswerResult.INVALID, reason="option"))
        outcome = await self._decisions.decide(item_id, revision, option, InboxSurface.CABINET, user_id=user_id)
        if outcome.kind is DecisionKind.APPLIED:
            state = outcome.state.value if outcome.state is not None else None
            return self._answer(item.label, option, CabinetAnswer(CabinetAnswerResult.APPLIED, state=state))
        if outcome.kind is DecisionKind.STALE:
            return self._answer(item.label, option, CabinetAnswer(CabinetAnswerResult.STALE))
        return self._answer(item.label, option, CabinetAnswer(CabinetAnswerResult.INVALID, reason="refused"))

    async def _entry(self, item: OwnerInboxItem, *, controls: bool):
        type_ = self._types.get(item.type_id)
        if type_ is None:
            logger.warning(f"⚠️ [OwnerInbox] Cabinet skips item {item.label}: type {item.type_id} is not registered")
            return None
        try:
            lines = tuple(await type_.render(item))
        except Exception as exc:
            logger.error(f"❌ [OwnerInbox] Cabinet could not render item {item.label}: {type(exc).__name__}")
            lines = ()
        decision = item.decision
        return CabinetInboxEntry(
            item_id=item.item_id, type_id=item.type_id, state=item.state.value, revision=item.revision,
            received_at=item.received_at, occurred_at=item.occurred_at, state_at=item.state_at, lines=lines,
            controls=cabinet_controls(item, type_.policy.invariants) if controls else (),
            decision_option=decision.option if decision else None,
            decision_surface=decision.surface.value if decision else None,
            failed_step=item.failed_step.value if item.failed_step else None)

    @staticmethod
    def _answer(label: str, option: str, answer: CabinetAnswer) -> CabinetAnswer:
        logger.info(f"[OwnerInbox] Cabinet decision on {label[:8]}: option={option} result={answer.result.value}"
                    f"{' reason=' + answer.reason if answer.reason else ''}")
        return answer
