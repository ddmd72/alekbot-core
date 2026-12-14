"""The Cabinet's Inbox routes (VOICE_NOTES_RFC §9.8), behind the Cabinet gate (`auth_required` sets `g.user_id`) and the
facts PIN (`facts_unlock_required`), as every facts route.

- `GET /api/user/inbox`: `{"waiting": [group...], "open": [entry...], "decided": [entry...]}`: the owner's items that
  arrived and are not processed yet, one group per type with the type's next scheduled run (`next_run_at`, null when the
  type runs on no clock); the open items of every registered type, newest first, each with its type's own lines and its
  controls; and the items decided in the last 30 days with their outcome (a discarded item is in no list). A group is
  `CabinetWaitingGroup`, an entry `CabinetInboxEntry`, as JSON, their times ISO 8601 UTC. Filtering by type is the
  page's.
- `POST /api/user/inbox/process`, body `{"type": str}`: queue one processing run of the type's pending items, the run
  `$inbox` starts after the owner picks the type (`owner_inbox_process`; asynchronous, the page reads the list again
  a few seconds later). 200 `{"status": "started"}`, or `{"status": "nothing"}` when no item of the type is ready to process;
  400 `{"error": "body" | "type"}`; 503 `{"error": "not_started"}` when the run could not be queued.
- `POST /api/user/inbox/<item_id>/decide`, body `{"revision": int, "option": str}`: 200 `{"status": "applied", "state"}`;
  409 `{"error": "stale"}` (the item moved since the page showed it); 400 `{"error": "body" | "refused" | "option"}`;
  403 `other_user`; 404 `not_found`. Retry of a failed item is `option: "retry"`.

Phase 1 has no correction route (corrections come with the type's agent). An answered route never answers 401 (the gate
does, `src/web/CLAUDE.md`). Without the service (no task queue) the routes answer 501; an error is logged and answers
a fixed body.
"""
from datetime import timezone
from typing import TYPE_CHECKING, Any, Callable, Dict, Optional

from quart import Blueprint, g, jsonify, request

from ..domain.owner_inbox_cabinet_view import (
    CabinetAnswerResult,
    CabinetInboxEntry,
    CabinetProcessResult,
    CabinetWaitingGroup,
)
from ..utils.logger import logger

if TYPE_CHECKING:
    from ..services.owner_inbox_cabinet import OwnerInboxCabinet

_REFUSED = {
    CabinetAnswerResult.OTHER_USER: (403, "other_user"),
    CabinetAnswerResult.NOT_FOUND: (404, "not_found"),
    CabinetAnswerResult.STALE: (409, "stale"),
}
_NOT_CONFIGURED = {"error": "Inbox not configured"}
_FAILED = {"error": "Internal server error"}


def register_owner_inbox_routes(bp: Blueprint, auth_required: Callable, facts_unlock_required: Callable,
                                inbox: Optional["OwnerInboxCabinet"]) -> None:
    """Add the Inbox routes to `bp`."""

    @bp.route("/api/user/inbox", methods=["GET"])
    @auth_required
    @facts_unlock_required
    async def owner_inbox_list():
        if inbox is None:
            return jsonify(_NOT_CONFIGURED), 501
        try:
            waiting = await inbox.waiting_items(g.user_id)
            open_items = await inbox.open_items(g.user_id)
            decided = await inbox.decided_items(g.user_id)
        except Exception as exc:
            logger.error(f"❌ [OwnerInbox] Cabinet listing for user {g.user_id[:8]} failed: {type(exc).__name__}: {exc}",
                         exc_info=True)
            return jsonify(_FAILED), 500
        return jsonify({"waiting": [_waiting_json(w) for w in waiting], "open": [_json(e) for e in open_items],
                        "decided": [_json(e) for e in decided]}), 200

    @bp.route("/api/user/inbox/process", methods=["POST"])
    @auth_required
    @facts_unlock_required
    async def owner_inbox_process():
        if inbox is None:
            return jsonify(_NOT_CONFIGURED), 501
        body = await request.get_json(silent=True)
        type_id = body.get("type") if isinstance(body, dict) else None
        if not isinstance(type_id, str) or not type_id:
            return jsonify({"error": "body"}), 400
        try:
            result = await inbox.process_now(g.user_id, type_id)
        except Exception as exc:
            logger.error(f"❌ [OwnerInbox] Cabinet process now by user {g.user_id[:8]} failed: {type(exc).__name__}: {exc}",
                         exc_info=True)
            return jsonify(_FAILED), 500
        if result is CabinetProcessResult.UNKNOWN_TYPE:
            return jsonify({"error": "type"}), 400
        if result is CabinetProcessResult.NOT_STARTED:
            return jsonify({"error": "not_started"}), 503
        return jsonify({"status": result.value}), 200

    @bp.route("/api/user/inbox/<item_id>/decide", methods=["POST"])
    @auth_required
    @facts_unlock_required
    async def owner_inbox_decide(item_id: str):
        if inbox is None:
            return jsonify(_NOT_CONFIGURED), 501
        body = await request.get_json(silent=True)
        revision = body.get("revision") if isinstance(body, dict) else None
        option = body.get("option") if isinstance(body, dict) else None
        if isinstance(revision, bool) or not isinstance(revision, int) or not isinstance(option, str) or not option:
            return jsonify({"error": "body"}), 400
        try:
            answer = await inbox.decide(g.user_id, item_id, revision, option)
        except Exception as exc:
            logger.error(f"❌ [OwnerInbox] Cabinet decision on {item_id[:8]} by user {g.user_id[:8]} failed: "
                         f"{type(exc).__name__}: {exc}", exc_info=True)
            return jsonify(_FAILED), 500
        if answer.result is CabinetAnswerResult.INVALID:
            return jsonify({"error": answer.reason or "invalid"}), 400
        if answer.result in _REFUSED:
            status, error = _REFUSED[answer.result]
            return jsonify({"error": error}), status
        return jsonify({"status": "applied", "state": answer.state}), 200


def _json(entry: CabinetInboxEntry) -> Dict[str, Any]:
    """One entry as the page reads it: the fields as they are, the times as ISO 8601 UTC, the tuples as lists."""
    return {
        "item_id": entry.item_id, "type_id": entry.type_id, "state": entry.state, "revision": entry.revision,
        "received_at": _utc(entry.received_at), "occurred_at": _utc(entry.occurred_at),
        "state_at": _utc(entry.state_at), "lines": list(entry.lines), "controls": list(entry.controls),
        "decision_option": entry.decision_option, "decision_surface": entry.decision_surface,
        "failed_step": entry.failed_step,
    }


def _waiting_json(group: CabinetWaitingGroup) -> Dict[str, Any]:
    """One type's waiting items as the page reads them: the next run as ISO 8601 UTC or null."""
    return {
        "type_id": group.type_id,
        "next_run_at": _utc(group.next_run_at) if group.next_run_at is not None else None,
        "items": [{"item_id": i.item_id, "state": i.state, "received_at": _utc(i.received_at),
                   "occurred_at": _utc(i.occurred_at)} for i in group.items],
    }


def _utc(moment: Any) -> str:
    return moment.astimezone(timezone.utc).isoformat()
