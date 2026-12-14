"""Voice notes over HTTP (docs/10_rfcs/VOICE_NOTES_RFC.md §6.3, §8, §15): the phone's sealed upload, the public key it seals to
and its delivery report.

- `POST /voice-notes/v1/notes` — NOT under `/api/` (nothing under it needs the Cabinet cookie, and the upload has none): the
  capture key's signature is the credential (`VoiceNoteIntakeService`). The route does the HTTP of steps 1 to 4 in the
  order of the contract: `Content-Length` (411 without, 413 over `MAX_UPLOAD_BYTES`, before a byte of the body is read),
  the key id header (401), the other headers (400), then the body, read with a longer body timeout than Quart's 60 s
  default, whose length must equal the declared one (400). Everything after is the service's. Every answer is a JSON
  `{"error": code}` or the accepted body; never a text.
- `GET /api/voice-notes/key` — the public key a phone seals to (an app session; cacheable for a day).
- `POST /api/voice-notes/report` — the phone's delivery diagnostics (an app session), logged as one line.

The two `/api/` routes sit behind the Cabinet gate and answer an app session only (`wrong_client`, 400, for a browser).
Without the feature (no key configured, no task queue) every route answers 501 `{"error": "not_configured"}`.
"""
import base64
import re
import uuid
from typing import Any, Optional

from pydantic import ValidationError
from quart import Blueprint, Response, g, jsonify, request

from ..domain.device_session import SessionClient
from ..domain.voice_note import MAX_UPLOAD_BYTES, NoteSubmitHeaders, NoteSubmitOutcome
from ..domain.voice_note_envelope import NoteKem
from ..domain.voice_note_report import PhoneReport
from ..ports.sealed_note_opener_port import SealedNoteOpenerPort
from ..services.device_session_service import DeviceSessionService
from ..services.voice_note_intake_service import VoiceNoteIntakeService
from ..utils.logger import logger
from .cabinet_auth import CabinetSessionVerifier, make_auth_required

BODY_TIMEOUT_S = 300             # a note at the upload cap on a weak mobile link; Quart's default is 60 s
KEY_MAX_AGE_S = 86400
_B64URL = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_B64URL_SIGNATURE = re.compile(r"^[A-Za-z0-9_-]{1,8192}$")
_KEM_NAMES = {NoteKem.XWING: "xwing", NoteKem.RSA_OAEP_3072_SHA256: "rsa-oaep-3072-sha256"}
_NO_STORE = {"Cache-Control": "no-store"}


def _error(status: int, code: str, **headers: str) -> Response:
    response = jsonify({"error": code})
    response.status_code = status
    for name, value in {**_NO_STORE, **headers}.items():
        response.headers[name] = value
    return response


def _answer(outcome: NoteSubmitOutcome) -> Response:
    response = jsonify(outcome.body)
    response.status_code = outcome.status
    response.headers["Cache-Control"] = "no-store"
    if outcome.retry_after is not None:
        response.headers["Retry-After"] = str(outcome.retry_after)
    return response


def _int_header(name: str) -> Optional[int]:
    raw = request.headers.get(name, "")
    return int(raw) if raw.isascii() and raw.isdigit() and len(raw) <= 12 else None


def _note_id(raw: str) -> Optional[uuid.UUID]:
    try:
        parsed = uuid.UUID(raw)
    except ValueError:
        return None
    return parsed if str(parsed) == raw else None


def _headers(key_id: str) -> Optional[NoteSubmitHeaders]:
    """The contract's step 3: the other required headers, or None when one is absent or malformed. The two diagnostics
    are optional and dropped when they do not parse (a diagnostic never fails an upload)."""
    note_id = _note_id(request.headers.get("X-Alek-Note-Id", ""))
    sealed_at = _int_header("X-Alek-Sealed-At")
    signature = request.headers.get("X-Alek-Signature", "")
    mldsa = request.headers.get("X-Alek-Mldsa-Signature", "")
    if (note_id is None or sealed_at is None or not _B64URL_SIGNATURE.match(signature)
            or not _B64URL_SIGNATURE.match(mldsa)):
        return None
    return NoteSubmitHeaders(key_id, note_id, sealed_at, signature, mldsa,
                             _int_header("X-Alek-Queued-Count"), _int_header("X-Alek-Oldest-Queued-S"))



def create_voice_notes_blueprint(*, intake: Optional[VoiceNoteIntakeService], opener: Optional[SealedNoteOpenerPort],
                                 cabinet_sessions: CabinetSessionVerifier,
                                 device_sessions: DeviceSessionService) -> Blueprint:
    bp = Blueprint("voice_notes", __name__)
    auth_required = make_auth_required(cabinet_sessions)

    async def _app_session_refused() -> Optional[Response]:
        session = await device_sessions.current(g.user_id, g.session_id)
        if session is None or session.client is not SessionClient.APP:
            return _error(400, "wrong_client")
        return None

    @bp.route("/voice-notes/v1/notes", methods=["POST"])
    async def upload() -> Response:
        if intake is None:
            return _error(501, "not_configured")
        length = request.content_length
        if length is None:
            return _error(411, "length_required")
        if length > MAX_UPLOAD_BYTES:
            return _error(413, "too_large")
        key_id = request.headers.get("X-Alek-Key-Id", "")
        if not _B64URL.match(key_id):
            return _error(401, "unknown_key")
        headers = _headers(key_id)
        if headers is None:
            return _error(400, "malformed")
        refused = await intake.check_key(key_id)       # the key before the body: a stranger's bytes are never buffered
        if refused is not None:
            return _answer(refused)
        request.body_timeout = BODY_TIMEOUT_S
        body = await request.get_data()
        if len(body) != length:
            return _error(400, "malformed")
        return _answer(await intake.submit(headers, body))

    @bp.route("/api/voice-notes/key", methods=["GET"])
    @auth_required
    async def public_key() -> Response:
        refused = await _app_session_refused()
        if refused is not None:
            return refused
        if opener is None:
            return _error(501, "not_configured")
        try:
            key = await opener.public_key()
        except Exception as exc:
            logger.error(f"💥 [VoiceNote] public key unavailable: {type(exc).__name__}: {exc}")
            return _error(503, "unavailable")
        response = jsonify({"key_version": key.key_version, "kem": _KEM_NAMES[key.kem],
                            "public_key": base64.urlsafe_b64encode(key.public_key).rstrip(b"=").decode("ascii")})
        response.headers["Cache-Control"] = f"private, max-age={KEY_MAX_AGE_S}"
        return response

    @bp.route("/api/voice-notes/report", methods=["POST"])
    @auth_required
    async def report() -> Response:
        refused = await _app_session_refused()
        if refused is not None:
            return refused
        if intake is None:
            return _error(501, "not_configured")
        body: Any = await request.get_json(silent=True)
        try:
            parsed = PhoneReport.model_validate(body)
        except ValidationError:
            return _error(400, "malformed")
        logger.info(f"[VoiceNoteReport] user={g.user_id[:8]} {parsed.summary()}")
        return jsonify({"accepted": len(parsed.events)})

    return bp
