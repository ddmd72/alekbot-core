"""The Cabinet's devices list, its logouts and the passkey routes (CABINET_DEVICE_SESSIONS_RFC §7.3, §7.5, §7.6).

Behind the Cabinet gate:
- `GET  /api/user/devices` — the caller's live sessions: the plain line (device, client, browser, sign-in kind, how
  long ago it was active, the city and country it signed in from), label, platform hint, created, last used and `is_current` (the session the request's own token names; a token without `sid` marks no row).
- `POST /api/user/devices/current/screen` — the page's screen metrics (`width`, `height`, `dpr`, `touch`), sent once per
  session: the model hint of the caller's own session only, set once (`DeviceSessionService.annotate_screen`); JSON
  only, a 1 KiB body cap; `{"hint": false}` when nothing was written.
- `POST /api/user/devices/<sid>/logout` — one row's "Log out"; another user's sid is refused like an unknown one (404).
- `POST /api/user/devices/logout-others` — every live session but the current one; refused (400) when the token names
  no session, since "the others" is then unknown.
- `POST /api/user/devices/logout-all` — the kill switch (`revoke_all`, reason `kill_switch`), this device included.
- `GET  /api/user/passkeys` — the caller's live passkeys (listed under the sessions, each with "Remove") and `offer`:
  whether this session was signed in with Google, so the page may offer "Add Face ID" once (it remembers a dismissal
  per browser).
- `POST /api/user/passkeys/register/options` and `/register/verify` — enrolment from this session ("Add Face ID for
  faster sign-in"); the user is loaded with `resume_session`, so an inactive or de-listed user cannot add one.
- `POST /api/user/passkeys/<cred_hash>/remove` — revoke one of the caller's passkeys; another user's is 404.
- `POST /api/user/passkeys/step-up/options` and `/step-up/verify` — the passkey a voice call start needs (§7.3, §13
  decision 1): `options` answers `{"required": false}` when the call may start as it is, else the assertion options;
  `verify` records the assertion on this session.

The app key (NATIVE_CALL_APP_RFC §5.3), the second key kind, has its own routes of the same shape; a session answers only
on the routes of its client's kind (`wrong_client`, 400, otherwise):
- `POST /api/user/app-key/register/options` and `/register/verify` — an `app` session registers its Face ID key (the v2
  hybrid pair, `passkey_app_key.py`), the body of `verify` carrying `{"credential": {"public_key", "mldsa_public_key",
  "signature", "mldsa_signature"}, "install_id"}` (about 7.2 KB); 201 `{"passkey", "key_id"}`. An assertion (step-up,
  sign-in) carries `{"credential": {"key_id", "signature", "mldsa_signature"}}`.
- `POST /api/user/capture-key/register/options` and `/register/verify` — the same ceremony for the capture key
  (VOICE_NOTES_RFC §6.2), a second key pair of the app that only signs voice note uploads; its own cookie, the same body
  and answer (`install_id` included).
- `POST /api/user/app-key/step-up/options` and `/step-up/verify` — the app key a call start of an `app` session needs;
  the options also name the session, so the app never persists it.

Anonymous by design (the sign-in page runs them before any session exists):
- `POST /auth/app-key/options` and `/auth/app-key/verify` — sign-in with the app key: the same stored-identity checks,
  a new `app_key` session of client `app`, and the tokens in the body (`session_token_body`, `Cache-Control: no-store`,
  no cookies: the app writes them itself).
- `POST /auth/passkey/options` — a sign-in challenge for any passkey of this relying party.
- `POST /auth/passkey/verify` — the assertion; on success the same stored-identity checks as a refresh
  (`resume_session`: active user, whitelisted email, existing account), a new `passkey` session, the session cookies
  as the Google callback sets them, and `{"next": <safe path>}` for the page to go to.

Each ceremony's nonce travels in its own short-lived `__Host-` cookie (HttpOnly, SameSite=Strict, the challenge's TTL),
so a sign-in, an enrolment and a step-up running in parallel tabs do not overwrite each other. A refusal of a gated
ceremony is 400, never 401: `authFetch` answers a 401 by refreshing and re-sending, and a re-sent nonce is spent.
Without the passkey service every passkey route answers 501.

`label` and `platform_hint` are User-Agent text: untrusted. They travel in JSON as data, and the page escapes them.
"""
import base64
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Dict, Optional

from quart import Blueprint, g, jsonify, make_response, request

from ..domain.device_label import describe_app_device, describe_device
from ..domain.device_line import describe_session
from ..domain.device_session import DeviceSession, SessionAuthKind, SessionClient, SessionRevokeReason
from ..domain.device_session_policy import app_device_key_of, device_key_of
from ..domain.exceptions import AccessDeniedError
from ..domain.passkey import Passkey, PasskeyKind
from ..domain.passkey_ceremony import PasskeyFreshRequired, PasskeyRejected
from ..domain.safe_redirect import safe_return_path
from ..services.device_session_service import DeviceSessionService
from ..utils.logger import logger
from .cabinet_auth import (
    CabinetSessionVerifier, device_cookie_value, make_auth_required, session_token_body, set_device_cookie,
    set_session_cookies, sign_in_address,
)

if TYPE_CHECKING:
    from ..services.authentication_service import AuthenticationService
    from ..services.passkey_service import PasskeyService

SIGN_IN_COOKIE = "__Host-passkey-sign-in"
REGISTER_COOKIE = "__Host-passkey-register"
STEP_UP_COOKIE = "__Host-passkey-step-up"
APP_KEY_REGISTER_COOKIE = "__Host-app-key-register"
APP_KEY_STEP_UP_COOKIE = "__Host-app-key-step-up"
APP_KEY_SIGN_IN_COOKIE = "__Host-app-key-sign-in"
# The body of an anonymous route: a passkey assertion is about 1-2 KiB; the biggest legitimate body (the key register
# body, ~7.2 KB) is another, signed-in route.
ANONYMOUS_BODY_CAP_BYTES = 16 * 1024
SCREEN_BODY_CAP_BYTES = 1024          # four numbers
CAPTURE_KEY_REGISTER_COOKIE = "__Host-capture-key-register"
_NONCE_FLAGS: Dict[str, Any] = {"secure": True, "httponly": True, "samesite": "Strict", "path": "/"}


def _row(session: DeviceSession, current_sid: Optional[str], now: datetime) -> dict:
    """One session of the list (`device` is the screen's model hint when known). The page draws only `device`,
    `client`, `browser`, `calls`, `city`, `country`, `created_at`, `age_unit`, `age_n` and `is_current` (the plain
    line, `device_line.describe_session`) and uses `sid`
    to wire "Log out"; `label`, `auth_kind` and the other dates stay for other readers. `city` and `country` are the
    sign-in place's names (None when unknown); the address it was named from is not stored, so it is never in a row,
    and neither is the device key."""
    line = describe_session(session, now)
    return {
        "device": line.model_hint or line.device,
        "client": line.client.value,
        "browser": line.browser,
        "calls": line.calls,
        "age_unit": line.age_unit.value,
        "age_n": line.age_n,
        "city": line.city,
        "country": line.country,
        "sid": session.sid,
        "label": session.label,
        "platform_hint": session.platform_hint,
        "auth_kind": session.auth_kind.value,
        "created_at": session.created_at.isoformat(),
        "last_seen_at": session.last_seen_at.isoformat(),
        "is_current": current_sid is not None and session.sid == current_sid,
    }


def _passkey_row(passkey: Passkey) -> dict:
    return {
        "id": passkey.cred_hash,
        "kind": passkey.kind.value,
        "label": passkey.label,
        "platform_hint": passkey.platform_hint,
        "synced": passkey.backup_eligible,
        "created_at": passkey.created_at.isoformat(),
        "last_used_at": passkey.last_used_at.isoformat() if passkey.last_used_at else None,
    }


async def _credential() -> Optional[Dict[str, Any]]:
    """The browser's credential from a `{"credential": {...}}` JSON body; None for any other body."""
    body = await request.get_json(silent=True)
    credential = body.get("credential") if isinstance(body, dict) else None
    return credential if isinstance(credential, dict) else None


async def _with_nonce(body: Dict[str, Any], cookie: str, nonce: str, ttl_s: int):
    response = await make_response(jsonify(body), 200)
    response.set_cookie(cookie, nonce, max_age=ttl_s, **_NONCE_FLAGS)
    return response


def _spend(response: Any, cookie: str) -> None:
    response.delete_cookie(cookie, **_NONCE_FLAGS)


def create_device_auth_blueprint(verifier: CabinetSessionVerifier, device_sessions: DeviceSessionService,
                                 passkeys: Optional["PasskeyService"] = None,
                                 auth_service: Optional["AuthenticationService"] = None) -> Blueprint:
    """The devices routes over `device_sessions`; the passkey routes over `passkeys` and `auth_service` (both or
    neither: without them every passkey route answers 501)."""
    bp = Blueprint("device_auth", __name__)
    auth_required = make_auth_required(verifier)

    def _current_sid() -> Optional[str]:
        """The `sid` of the verified, live token the gate just accepted (`g.session_id`)."""
        sid = getattr(g, "session_id", None)
        return sid if isinstance(sid, str) and sid else None

    def _unconfigured():
        return jsonify({"error": "Passkeys not configured"}), 501

    def _wrong_client():
        # 400, never 401, as every refusal of a gated ceremony: a session of one client on the routes of the other.
        return jsonify({"error": "wrong_client"}), 400

    def _passkey_required():
        # 400, never 401: authFetch answers a 401 with a refresh and a re-send (src/web/CLAUDE.md).
        return jsonify({"error": "passkey_required"}), 400

    @bp.route("/api/user/devices", methods=["GET"])
    @auth_required
    async def list_devices():
        current = _current_sid()
        sessions = await device_sessions.list_for_user(g.user_id)
        now = datetime.now(timezone.utc)
        return jsonify({"devices": [_row(s, current, now) for s in sessions]}), 200

    @bp.route("/api/user/devices/current/screen", methods=["POST"])
    @auth_required
    async def annotate_screen():
        """The page's screen metrics, once per session: a model hint for this session only (`screen_model`)."""
        request.max_content_length = SCREEN_BODY_CAP_BYTES
        raw = await request.get_data()      # read under the cap here: `get_json(silent=True)` would swallow a 413
        if len(raw) > SCREEN_BODY_CAP_BYTES:
            return jsonify({"error": "too_large"}), 413
        current = _current_sid()
        if current is None or not request.is_json:
            return jsonify({"error": "Invalid request"}), 400
        body = await request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify({"error": "Invalid request"}), 400
        written = await device_sessions.annotate_screen(
            g.user_id, current, width=body.get("width"), height=body.get("height"), pixel_ratio=body.get("dpr"),
            touch_points=body.get("touch"))
        return jsonify({"hint": written}), 200

    @bp.route("/api/user/devices/<sid>/logout", methods=["POST"])
    @auth_required
    async def logout_device(sid: str):
        if not await device_sessions.revoke(g.user_id, sid, SessionRevokeReason.DEVICE_LIST):
            return jsonify({"error": "No such device"}), 404
        return jsonify({"revoked": 1, "current": sid == _current_sid()}), 200

    @bp.route("/api/user/devices/logout-others", methods=["POST"])
    @auth_required
    async def logout_others():
        current = _current_sid()
        revoked = 0
        for session in await device_sessions.list_for_user(g.user_id):
            if session.sid != current and await device_sessions.revoke(
                    g.user_id, session.sid, SessionRevokeReason.DEVICE_LIST):
                revoked += 1
        return jsonify({"revoked": revoked}), 200

    @bp.route("/api/user/devices/logout-all", methods=["POST"])
    @auth_required
    async def logout_all():
        revoked = await device_sessions.revoke_all(g.user_id, SessionRevokeReason.KILL_SWITCH)
        logger.warning(f"⛔ Cabinet kill switch: user={g.user_id[:8]} revoked={revoked}")
        return jsonify({"revoked": revoked}), 200

    # ------------------------------------------------------------------ passkeys of the signed-in user

    @bp.route("/api/user/passkeys", methods=["GET"])
    @auth_required
    async def list_passkeys():
        if passkeys is None:
            return _unconfigured()
        session = await device_sessions.current(g.user_id, g.session_id)
        live = await passkeys.live_passkeys(g.user_id)
        offer = session is not None and session.auth_kind is SessionAuthKind.GOOGLE
        return jsonify({"passkeys": [_passkey_row(p) for p in live], "offer": offer}), 200

    @bp.route("/api/user/passkeys/register/options", methods=["POST"])
    @auth_required
    async def register_options():
        if passkeys is None or auth_service is None:
            return _unconfigured()
        session = await device_sessions.current(g.user_id, g.session_id)
        if session is None:
            return jsonify({"error": "Session ended"}), 400
        try:
            user, _ = await auth_service.resume_session(g.user_id)
        except AccessDeniedError:
            return jsonify({"error": "Access not authorized"}), 403
        try:
            start = await passkeys.begin_registration(user, session)
        except PasskeyFreshRequired:
            return _passkey_required()
        except PasskeyRejected:
            return _wrong_client()
        return await _with_nonce({"options": start.options}, REGISTER_COOKIE, start.nonce, passkeys.CHALLENGE_TTL_S)

    @bp.route("/api/user/passkeys/register/verify", methods=["POST"])
    @auth_required
    async def register_verify():
        if passkeys is None or auth_service is None:
            return _unconfigured()
        nonce, credential = request.cookies.get(REGISTER_COOKIE), await _credential()
        if not nonce or credential is None:
            return jsonify({"error": "No passkey ceremony to finish"}), 400
        session = await device_sessions.current(g.user_id, g.session_id)
        if session is None:
            return jsonify({"error": "Session ended"}), 400
        try:
            user, _ = await auth_service.resume_session(g.user_id)
        except AccessDeniedError:
            return jsonify({"error": "Access not authorized"}), 403
        try:
            passkey = await passkeys.finish_registration(nonce, credential, user, session)
        except PasskeyFreshRequired:
            response = await make_response(jsonify({"error": "passkey_required"}), 400)
        except PasskeyRejected:
            response = await make_response(jsonify({"error": "passkey_refused"}), 400)
        else:
            response = await make_response(jsonify({"passkey": _passkey_row(passkey)}), 201)
        _spend(response, REGISTER_COOKIE)
        return response

    @bp.route("/api/user/passkeys/<cred_hash>/remove", methods=["POST"])
    @auth_required
    async def remove_passkey(cred_hash: str):
        if passkeys is None:
            return _unconfigured()
        session = await device_sessions.current(g.user_id, g.session_id)
        if session is None:
            return jsonify({"error": "Session ended"}), 400
        try:
            removed = await passkeys.remove(g.user_id, cred_hash, session)
        except PasskeyFreshRequired:
            return _passkey_required()
        if not removed:
            return jsonify({"error": "No such passkey"}), 404
        return jsonify({"removed": 1}), 200

    @bp.route("/api/user/passkeys/step-up/options", methods=["POST"])
    @auth_required
    async def step_up_options():
        if passkeys is None:
            return _unconfigured()
        if await passkeys.call_start_allowed(g.user_id, g.session_id):
            return jsonify({"required": False}), 200
        try:
            start = await passkeys.begin_step_up(g.user_id, g.session_id)
        except PasskeyRejected:
            return _wrong_client()
        return await _with_nonce({"required": True, "options": start.options}, STEP_UP_COOKIE, start.nonce,
                                 passkeys.CHALLENGE_TTL_S)

    @bp.route("/api/user/passkeys/step-up/verify", methods=["POST"])
    @auth_required
    async def step_up_verify():
        if passkeys is None:
            return _unconfigured()
        nonce, credential = request.cookies.get(STEP_UP_COOKIE), await _credential()
        if not nonce or credential is None:
            return jsonify({"error": "No passkey ceremony to finish"}), 400
        try:
            await passkeys.finish_step_up(nonce, credential, g.user_id, g.session_id)
        except PasskeyRejected:
            response = await make_response(jsonify({"error": "passkey_refused"}), 400)
        else:
            response = await make_response(jsonify({"ok": True}), 200)
        _spend(response, STEP_UP_COOKIE)
        return response

    # ------------------------------------------------------------------ passkey sign-in (anonymous)

    @bp.route("/auth/passkey/options", methods=["POST"])
    async def sign_in_options():
        if passkeys is None or auth_service is None:
            return _unconfigured()
        start = await passkeys.begin_sign_in()
        return await _with_nonce({"options": start.options}, SIGN_IN_COOKIE, start.nonce, passkeys.CHALLENGE_TTL_S)

    @bp.route("/auth/passkey/verify", methods=["POST"])
    async def sign_in_verify():
        if passkeys is None or auth_service is None:
            return _unconfigured()
        body = await request.get_json(silent=True)
        nonce = request.cookies.get(SIGN_IN_COOKIE)
        credential = body.get("credential") if isinstance(body, dict) else None
        if not nonce or not isinstance(credential, dict):
            return jsonify({"error": "No passkey ceremony to finish"}), 400
        next_url = safe_return_path(body.get("next"))
        device_cookie = device_cookie_value(request.cookies)
        try:
            user_id = await passkeys.finish_sign_in(nonce, credential)
            user, account = await auth_service.resume_session(user_id)
        except PasskeyRejected:
            response = await make_response(jsonify({"error": "passkey_refused"}), 401)
        except AccessDeniedError:
            # The same refusal as a refresh of this user: inactive, de-listed, or without an account (logged there).
            response = await make_response(jsonify({"error": "access_denied"}), 403)
        else:
            label, platform_hint = describe_device(request.headers.get("User-Agent", ""), next_url)
            session, access_token, refresh_secret = await device_sessions.start(
                user, account, label=label, platform_hint=platform_hint, auth_kind=SessionAuthKind.PASSKEY,
                address=sign_in_address(request.headers), device_key=device_key_of(device_cookie))
            logger.info(f"✅ Passkey sign-in success - user: {user.user_id}, sid: {session.sid[:8]}")
            response = await make_response(jsonify({"next": next_url}), 200)
            set_session_cookies(response, session, access_token, refresh_secret)
            set_device_cookie(response, device_cookie)
        _spend(response, SIGN_IN_COOKIE)
        return response

    # ------------------------------------------------------------------ app key of the signed-in app session

    async def _app_session():
        """The caller's own live session when it belongs to the app; None for a web session or one that ended."""
        session = await device_sessions.current(g.user_id, g.session_id)
        return session if session is not None and session.client is SessionClient.APP else None

    async def _register_options(kind: PasskeyKind, cookie: str):
        if passkeys is None or auth_service is None:
            return _unconfigured()
        session = await _app_session()
        if session is None:
            return _wrong_client()
        try:
            user, _ = await auth_service.resume_session(g.user_id)
        except AccessDeniedError:
            return jsonify({"error": "Access not authorized"}), 403
        try:
            start = await passkeys.begin_registration(user, session, kind=kind)
        except PasskeyFreshRequired:
            return _passkey_required()
        except PasskeyRejected:
            return jsonify({"error": "passkey_refused"}), 400
        return await _with_nonce({"options": start.options}, cookie, start.nonce, passkeys.CHALLENGE_TTL_S)

    async def _register_verify(kind: PasskeyKind, cookie: str, label: str):
        if passkeys is None or auth_service is None:
            return _unconfigured()
        nonce, credential = request.cookies.get(cookie), await _credential()
        if not nonce or credential is None:
            return jsonify({"error": f"No {label} ceremony to finish"}), 400
        session = await _app_session()
        if session is None:
            return _wrong_client()
        try:
            user, _ = await auth_service.resume_session(g.user_id)
        except AccessDeniedError:
            return jsonify({"error": "Access not authorized"}), 403
        body = await request.get_json(silent=True)
        try:
            passkey = await passkeys.finish_registration(
                nonce, credential, user, session, kind=kind, install_id=body.get("install_id"))
        except PasskeyFreshRequired:
            response = await make_response(jsonify({"error": "passkey_required"}), 400)
        except PasskeyRejected:
            response = await make_response(jsonify({"error": "passkey_refused"}), 400)
        else:
            key_id = base64.urlsafe_b64encode(passkey.credential_id).rstrip(b"=").decode("ascii")
            response = await make_response(jsonify({"passkey": _passkey_row(passkey), "key_id": key_id}), 201)
        _spend(response, cookie)
        return response

    @bp.route("/api/user/app-key/register/options", methods=["POST"])
    @auth_required
    async def app_key_register_options():
        return await _register_options(PasskeyKind.APP_KEY, APP_KEY_REGISTER_COOKIE)

    @bp.route("/api/user/app-key/register/verify", methods=["POST"])
    @auth_required
    async def app_key_register_verify():
        return await _register_verify(PasskeyKind.APP_KEY, APP_KEY_REGISTER_COOKIE, "app key")

    # The capture key (VOICE_NOTES_RFC §6.2): a second key pair of the app, same ceremony, kept apart from the app key.
    @bp.route("/api/user/capture-key/register/options", methods=["POST"])
    @auth_required
    async def capture_key_register_options():
        return await _register_options(PasskeyKind.CAPTURE_KEY, CAPTURE_KEY_REGISTER_COOKIE)

    @bp.route("/api/user/capture-key/register/verify", methods=["POST"])
    @auth_required
    async def capture_key_register_verify():
        return await _register_verify(PasskeyKind.CAPTURE_KEY, CAPTURE_KEY_REGISTER_COOKIE, "capture key")

    @bp.route("/api/user/app-key/step-up/options", methods=["POST"])
    @auth_required
    async def app_key_step_up_options():
        if passkeys is None:
            return _unconfigured()
        if await _app_session() is None:
            return _wrong_client()
        if await passkeys.call_start_allowed(g.user_id, g.session_id):
            return jsonify({"required": False}), 200
        try:
            start = await passkeys.begin_step_up(g.user_id, g.session_id, kind=PasskeyKind.APP_KEY)
        except PasskeyRejected:
            return jsonify({"error": "passkey_refused"}), 400
        options = {**start.options, "session_id": g.session_id}
        return await _with_nonce({"required": True, "options": options}, APP_KEY_STEP_UP_COOKIE, start.nonce,
                                 passkeys.CHALLENGE_TTL_S)

    @bp.route("/api/user/app-key/step-up/verify", methods=["POST"])
    @auth_required
    async def app_key_step_up_verify():
        if passkeys is None:
            return _unconfigured()
        nonce, credential = request.cookies.get(APP_KEY_STEP_UP_COOKIE), await _credential()
        if not nonce or credential is None:
            return jsonify({"error": "No app key ceremony to finish"}), 400
        try:
            await passkeys.finish_step_up(nonce, credential, g.user_id, g.session_id, kind=PasskeyKind.APP_KEY)
        except PasskeyRejected:
            response = await make_response(jsonify({"error": "passkey_refused"}), 400)
        else:
            response = await make_response(jsonify({"ok": True}), 200)
        _spend(response, APP_KEY_STEP_UP_COOKIE)
        return response

    # ------------------------------------------------------------------ app-key sign-in (anonymous)

    @bp.route("/auth/app-key/options", methods=["POST"])
    async def app_key_sign_in_options():
        if passkeys is None or auth_service is None:
            return _unconfigured()
        try:
            start = await passkeys.begin_sign_in(kind=PasskeyKind.APP_KEY)
        except PasskeyRejected:
            return _unconfigured()
        return await _with_nonce({"options": start.options}, APP_KEY_SIGN_IN_COOKIE, start.nonce,
                                 passkeys.CHALLENGE_TTL_S)

    @bp.route("/auth/app-key/verify", methods=["POST"])
    async def app_key_sign_in_verify():
        if passkeys is None or auth_service is None:
            return _unconfigured()
        request.max_content_length = ANONYMOUS_BODY_CAP_BYTES      # Quart answers 413 itself past it
        raw = await request.get_data()      # read under the cap here: `get_json(silent=True)` would swallow a 413
        if len(raw) > ANONYMOUS_BODY_CAP_BYTES:
            return jsonify({"error": "too_large"}), 413
        nonce, credential = request.cookies.get(APP_KEY_SIGN_IN_COOKIE), await _credential()
        if not nonce or credential is None:
            return jsonify({"error": "No app key ceremony to finish"}), 400
        try:
            app_key = await passkeys.finish_sign_in_key(nonce, credential, kind=PasskeyKind.APP_KEY)
            user, account = await auth_service.resume_session(app_key.user_id)
        except PasskeyRejected:
            response = await make_response(jsonify({"error": "passkey_refused"}), 401)
        except AccessDeniedError:
            response = await make_response(jsonify({"error": "access_denied"}), 403)
        else:
            label, platform_hint = describe_app_device(request.headers.get("User-Agent", ""))
            session, access_token, refresh_secret = await device_sessions.start(
                user, account, label=label, platform_hint=platform_hint, auth_kind=SessionAuthKind.APP_KEY,
                client=SessionClient.APP, address=sign_in_address(request.headers),
                device_key=app_device_key_of(app_key.install_id or app_key.cred_hash))
            logger.info(f"✅ App key sign-in success - user: {user.user_id[:8]}, sid: {session.sid[:8]}")
            response = await make_response(jsonify(session_token_body(session, access_token, refresh_secret)), 200)
            response.headers["Cache-Control"] = "no-store"
        _spend(response, APP_KEY_SIGN_IN_COOKIE)
        return response

    return bp
