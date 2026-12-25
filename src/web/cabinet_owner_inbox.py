"""The Cabinet's Inbox routes (VOICE_NOTES_RFC §9.8), behind the Cabinet gate (`auth_required` sets `g.user_id`) and the
facts PIN (`facts_unlock_required`), as every facts route.

- `GET /api/user/inbox`: `{"boxes": [box...], "notes": [entry...]}`. A box, one per registered type in registration
  order: `{"box", "run": {"state", "requested_at", "started_at", "done", "total"}, "last_result", "last_run_at",
  "press_only"}` (`press_only`: its items go on only on the owner's press, one per item: no Process now, no schedule);
  `run.state` is `idle`, `queued` (Process now asked, its task not running yet; `requested_at`), `running` (the run
  lock is held; `started_at`, and `done` of `total` when the type reports its progress, else null) or `interrupted` (a
  run's lock ended without its end recorded); `last_result` is `{"finished_at", "handed", "not_read", "left"}` of the
  last run that had items, or null; `last_run_at` the last run that finished its work (the fallback when
  `last_result` is null). The page polls this route while a box is queued or running. The notes are the owner's,
  newest first by recording time. An entry:
  `{"item_id", "type_id", "status", "occurred_at", "received_at", "status_at", "card", "read_note", "schedule",
  "next_run_at", "failed_step"}`. `status` is `new` (waiting for its run), `processing` (being prepared), `handed`
  (handed to the bot; `status_at` is when) or `failed` (`failed_step` names the step; the page offers Retry). `card` is
  the type's structured rendering, null when it failed: `{"title", "text": [line...], "files": [{"name", "kind",
  "size"}], "sender", "sender_kind", "duration_s", "cut_short", "file", "lines": [{"who", "text"}]}` (`sender_kind`
  `app`, `key` (`sender` the key's label, null when the key is gone) or null (the owner's own recording); `cut_short` and
  `file`, the verbatim workspace file, are a voice note's; `duration_s` a voice note's or a call's; `lines` a call's, in
  order, `who` `owner` or `lelik`; an empty `title` is one the type has not made: the page shows its own line). `read_note` is why a handed item was not (fully) read, a code the page
  localises (`letter_refused`, `nothing_readable`, an attachment's `gone`, `not_owned`, `conversion` or read status),
  null when read or unknown. `schedule` (the type's effective schedule: `daily`,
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
- `POST /api/user/inbox/<item_id>/send`, no body: send one item of a press-only type now (a lesson call to its project;
  `OwnerInboxService.send_one`, inline: the press gets its answer). 200 `{"status": "sent" | "already_sent"}`; 409
  `{"error": "busy"}` (another send of the box is going: press again), 409 `{"error": "no_project"}` (the call's project
  is closed or has no channel); 404 `not_found` (no such item of the owner's, or gone); 403 `locked`; 502 `failed` (it
  did not get through: it stays new). The send runs shielded from the handler: Quart cancels a handler whose client
  disconnects, and a send cut halfway leaves a half-done side effect.

An answered route never answers 401 (the gate does, `src/web/CLAUDE.md`). Without the service (no task queue) the
routes answer 501; an error is logged (its class, never its text: a validation error can quote an item's payload, a
call's words) and answers a fixed body.
"""
import asyncio
from datetime import timezone
from typing import TYPE_CHECKING, Any, Callable, Dict, Optional, Set

from quart import Blueprint, g, jsonify, request

from ..domain.owner_inbox import RetryOutcome, SendOutcome
from ..domain.owner_inbox_cabinet_view import CabinetBox, CabinetInboxEntry, CabinetProcessResult, InboxCard
from ..utils.logger import logger

if TYPE_CHECKING:
    from ..services.owner_inbox_cabinet import OwnerInboxCabinet

_RETRY_REFUSED = {
    RetryOutcome.OTHER_USER: (403, "other_user"),
    RetryOutcome.NOT_FOUND: (404, "not_found"),
    RetryOutcome.STALE: (409, "stale"),
}
_SEND_ANSWER = {
    SendOutcome.SENT: (200, "status"),
    SendOutcome.ALREADY_SENT: (200, "status"),
    SendOutcome.BUSY: (409, "error"),
    SendOutcome.NO_PROJECT: (409, "error"),
    SendOutcome.NOT_FOUND: (404, "error"),
    SendOutcome.LOCKED: (403, "error"),
    SendOutcome.FAILED: (502, "error"),
}
# Strong references to shielded sends whose handler may already be gone (asyncio keeps only weak ones).
_IN_FLIGHT_SENDS: Set["asyncio.Future[Any]"] = set()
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
            boxes = await inbox.boxes(g.user_id)
        except Exception as exc:
            logger.error(f"❌ [OwnerInbox] Cabinet listing for user {g.user_id[:8]} failed: {type(exc).__name__}")
            return jsonify(_FAILED), 500
        return jsonify({"boxes": [_box_json(box) for box in boxes], "notes": [_json(entry) for entry in notes]}), 200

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
        if result is CabinetProcessResult.PRESS_ONLY:
            return jsonify({"error": "press_only"}), 409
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

    @bp.route("/api/user/inbox/<item_id>/send", methods=["POST"])
    @auth_required
    @facts_unlock_required
    async def owner_inbox_send(item_id: str):
        if inbox is None:
            return jsonify(_NOT_CONFIGURED), 501
        task = asyncio.ensure_future(inbox.send(g.user_id, item_id))
        _IN_FLIGHT_SENDS.add(task)
        task.add_done_callback(_IN_FLIGHT_SENDS.discard)
        try:
            outcome = await asyncio.shield(task)
        except Exception as exc:
            logger.error(f"❌ [OwnerInbox] Cabinet send of {item_id[:8]} by user {g.user_id[:8]} failed: "
                         f"{type(exc).__name__}")
            return jsonify(_FAILED), 500
        status, field = _SEND_ANSWER[outcome]
        return jsonify({field: outcome.value}), status


def _json(entry: CabinetInboxEntry) -> Dict[str, Any]:
    """One entry as the page reads it: the fields as they are, the times as ISO 8601 UTC, the tuples as lists."""
    return {
        "item_id": entry.item_id, "type_id": entry.type_id, "status": entry.status.value,
        "occurred_at": _utc(entry.occurred_at), "received_at": _utc(entry.received_at),
        "status_at": _utc(entry.status_at), "card": _card_json(entry.card), "read_note": entry.read_note,
        "schedule": entry.schedule, "next_run_at": _utc(entry.next_run_at) if entry.next_run_at is not None else None,
        "failed_step": entry.failed_step,
    }


def _card_json(card: Optional[InboxCard]) -> Optional[Dict[str, Any]]:
    """A card as the page reads it; the key's connection id stays on the server."""
    if card is None:
        return None
    return {
        "title": card.title, "text": list(card.text),
        "files": [{"name": f.name, "kind": f.kind, "size": f.size} for f in card.files],
        "sender": card.sender, "sender_kind": card.sender_kind.value if card.sender_kind is not None else None,
        "duration_s": card.duration_s, "cut_short": card.cut_short, "file": card.file,
        "lines": [{"who": line.who.value, "text": line.text} for line in card.lines],
        **({"course": card.course} if card.course else {}),
    }


def _box_json(box: CabinetBox) -> Dict[str, Any]:
    """One box as the page reads it: its run now, its last result (null before the first) and its last finished run."""
    run, last = box.run, box.last_result
    return {
        "box": box.type_id,
        "run": {"state": run.state.value, "requested_at": _utc_or_none(run.requested_at),
                "started_at": _utc_or_none(run.started_at), "done": run.done, "total": run.total},
        "last_result": None if last is None else {
            "finished_at": _utc(last.finished_at), "handed": last.handed, "not_read": last.not_read,
            "left": last.left},
        "last_run_at": _utc_or_none(box.last_run_at),
        "press_only": box.press_only,
    }


def _utc(moment: Any) -> str:
    return moment.astimezone(timezone.utc).isoformat()


def _utc_or_none(moment: Optional[Any]) -> Optional[str]:
    return _utc(moment) if moment is not None else None
