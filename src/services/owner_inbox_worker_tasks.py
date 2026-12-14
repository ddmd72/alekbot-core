"""The four `/worker` task types of the owner inbox (VOICE_NOTES_RFC §9.3-§9.5): `owner_inbox_prepare`,
`owner_inbox_process`, `owner_inbox_execute` (Cloud Tasks the service enqueues for itself) and `owner_inbox_tick` (Cloud
Scheduler, every 5 minutes).

Waived on purpose (one public class per file): the four entry points of one service, each a few lines.

Status rule: a runner answers 200 whenever the service returns. A failed step is already counted on its item by the
service (attempts, then `failed`) and retried by the tick's backstop. An exception the service raises (its own store or
queue error) is not caught here: the handler releases the claim and Cloud Tasks redelivers. The service is injected and
imported under `TYPE_CHECKING` only (no runtime cross-service import).
"""
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, Optional, Tuple

from ..domain.owner_inbox import InboxRunResult
from ..utils.logger import logger

if TYPE_CHECKING:
    from .owner_inbox_service import OwnerInboxService

_Answer = Tuple[Dict[str, Any], int]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class OwnerInboxPrepareTask:
    """`owner_inbox_prepare` {user_id, item_id}: the item's prepare step."""

    def __init__(self, *, service: "OwnerInboxService") -> None:
        self._service = service

    async def __call__(self, payload: Dict[str, Any], headers: Dict[str, Any]) -> _Answer:
        user_id, item_id = payload.get("user_id"), payload.get("item_id")
        if not user_id or not item_id:
            return {"error": "user_id and item_id are required"}, 400
        item = await self._service.prepare(item_id)
        return ({"status": "no_item"} if item is None else {"state": item.state.value}), 200


class OwnerInboxProcessTask:
    """`owner_inbox_process` {user_id, type_id, item_ids}: one user's run of one type. A run that proposed or failed
    items goes to `deliver_run` (the digest's seam); an error raised there is logged and never fails the task."""

    def __init__(self, *, service: "OwnerInboxService",
                 deliver_run: Optional[Callable[[InboxRunResult], Awaitable[None]]] = None) -> None:
        self._service = service
        self._deliver_run = deliver_run

    async def __call__(self, payload: Dict[str, Any], headers: Dict[str, Any]) -> _Answer:
        user_id, type_id, item_ids = payload.get("user_id"), payload.get("type_id"), payload.get("item_ids")
        if not user_id or not type_id:
            return {"error": "user_id and type_id are required"}, 400
        if not isinstance(item_ids, list) or not all(isinstance(i, str) for i in item_ids):
            return {"error": "item_ids must be a list of strings"}, 400
        result = await self._service.run(user_id, [type_id], item_ids)
        if self._deliver_run is not None and (result.proposed or result.failed):
            try:
                await self._deliver_run(result)
            except Exception as exc:
                logger.error(f"❌ [OwnerInbox] type={type_id} user={user_id[:8]} delivery of the run failed: "
                             f"{type(exc).__name__}")
        return {"proposed": len(result.proposed), "decided": len(result.decided), "failed": len(result.failed),
                "locked": list(result.locked), "errors": list(result.errors)}, 200


class OwnerInboxExecuteTask:
    """`owner_inbox_execute` {user_id, type_id, item_ids}: executes the user's accepted items of the type."""

    def __init__(self, *, service: "OwnerInboxService") -> None:
        self._service = service

    async def __call__(self, payload: Dict[str, Any], headers: Dict[str, Any]) -> _Answer:
        user_id, type_id, item_ids = payload.get("user_id"), payload.get("type_id"), payload.get("item_ids")
        if not user_id or not type_id:
            return {"error": "user_id and type_id are required"}, 400
        if not isinstance(item_ids, list) or not all(isinstance(i, str) for i in item_ids):
            return {"error": "item_ids must be a list of strings"}, 400
        return {"done": len(await self._service.execute(user_id, type_id, item_ids))}, 200


class OwnerInboxTickTask:
    """`owner_inbox_tick` (no payload fields): the inbox's one tick, every 5 minutes."""

    def __init__(self, *, service: "OwnerInboxService", clock: Callable[[], datetime] = _utcnow) -> None:
        self._service = service
        self._clock = clock

    async def __call__(self, payload: Dict[str, Any], headers: Dict[str, Any]) -> _Answer:
        report = await self._service.tick(self._clock())
        return {"runs": report.runs, "executions": report.executions, "to_cabinet": report.to_cabinet,
                "expired": report.expired, "requeued": report.requeued, "purged": report.purged,
                "errors": report.errors}, 200
