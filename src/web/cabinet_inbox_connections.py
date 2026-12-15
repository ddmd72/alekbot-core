"""The Cabinet's Inbox connections routes: the apps that put records into the owner's inbox through the intake door
(`/inbox-mcp`), seen and revoked one by one. Behind the Cabinet gate (`auth_required` sets `g.user_id`) and the facts PIN
(`facts_unlock_required`), as the other owner-inbox routes.

- `GET /api/user/inbox/connections`: `{"connections": [{grant_id, client_name, box, box_name, granted_at, last_active}]}`,
  the user's live `inbox` grants, oldest first. `box` is the item type id the grant is bound to; `box_name` that type's
  name in the owner's UI language (the type id itself when it has no name); the times are ISO 8601 or null.
- `DELETE /api/user/inbox/connections/<grant_id>`: revoke one. 200 `{"revoked": true}`; 404 `{"error": "not_found"}`
  unless the grant is one of the caller's own live inbox grants (nothing is written then); the connection's next
  `put_record` is refused at once.

Without the authorization service the list is empty and a revoke answers 404. An error is logged and answers a fixed body.
"""
from typing import TYPE_CHECKING, Any, Callable, Dict, Optional

from quart import Blueprint, g, jsonify

from ..domain.mcp_resource import MCPResource
from ..domain.owner_inbox_delivery import TYPE_NAMES
from ..utils.logger import logger

if TYPE_CHECKING:
    from ..domain.mcp_worker_grant import WorkerGrant
    from ..ports.language_service_port import LanguageServicePort
    from ..services.localization_service import LocalizationService
    from ..services.mcp_authorization_service import MCPAuthorizationService

_FAILED = {"error": "Internal server error"}


def register_inbox_connections_routes(bp: Blueprint, auth_required: Callable, facts_unlock_required: Callable,
                                      mcp_authorization: Optional["MCPAuthorizationService"],
                                      language_service: Optional["LanguageServicePort"] = None,
                                      localization: Optional["LocalizationService"] = None) -> None:
    """Add the connections routes to `bp`. `language_service` and `localization` name the boxes in the owner's language;
    without them a box shows its type id."""

    @bp.route("/api/user/inbox/connections", methods=["GET"])
    @auth_required
    @facts_unlock_required
    async def inbox_connections():
        if mcp_authorization is None:
            return jsonify({"connections": []}), 200
        try:
            grants = await mcp_authorization.resource_grants(g.user_id, MCPResource.INBOX)
            name_of = await _box_names(g.user_id, language_service, localization)
        except Exception as exc:
            logger.error(f"❌ [OwnerInbox] connections listing for user {g.user_id[:8]} failed: "
                         f"{type(exc).__name__}: {exc}", exc_info=True)
            return jsonify(_FAILED), 500
        return jsonify({"connections": [_connection(grant, name_of) for grant in grants]}), 200

    @bp.route("/api/user/inbox/connections/<grant_id>", methods=["DELETE"])
    @auth_required
    @facts_unlock_required
    async def inbox_connection_revoke(grant_id: str):
        if mcp_authorization is None:
            return jsonify({"error": "not_found"}), 404
        try:
            grants = await mcp_authorization.resource_grants(g.user_id, MCPResource.INBOX)
            if not any(grant.grant_id == grant_id for grant in grants):
                return jsonify({"error": "not_found"}), 404
            await mcp_authorization.revoke_grant(g.user_id, grant_id)
        except Exception as exc:
            logger.error(f"❌ [OwnerInbox] connection revoke by user {g.user_id[:8]} failed: "
                         f"{type(exc).__name__}: {exc}", exc_info=True)
            return jsonify(_FAILED), 500
        logger.info(f"[OwnerInbox] user {g.user_id[:8]} revoked an inbox connection")
        return jsonify({"revoked": True}), 200


async def _box_names(user_id: str, language_service: Optional["LanguageServicePort"],
                     localization: Optional["LocalizationService"]) -> Callable[[str], str]:
    """A box's name in the owner's UI language; the type id for a box with no name or without localization."""
    if language_service is None or localization is None:
        return lambda box: box
    language = await language_service.resolve_ui_language(user_id)

    def name_of(box: str) -> str:
        message = TYPE_NAMES.get(box)
        return localization.get_ui_string(language, message) if message is not None else box
    return name_of


def _connection(grant: "WorkerGrant", name_of: Callable[[str], str]) -> Dict[str, Any]:
    box = grant.box or ""
    return {"grant_id": grant.grant_id, "client_name": grant.client_name, "box": box, "box_name": name_of(box),
            "granted_at": grant.granted_at.isoformat() if grant.granted_at else None,
            "last_active": grant.last_refresh.isoformat() if grant.last_refresh else None}
