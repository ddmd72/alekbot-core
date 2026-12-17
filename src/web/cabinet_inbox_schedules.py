"""The Cabinet's box schedule routes (Settings → Inbox, one row per box; VOICE_NOTES_RFC §9.5, §9.10), behind the
Cabinet gate (`auth_required` sets `g.user_id`). Settings, not items: no facts PIN, as the memory inbox's settings routes.

- `GET /api/user/inbox/schedules`: `{"boxes": [{"box", "name", "schedule", "run_times", "interval_days",
  "quiet_hours"}, ...]}`, one entry per box this process serves, in registration order: the schedule that applies to the
  signed-in user now (`inbox_schedule_edit.schedule_view`) and the box's name in the owner's UI language (its type id
  without localization or a name).
- `PUT /api/user/inbox/schedules/<box>`, body: one schedule's whole state, `{"schedule": "daily" | "interval" |
  "immediate" | "on_demand"}` and any of that schedule's own fields (`run_times` for daily and interval, `interval_days`
  for interval, which needs it, `quiet_hours` for immediate, shared by every box). The other schedules' values of that
  box are removed (`inbox_schedule_edit`). 200 with the box's new state `{"schedule", "run_times", "interval_days",
  "quiet_hours"}`; 400 `{"error": "body" | "schedule" | "field" | "run_times" | "interval_days" | "quiet_hours"}`; 404
  `not_found` (a box this process does not serve, or no such user); 409 `stale` (the stored values moved meanwhile:
  read again).

Only the signed-in user's own USER level is read or written. An answered route never answers 401 (the gate does,
`src/web/CLAUDE.md`). Without the service (no owner inbox in this process) the routes answer 501; an error is logged and
answers a fixed body.
"""
from typing import TYPE_CHECKING, Callable, Optional

from quart import Blueprint, g, jsonify, request

from ..domain.inbox_schedule_edit import ScheduleChangeRefusal
from ..utils.logger import logger
from .cabinet_inbox_connections import box_names

if TYPE_CHECKING:
    from ..ports.language_service_port import LanguageServicePort
    from ..services.inbox_schedule_settings_service import InboxScheduleSettingsService
    from ..services.localization_service import LocalizationService

_PATH = "/api/user/inbox/schedules"
_NOT_CONFIGURED = {"error": "Inbox not configured"}
_FAILED = {"error": "Internal server error"}
_REFUSED = {ScheduleChangeRefusal.NOT_FOUND: 404, ScheduleChangeRefusal.STALE: 409}


def register_inbox_schedule_routes(bp: Blueprint, auth_required: Callable,
                                   schedules: Optional["InboxScheduleSettingsService"],
                                   language_service: Optional["LanguageServicePort"] = None,
                                   localization: Optional["LocalizationService"] = None) -> None:
    """Add the two routes to `bp`. `language_service` and `localization` name the boxes in the owner's language."""

    @bp.route(_PATH, methods=["GET"])
    @auth_required
    async def inbox_schedules_get():
        if schedules is None:
            return jsonify(_NOT_CONFIGURED), 501
        try:
            views = await schedules.views(g.user_id)
            name_of = await box_names(g.user_id, language_service, localization)
        except Exception as exc:
            logger.error(f"❌ [InboxSettings] schedules read for user {g.user_id[:8]} failed: "
                         f"{type(exc).__name__}: {exc}", exc_info=True)
            return jsonify(_FAILED), 500
        return jsonify({"boxes": [{"box": box, "name": name_of(box), **view} for box, view in views.items()]}), 200

    @bp.route(f"{_PATH}/<box>", methods=["PUT"])
    @auth_required
    async def inbox_schedule_put(box: str):
        if schedules is None:
            return jsonify(_NOT_CONFIGURED), 501
        body = await request.get_json(force=True, silent=True)
        try:
            change = await schedules.change(g.user_id, box, body)
        except Exception as exc:
            logger.error(f"❌ [InboxSettings] schedule write of a box for user {g.user_id[:8]} failed: "
                         f"{type(exc).__name__}: {exc}", exc_info=True)
            return jsonify(_FAILED), 500
        if change.invalid is not None:
            return jsonify({"error": change.invalid.value}), 400
        if change.refused is not None:
            return jsonify({"error": change.refused.value}), _REFUSED[change.refused]
        return jsonify(change.view), 200
