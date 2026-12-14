"""The three `/worker` task types of the owner inbox (VOICE_NOTES_RFC §9.3-§9.5): `owner_inbox_prepare` and
`owner_inbox_process` (Cloud Tasks the service enqueues for itself) and `owner_inbox_tick` (Cloud Scheduler, every 5
minutes).

Waived on purpose (one public class per file): the three entry points of one service, each a few lines.

Status rule: a runner answers 200 whenever the service returns. A failed prepare is already counted on its item by the
service (attempts, then `failed`) and retried by the tick's backstop; a run whose hand-over did not start is retried by
the tick (the schedule's `failed_runs`), never by a redelivery: a 5xx after a hand-over started would repeat it. An
exception the service raises (its own store or queue error) is not caught here: the handler releases the claim and Cloud
Tasks redelivers. The service is injected and
imported under `TYPE_CHECKING` only (no runtime cross-service import).
"""
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Callable, Dict, Tuple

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
    """`owner_inbox_process` {user_id, type_id}: one user's run of one type (its pending items handed on). A body from
    phase 1 may still carry `item_ids`; it is ignored (a run takes every pending item)."""

    def __init__(self, *, service: "OwnerInboxService") -> None:
        self._service = service

    async def __call__(self, payload: Dict[str, Any], headers: Dict[str, Any]) -> _Answer:
        user_id, type_id = payload.get("user_id"), payload.get("type_id")
        if not user_id or not type_id:
            return {"error": "user_id and type_id are required"}, 400
        result = await self._service.run(user_id, [type_id])
        return {"handed": len(result.handed), "not_started": list(result.not_started), "locked": list(result.locked),
                "errors": list(result.errors)}, 200


class OwnerInboxTickTask:
    """`owner_inbox_tick` (no payload fields): the inbox's one tick, every 5 minutes."""

    def __init__(self, *, service: "OwnerInboxService", clock: Callable[[], datetime] = _utcnow) -> None:
        self._service = service
        self._clock = clock

    async def __call__(self, payload: Dict[str, Any], headers: Dict[str, Any]) -> _Answer:
        report = await self._service.tick(self._clock())
        return {"runs": report.runs, "expired": report.expired, "requeued": report.requeued, "purged": report.purged,
                "errors": report.errors}, 200
