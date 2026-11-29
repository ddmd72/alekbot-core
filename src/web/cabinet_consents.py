"""The Cabinet's consent routes (decisions/consent_records_and_legal_pages.md), behind the Cabinet gate (`g.user_id`).

- `GET /api/consents`: per kind, in the order the Cabinet lists them, `{current_version, accepted_version, accepted_at,
  current, position, connectors}`; the two accepted fields are null until the user accepted that text once, `connectors` is the
  connector kinds whose spec carries this consent (the Cabinet names no kind of its own), `position` where the
  Cabinet lists it (JSON object keys come back sorted).
- `POST /api/consents/<kind>`: body `{version}` records the acceptance now. 404 for an unknown kind, 400 for a body that is
  not an object, 409 `not_current` when the version is not the text's current one (the page showed an older text).
"""
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterable

from quart import Blueprint, g, jsonify, request

from ..domain.consent import CURRENT_VERSIONS, ConsentKind, ConsentRecord, is_current
from ..domain.connector_spec import ConnectorSpec
from ..domain.user import UserProfile
from ..ports.user_repository import UserRepository
from ..utils.logger import logger


def consent_view(user: UserProfile, specs: Iterable[ConnectorSpec] = ()) -> Dict[str, Any]:
    """The consents of `user` as the Cabinet shows them, one entry per kind."""
    view: Dict[str, Any] = {}
    for position, kind in enumerate(ConsentKind):
        record = user.consents.get(kind.value)
        view[kind.value] = {
            "current_version": CURRENT_VERSIONS[kind],
            "accepted_version": record.version if record else None,
            "accepted_at": record.accepted_at.isoformat() if record else None,
            "current": is_current(kind, record),
            "position": position,
            "connectors": [spec.kind for spec in specs if spec.consent is kind],
        }
    return view


def register_consent_routes(bp: Blueprint, auth_required: Callable, user_repo: UserRepository,
                            connector_specs: Callable[[], Iterable[ConnectorSpec]] = lambda: ()) -> None:
    @bp.route("/api/consents", methods=["GET"])
    @auth_required
    async def list_consents():
        user = await user_repo.get_user(g.user_id)
        if user is None:
            return jsonify({"error": "User not found"}), 404
        return jsonify(consent_view(user, connector_specs())), 200

    @bp.route("/api/consents/<kind>", methods=["POST"])
    @auth_required
    async def accept_consent(kind: str):
        try:
            consent = ConsentKind(kind)
        except ValueError:
            return jsonify({"error": "Unknown consent"}), 404
        body = await request.get_json(force=True, silent=True)
        if not isinstance(body, dict):
            return jsonify({"error": "request body must be a JSON object"}), 400
        if body.get("version") != CURRENT_VERSIONS[consent]:
            return jsonify({"error": "not_current", "current_version": CURRENT_VERSIONS[consent]}), 409
        user = await user_repo.get_user(g.user_id)
        if user is None:
            return jsonify({"error": "User not found"}), 404
        user.consents[consent.value] = ConsentRecord(version=CURRENT_VERSIONS[consent],
                                                     accepted_at=datetime.now(timezone.utc))
        await user_repo.update_user_fields(user, (f"consents.{consent.value}",))
        logger.info(f"Consent accepted: user={g.user_id[:8]} kind={consent.value} version={CURRENT_VERSIONS[consent]}")
        return jsonify(consent_view(user, connector_specs())[consent.value]), 200
