"""The Cabinet's "Voice notes" settings routes (Settings → Voice; VOICE_NOTES_RFC §9.5, §9.10), behind the Cabinet gate
(`auth_required` sets `g.user_id`). Settings, not facts: no facts PIN, as the memory inbox's settings routes.

- `GET /api/user/voice-notes/settings`: the voice-note type's schedule that applies to the signed-in user now,
  `{"schedule", "run_times", "interval_days", "quiet_hours"}` (`inbox_schedule_edit.schedule_view`).
- `PUT /api/user/voice-notes/settings`, body: one schedule's whole state, `{"schedule": "daily" | "interval" |
  "immediate" | "on_demand"}` and any of that schedule's own fields (`run_times` for daily and interval, `interval_days`
  for interval, which needs it, `quiet_hours` for immediate). The other schedules' type values are removed
  (`inbox_schedule_edit`). 200 with the new state; 400 `{"error": "body" | "schedule" | "field" | "run_times" |
  "interval_days" | "quiet_hours"}`; 404 `not_found`; 409 `stale` (the stored values moved meanwhile: read again).

Only the signed-in user's own USER level is read or written. An answered route never answers 401 (the gate does,
`src/web/CLAUDE.md`). Without the service (no owner inbox in this process) the routes answer 501; an error is logged and
answers a fixed body.
"""
from typing import TYPE_CHECKING, Callable, Optional

from quart import Blueprint, g, jsonify, request

from ..domain.inbox_schedule_edit import ScheduleChangeRefusal
from ..utils.logger import logger

if TYPE_CHECKING:
    from ..services.inbox_schedule_settings_service import InboxScheduleSettingsService

_PATH = "/api/user/voice-notes/settings"
_NOT_CONFIGURED = {"error": "Voice notes not configured"}
_FAILED = {"error": "Internal server error"}
_REFUSED = {ScheduleChangeRefusal.NOT_FOUND: 404, ScheduleChangeRefusal.STALE: 409}


def register_voice_note_settings_routes(bp: Blueprint, auth_required: Callable,
                                        settings: Optional["InboxScheduleSettingsService"]) -> None:
    """Add the two routes to `bp`."""

    @bp.route(_PATH, methods=["GET"])
    @auth_required
    async def voice_note_settings_get():
        if settings is None:
            return jsonify(_NOT_CONFIGURED), 501
        try:
            view = await settings.view(g.user_id)
        except Exception as exc:
            logger.error(f"❌ [InboxSettings] voice notes read for user {g.user_id[:8]} failed: "
                         f"{type(exc).__name__}: {exc}", exc_info=True)
            return jsonify(_FAILED), 500
        return jsonify(view), 200

    @bp.route(_PATH, methods=["PUT"])
    @auth_required
    async def voice_note_settings_put():
        if settings is None:
            return jsonify(_NOT_CONFIGURED), 501
        body = await request.get_json(force=True, silent=True)
        try:
            change = await settings.change(g.user_id, body)
        except Exception as exc:
            logger.error(f"❌ [InboxSettings] voice notes write for user {g.user_id[:8]} failed: "
                         f"{type(exc).__name__}: {exc}", exc_info=True)
            return jsonify(_FAILED), 500
        if change.invalid is not None:
            return jsonify({"error": change.invalid.value}), 400
        if change.refused is not None:
            return jsonify({"error": change.refused.value}), _REFUSED[change.refused]
        return jsonify(change.view), 200
