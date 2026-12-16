"""The Cabinet's Inbox connections routes (Settings → Inbox, each box's "Connections"): what puts records into the
owner's inbox through the intake door (`/inbox-mcp`), seen and revoked one by one: the apps connected by OAuth and the
programs given an inbox key (`domain/inbox_key.py`). Behind the Cabinet gate (`auth_required` sets `g.user_id`,
`g.account_id`). The list and a revoke are settings, not items, and take no facts PIN (the memory inbox's apps routes
decide the same); a mint keeps the facts PIN (`facts_unlock_required`, 403 `facts_locked`): a session taken without the
PIN must not make a lasting credential.

- `GET /api/user/inbox/connections`: `{"connections": [...]}`, oldest first within each kind, the user's live `inbox`
  grants then their keys. A grant: `{kind: "oauth", grant_id, client_name, box, box_name, granted_at, last_active}`; a
  key: `{kind: "key", grant_id (the key's connection id), label, box, box_name, granted_at (created), last_active (last
  used, at most once a day)}`. `box` is the item type id the connection is bound to; `box_name` that type's name in the
  owner's UI language (the type id itself when it has no name); the times are ISO 8601 or null. With the key service
  the body also has `key_boxes: [{box, box_name}]`, the boxes a key may be minted for (the "New key" form).
- `POST /api/user/inbox/connections` `{box, label}`: mint a key bound to `box`. 201 `{key, grant_id, label, box,
  box_name}`: the raw key is in this one answer only, never stored or logged. 400 `{"error": "box_not_allowed"}` for a box
  whose intake spec admits no key, `label_invalid` for an empty or too long label, `invalid_body` for a body that is no
  object; 501 `{"error": "not_available"}` without the key service.
- `DELETE /api/user/inbox/connections/<grant_id>`: revoke one, of either kind (a key is deleted by its connection id,
  scoped to the caller's user and account). 200 `{"revoked": true}`; 404 `{"error": "not_found"}` unless it is one of
  the caller's own live inbox grants or keys (nothing is written then); the connection's next `send` is refused at once.

Without the authorization service there are no grants; without the key service no keys. An error is logged and answers
a fixed body; nothing here logs a key or a label.
"""
from typing import TYPE_CHECKING, Any, Callable, Dict, Optional

from quart import Blueprint, g, jsonify, request

from ..domain.inbox_key import InboxKey, InboxKeyRefused
from ..domain.mcp_resource import MCPResource
from ..domain.owner_inbox_delivery import TYPE_NAMES
from ..utils.logger import logger

if TYPE_CHECKING:
    from ..domain.mcp_worker_grant import WorkerGrant
    from ..ports.language_service_port import LanguageServicePort
    from ..services.inbox_key_service import InboxKeyService
    from ..services.localization_service import LocalizationService
    from ..services.mcp_authorization_service import MCPAuthorizationService

_FAILED = {"error": "Internal server error"}


def register_inbox_connections_routes(bp: Blueprint, auth_required: Callable, facts_unlock_required: Callable,
                                      mcp_authorization: Optional["MCPAuthorizationService"],
                                      language_service: Optional["LanguageServicePort"] = None,
                                      localization: Optional["LocalizationService"] = None,
                                      inbox_keys: Optional["InboxKeyService"] = None) -> None:
    """Add the connections routes to `bp`. `language_service` and `localization` name the boxes in the owner's language;
    without them a box shows its type id. `inbox_keys` serves the keys (mint, list, revoke)."""

    @bp.route("/api/user/inbox/connections", methods=["GET"])
    @auth_required
    async def inbox_connections():
        if mcp_authorization is None and inbox_keys is None:
            return jsonify({"connections": []}), 200
        try:
            grants = ([] if mcp_authorization is None
                      else await mcp_authorization.resource_grants(g.user_id, MCPResource.INBOX))
            keys = [] if inbox_keys is None else await inbox_keys.list_keys(g.user_id, g.account_id)
            name_of = await box_names(g.user_id, language_service, localization)
        except Exception as exc:
            logger.error(f"❌ [OwnerInbox] connections listing for user {g.user_id[:8]} failed: "
                         f"{type(exc).__name__}: {exc}", exc_info=True)
            return jsonify(_FAILED), 500
        body: Dict[str, Any] = {"connections": [_connection(grant, name_of) for grant in grants]
                                + [_key(key, name_of) for key in keys]}
        if inbox_keys is not None:
            body["key_boxes"] = [{"box": box, "box_name": name_of(box)} for box in inbox_keys.key_boxes]
        return jsonify(body), 200

    @bp.route("/api/user/inbox/connections", methods=["POST"])
    @auth_required
    @facts_unlock_required
    async def inbox_key_mint():
        if inbox_keys is None:
            return jsonify({"error": "not_available"}), 501
        payload = await request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"error": "invalid_body"}), 400
        try:
            minted = await inbox_keys.mint(g.user_id, g.account_id, payload.get("box"), payload.get("label"))
            name_of = await box_names(g.user_id, language_service, localization)
        except InboxKeyRefused as refused:
            return jsonify({"error": refused.reason.value}), 400
        except Exception as exc:
            logger.error(f"❌ [OwnerInbox] inbox key mint by user {g.user_id[:8]} failed: {type(exc).__name__}",
                         exc_info=True)
            return jsonify(_FAILED), 500
        record = minted.record
        return jsonify({"key": minted.key, "grant_id": record.connection_id, "label": record.label,
                        "box": record.box, "box_name": name_of(record.box)}), 201

    @bp.route("/api/user/inbox/connections/<grant_id>", methods=["DELETE"])
    @auth_required
    async def inbox_connection_revoke(grant_id: str):
        try:
            revoked = False
            if mcp_authorization is not None:
                grants = await mcp_authorization.resource_grants(g.user_id, MCPResource.INBOX)
                if any(grant.grant_id == grant_id for grant in grants):
                    await mcp_authorization.revoke_grant(g.user_id, grant_id)
                    revoked = True
            if not revoked and inbox_keys is not None:
                revoked = await inbox_keys.delete(g.user_id, g.account_id, grant_id)
        except Exception as exc:
            logger.error(f"❌ [OwnerInbox] connection revoke by user {g.user_id[:8]} failed: "
                         f"{type(exc).__name__}: {exc}", exc_info=True)
            return jsonify(_FAILED), 500
        if not revoked:
            return jsonify({"error": "not_found"}), 404
        logger.info(f"[OwnerInbox] user {g.user_id[:8]} revoked an inbox connection")
        return jsonify({"revoked": True}), 200


async def box_names(user_id: str, language_service: Optional["LanguageServicePort"],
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
    return {"kind": "oauth", "grant_id": grant.grant_id, "client_name": grant.client_name, "box": box,
            "box_name": name_of(box), "granted_at": grant.granted_at.isoformat() if grant.granted_at else None,
            "last_active": grant.last_refresh.isoformat() if grant.last_refresh else None}


def _key(key: InboxKey, name_of: Callable[[str], str]) -> Dict[str, Any]:
    return {"kind": "key", "grant_id": key.connection_id, "label": key.label, "box": key.box,
            "box_name": name_of(key.box), "granted_at": key.created_at.isoformat(),
            "last_active": key.last_used_at.isoformat() if key.last_used_at else None}
