"""The owner's administration area routes (CONFIG_OVERRIDE_HIERARCHY_RFC §4.1, §4.7-4.9), generic over the setting
registry: one route set serves every setting, nothing is per setting. All routes sit behind the owner gate
(`cabinet_owner.make_owner_only`: anyone else, signed in or not, gets 404) and over `ConfigAdminService`.

Target in the path (`<target>`): `system`, `account:<account_id>` or `user:<user_id>`; anything else is 404.

- `GET  /api/admin/probe` -> 200 `{}` for the owner (the page shows the Administration group only on 200).
- `GET  /api/admin/users` -> `{users: [UserSummary]}`; `GET /api/admin/accounts` -> `{accounts: [AccountSummary]}`.
- `GET  /api/admin/<target>/view` -> AdminView; the system view adds `read_only.provider_catalogue`
  (`{allowed_providers, models}`, the plain read-only data).
- `POST /api/admin/<target>/preview` body `{changes: [{ref, value}]}` -> Preview.
- `POST /api/admin/<target>/apply` body `{changes: [{ref, value}], expected}` (`expected` is the preview's) ->
  `{applied: true, preview}`.
- `POST /api/admin/<target>/actions/<action>/preview` -> ActionPreview;
  `POST .../actions/<action>/apply` body `{expected}` -> `{applied: true, preview}`.
  `<action>` is an `AdminAction` value.

`ref` is `SettingRef.token` (`key` or `key:member`); `value` null removes the stored value (the key inherits again);
for a SET (the whitelist) true adds the member and null removes it. Every domain object is serialized by one helper
(`to_json`): its field names verbatim (snake_case), enums as their values, refs as tokens, tuples and sets as lists,
mappings as objects; `Preview` also carries `requires_proof` (a property of the domain object).

Refusals (`{error, preview?}`): `passkey_required` 400 (the step-up answer of the channel-link route, never 401: the
client would refresh and re-send); `invalid`, `mixed_documents`, `wrong_target`, `owner_lock_refused` 400; `stale`,
`already_locked`, `not_locked` 409; `not_found`, `not_owner` 404. A preview that carries a refusal answers with the
same status and the preview. Without the service the routes answer 501. A failure answers 500 and never a trace.
"""
import dataclasses
from enum import Enum
from typing import Any, Callable, Dict, List, Mapping, Optional

from quart import Blueprint, g, jsonify, request

from ..domain.config_admin import (
    AdminAction, AdminActor, AdminRefusal, AdminTarget, ApplyResult, Preview, SettingChange,
)
from ..domain.provider_catalogue import ProviderCatalogue
from ..domain.setting_registry import Level, SettingRef
from ..services.config_admin_service import ConfigAdminService
from ..utils.logger import logger

_STATUS: Mapping[AdminRefusal, int] = {
    AdminRefusal.NOT_OWNER: 404,
    AdminRefusal.NOT_FOUND: 404,
    AdminRefusal.INVALID: 400,
    AdminRefusal.MIXED_DOCUMENTS: 400,
    AdminRefusal.PROOF_REQUIRED: 400,
    AdminRefusal.WRONG_TARGET: 400,
    AdminRefusal.OWNER_LOCK_REFUSED: 400,
    AdminRefusal.STALE: 409,
    AdminRefusal.ALREADY_LOCKED: 409,
    AdminRefusal.NOT_LOCKED: 409,
}
# The refusals whose answer carries nothing but the error: the step-up answer is the channel-link route's, and the
# other two reveal nothing of the area.
_BARE = frozenset({AdminRefusal.PROOF_REQUIRED, AdminRefusal.NOT_FOUND, AdminRefusal.NOT_OWNER})


def to_json(value: Any) -> Any:
    """Serialize a domain object of the area: dataclass -> object of its fields, Enum -> value, SettingRef -> token,
    mappings -> objects, tuples / lists -> arrays, sets -> sorted arrays."""
    if isinstance(value, SettingRef):
        return value.token
    if isinstance(value, Enum):
        return value.value
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        out = {f.name: to_json(getattr(value, f.name)) for f in dataclasses.fields(value)}
        if isinstance(value, Preview):
            out["requires_proof"] = value.requires_proof
        return out
    if isinstance(value, Mapping):
        return {str(k): to_json(v) for k, v in value.items()}
    if isinstance(value, (set, frozenset)):
        return sorted(to_json(v) for v in value)
    if isinstance(value, (list, tuple)):
        return [to_json(v) for v in value]
    return value


def parse_target(text: str) -> Optional[AdminTarget]:
    """`system`, `account:<id>` or `user:<id>`; None for anything else."""
    if text == Level.SYSTEM.value:
        return AdminTarget.system()
    kind, sep, ident = text.partition(":")
    if sep and ident:
        if kind == Level.ACCOUNT.value:
            return AdminTarget.account(ident)
        if kind == Level.USER.value:
            return AdminTarget.user(ident)
    return None


def _parse_changes(body: Any) -> Optional[List[SettingChange]]:
    raw = body.get("changes") if isinstance(body, dict) else None
    if not isinstance(raw, list):
        return None
    changes: List[SettingChange] = []
    for item in raw:
        if not isinstance(item, dict) or not isinstance(item.get("ref"), str) or not item["ref"] or "value" not in item:
            return None
        key, _, member = item["ref"].partition(":")
        changes.append(SettingChange(SettingRef(key, member or None), item["value"]))
    return changes


def _refusal_answer(refusal: AdminRefusal, preview: Any):
    body: Dict[str, Any] = {"error": refusal.value}
    if refusal not in _BARE and preview is not None:
        body["preview"] = to_json(preview)
    return jsonify(body), _STATUS[refusal]


def register_admin_routes(bp: Blueprint, owner_check: Callable, config_admin: Optional[ConfigAdminService],
                          provider_catalogue: Optional[ProviderCatalogue] = None) -> None:
    """Add the administration area's routes to `bp`; `owner_check` is the owner gate (`make_owner_only`).
    `provider_catalogue` is added to the system view as `read_only.provider_catalogue` (plain dict)."""

    def not_configured():
        return jsonify({"error": "Administration not configured"}), 501

    def failed(what: str, exc: Exception):
        logger.error(f"❌ [Admin] {what} failed: {type(exc).__name__}: {exc}", exc_info=True)
        return jsonify({"error": "Internal server error"}), 500

    async def body_of() -> Any:
        return await request.get_json(silent=True)

    @bp.route("/api/admin/probe", methods=["GET"])
    @owner_check
    async def admin_probe():
        return jsonify({}), 200

    @bp.route("/api/admin/users", methods=["GET"])
    @owner_check
    async def admin_users():
        if config_admin is None:
            return not_configured()
        try:
            return jsonify({"users": to_json(await config_admin.list_users())}), 200
        except Exception as exc:
            return failed("listing users", exc)

    @bp.route("/api/admin/accounts", methods=["GET"])
    @owner_check
    async def admin_accounts():
        if config_admin is None:
            return not_configured()
        try:
            return jsonify({"accounts": to_json(await config_admin.list_accounts())}), 200
        except Exception as exc:
            return failed("listing accounts", exc)

    @bp.route("/api/admin/<target>/view", methods=["GET"])
    @owner_check
    async def admin_view(target: str):
        if config_admin is None:
            return not_configured()
        parsed = parse_target(target)
        if parsed is None:
            return jsonify({"error": "not_found"}), 404
        try:
            view = await config_admin.view(parsed)
        except Exception as exc:
            return failed("view", exc)
        if view.refusal is not None:
            return _refusal_answer(view.refusal, None)
        body = to_json(view)
        if parsed.level is Level.SYSTEM and provider_catalogue is not None:
            body["read_only"]["provider_catalogue"] = provider_catalogue.plain()
        return jsonify(body), 200

    @bp.route("/api/admin/<target>/preview", methods=["POST"])
    @owner_check
    async def admin_preview(target: str):
        if config_admin is None:
            return not_configured()
        parsed = parse_target(target)
        if parsed is None:
            return jsonify({"error": "not_found"}), 404
        changes = _parse_changes(await body_of())
        if changes is None:
            return jsonify({"error": "body"}), 400
        try:
            preview = await config_admin.preview(parsed, changes)
        except Exception as exc:
            return failed("preview", exc)
        if preview.refusal is not None:
            return _refusal_answer(preview.refusal, preview)
        return jsonify(to_json(preview)), 200

    @bp.route("/api/admin/<target>/apply", methods=["POST"])
    @owner_check
    async def admin_apply(target: str):
        if config_admin is None:
            return not_configured()
        parsed = parse_target(target)
        if parsed is None:
            return jsonify({"error": "not_found"}), 404
        body = await body_of()
        changes = _parse_changes(body)
        expected = body.get("expected") if isinstance(body, dict) else None
        if changes is None or not isinstance(expected, dict):
            return jsonify({"error": "body"}), 400
        try:
            result = await config_admin.apply(AdminActor(g.user_id, g.session_id), parsed, changes, expected)
        except Exception as exc:
            return failed("apply", exc)
        return _apply_answer(result)

    @bp.route("/api/admin/<target>/actions/<action>/preview", methods=["POST"])
    @owner_check
    async def admin_action_preview(target: str, action: str):
        if config_admin is None:
            return not_configured()
        parsed, which = parse_target(target), _action(action)
        if parsed is None or which is None:
            return jsonify({"error": "not_found"}), 404
        try:
            preview = await config_admin.preview_action(parsed, which)
        except Exception as exc:
            return failed("action preview", exc)
        if preview.refusal is not None:
            return _refusal_answer(preview.refusal, preview)
        return jsonify(to_json(preview)), 200

    @bp.route("/api/admin/<target>/actions/<action>/apply", methods=["POST"])
    @owner_check
    async def admin_action_apply(target: str, action: str):
        if config_admin is None:
            return not_configured()
        parsed, which = parse_target(target), _action(action)
        if parsed is None or which is None:
            return jsonify({"error": "not_found"}), 404
        body = await body_of()
        expected = body.get("expected") if isinstance(body, dict) else None
        if not isinstance(expected, dict):
            return jsonify({"error": "body"}), 400
        try:
            result = await config_admin.apply_action(AdminActor(g.user_id, g.session_id), parsed, which, expected)
        except Exception as exc:
            return failed("action apply", exc)
        return _apply_answer(result)


def _action(text: str) -> Optional[AdminAction]:
    try:
        return AdminAction(text)
    except ValueError:
        return None


def _apply_answer(result: ApplyResult):
    if result.refusal is not None:
        return _refusal_answer(result.refusal, result.preview)
    return jsonify({"applied": result.applied, "preview": to_json(result.preview)}), 200
