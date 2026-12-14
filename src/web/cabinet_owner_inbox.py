"""The Cabinet's Inbox routes (VOICE_NOTES_RFC §9.8), behind the Cabinet gate (`auth_required` sets `g.user_id`) and the
facts PIN (`facts_unlock_required`), as every facts route.

- `GET /api/user/inbox`: `{"notes": [entry...]}`, the owner's notes, newest first by recording time. An entry:
  `{"item_id", "type_id", "status", "occurred_at", "received_at", "status_at", "lines", "schedule", "next_run_at",
  "failed_step"}`. `status` is `new` (waiting for its run), `processing` (being prepared), `handed` (handed to the bot;
  `status_at` is when) or `failed` (`failed_step` names the step; the page offers Retry). `lines` are the type's own
  plain-text lines, shown literally (a voice note: its local recording time, its length, `(cut short)` when so, the
  transcript, and its verbatim file as `workspace:<path>`). `schedule` (the type's effective schedule: `daily`,
  `interval`, `immediate`, `on_demand`) and `next_run_at` (the next scheduled run, null when on no clock: under
  `on_demand` "when you ask") are set on a `new` entry only, else null. Times are ISO 8601 UTC. A discarded (empty) or
  expired note is in no list.
- `POST /api/user/inbox/process`, body `{"type": str}` (an entry's `type_id`): queue one run of the type's new notes, the
  run `$inbox` queues (`owner_inbox_process`; asynchronous: the page reads the list again a few seconds later). 200
  `{"status": "started"}`, or `{"status": "nothing"}` when no note of the type is new; 400 `{"error": "body" | "type"}`;
  503 `{"error": "not_started"}` when the run could not be queued.
- `POST /api/user/inbox/<item_id>/retry`, no body: put a failed note back where its failed step starts. 200
  `{"status": "retried"}`; 409 `{"error": "stale"}` (the note is not failed any more); 403 `other_user`; 404
  `not_found`.

An answered route never answers 401 (the gate does, `src/web/CLAUDE.md`). Without the service (no task queue) the
routes answer 501; an error is logged and answers a fixed body.
"""
from datetime import timezone
from typing import TYPE_CHECKING, Any, Callable, Dict, Optional

from quart import Blueprint, g, jsonify, request

from ..domain.owner_inbox import RetryOutcome
from ..domain.owner_inbox_cabinet_view import CabinetInboxEntry, CabinetProcessResult
from ..utils.logger import logger

if TYPE_CHECKING:
    from ..services.owner_inbox_cabinet import OwnerInboxCabinet

_RETRY_REFUSED = {
    RetryOutcome.OTHER_USER: (403, "other_user"),
    RetryOutcome.NOT_FOUND: (404, "not_found"),
    RetryOutcome.STALE: (409, "stale"),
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
            notes = await inbox.notes(g.user_id)
        except Exception as exc:
            logger.error(f"❌ [OwnerInbox] Cabinet listing for user {g.user_id[:8]} failed: {type(exc).__name__}: {exc}",
                         exc_info=True)
            return jsonify(_FAILED), 500
        return jsonify({"notes": [_json(entry) for entry in notes]}), 200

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

    @bp.route("/api/user/inbox/<item_id>/retry", methods=["POST"])
    @auth_required
    @facts_unlock_required
    async def owner_inbox_retry(item_id: str):
        if inbox is None:
            return jsonify(_NOT_CONFIGURED), 501
        try:
            outcome = await inbox.retry(g.user_id, item_id)
        except Exception as exc:
            logger.error(f"❌ [OwnerInbox] Cabinet retry of {item_id[:8]} by user {g.user_id[:8]} failed: "
                         f"{type(exc).__name__}: {exc}", exc_info=True)
            return jsonify(_FAILED), 500
        if outcome in _RETRY_REFUSED:
            status, error = _RETRY_REFUSED[outcome]
            return jsonify({"error": error}), status
        return jsonify({"status": outcome.value}), 200


def _json(entry: CabinetInboxEntry) -> Dict[str, Any]:
    """One entry as the page reads it: the fields as they are, the times as ISO 8601 UTC, the tuples as lists."""
    return {
        "item_id": entry.item_id, "type_id": entry.type_id, "status": entry.status.value,
        "occurred_at": _utc(entry.occurred_at), "received_at": _utc(entry.received_at),
        "status_at": _utc(entry.status_at), "lines": list(entry.lines), "schedule": entry.schedule,
        "next_run_at": _utc(entry.next_run_at) if entry.next_run_at is not None else None,
        "failed_step": entry.failed_step,
    }


def _utc(moment: Any) -> str:
    return moment.astimezone(timezone.utc).isoformat()
