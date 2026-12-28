"""
Cabinet web call — the browser side of VOICE_WEB_TRANSPORT_RFC §5.2.

The page never sees the call ticket: it holds a separate `call_id`, and every route checks the
call record's owner against the Cabinet JWT. The relay is reached only by the SFU, which dials the
ticket-carrying `/sfu/*` URLs this blueprint hands it.

The page reaches the relay directly only on the control channel (VOICE_CALL_CONTROL_CHANNEL_RFC §4.1): a per-call
token minted at start, its SHA-256 on the ticket record, the token itself encrypted on the call record and handed out
by `/connect` as `control: {url, token}` while the `VOICE_CONTROL_CHANNEL` knob is on. The token is never logged.

A start that meets the user's own running web call replaces it (RFC §7.5): that call's media legs are closed as
`/hangup` closes them (`WebCallMedia`, shared with the phone dial-in, which replaces a web call too), but without the
button marker, so the relay's end-of-call report keeps its resume handle; the start waits for the one-call marker to be
released and then claims it, so the new call's session config resumes (a tutor call only within its own course). The marker names its call (`owner`), so a
replaced call releases it only while it is still its own.

A tutor call may name its course (`project` in the start's body, NATIVE_CALL_APP_RFC §5.8): one of
the caller's own open courses, which `/api/voice/tutor-courses` lists, or 409 `course_unavailable` with no call started and
no running call ended. A start that names none goes where the voice binding points, as every older page and app does.
"""
import asyncio
import json
import os
import secrets
import uuid
from typing import Any, Awaitable, Callable, Optional, Set, Tuple

from quart import Blueprint, Response, g, jsonify, request, send_file

from src.domain.call_text_file import (
    MAX_CALL_TEXT_BODY_BYTES,
    TARGET_PROJECT,
    CallTextTooLarge,
    parse_call_text_request,
)
from src.domain.device_session import SessionClient
from src.domain.project import Project
from src.domain.voice_control_protocol import control_token_digest
from src.domain.voice_course import VoiceCourses, VoiceCourseUnavailable
from src.domain.voice_mode import (
    VOICE_MODES_WITH_CALL_FILE, VOICE_MODES_WITH_LOCATION_AT_START, UnsupportedVoiceMode, VoiceMode)
from src.domain.voice_resume import BUTTON_END_TTL_S
from src.domain.voice_ticket_keys import button_end_key
from src.ports.media_room_port import MediaRoomError
from src.ports.user_repository import UserRepository
from src.services.voice_call_setup_service import VoiceCallSetupError
from src.utils.logger import logger
from src.web.cabinet_auth import make_auth_required
from src.web.voice_web_call_media import WebCallMedia

_TICKET_TTL_S = 300
_ICON_SIZES = (180, 192, 512)
# Modes with their own page, mapped to their Home Screen name (manifest name and short_name, title meta).
_MODE_PAGES = {VoiceMode.INTERPRETER: "Lelik Translator", VoiceMode.TUTOR: "Lelik Tutor"}


# Closed set of /hangup triggers the page may report (VOICE_CALL_CONTROL_CHANNEL_RFC §7.1).
_HANGUP_TRIGGERS = frozenset({"button", "status_ended", "start_failed", "superseded"})

# The page's playback snapshots (observation only): the closed sets of stages and keys the report route accepts.
_CLIENT_REPORT_STAGES = frozenset({"track", "live_3s", "live_10s", "route"})
_CLIENT_REPORT_KEYS = frozenset({
    "el_paused", "el_ready_state", "el_current_time", "el_muted", "el_volume", "el_has_src", "el_error",
    "el_playing_events", "el_first_playing_ms",
    "tr_ready_state", "tr_muted", "tr_enabled",
    "rx_packets", "rx_bytes", "rx_audio_level", "rx_samples", "rx_concealed",
    "pc_state", "ice_state", "ctx_state", "session_type",
    "route", "ok", "err", "outs",
    "dtls_cipher", "srtp_cipher", "tls_version",     # the call's negotiated DTLS / SRTP protection (getStats transport)
})
# Reports only the phone app makes, each stage with its own keys: how an attempt to send the position at call start
# ended (NATIVE_CALL_APP_RFC §5.6). Never a position.
_APP_REPORT_KEYS = {"geo_start": frozenset({"geo_outcome", "geo_attempt", "app_active"})}
_CLIENT_REPORT_MAX_BYTES = 4096
_CLIENT_REPORT_STR_MAX = 40
_CLIENT_REPORT_UA_MAX = 120

# How long a replacing start waits for the running call's one-call marker to be released (RFC §7.5.2). The release is
# the last step of the relay's end-of-call report: the SFU re-attach window (5 s) passes first, then the relay's
# teardown and the report itself, and on a companion (lelik-mode) call the report runs the end-of-call summary, an LLM
# call, before it releases. Thirty seconds covers that with room and stays well under Quart's 60 s response timeout;
# the page's start request has no timeout of its own. Past the bound the start answers 409 as before.
_REPLACE_WAIT_S = 30.0
_REPLACE_POLL_S = 0.25

# The most `/connect` waits for the relay to wake before asking the SFU to dial it. A relay cold start can outlast the
# SFU's WebSocket handshake, so the wait comes first. The iOS app's request timeout is 20 s and the attach itself needs
# a few seconds, so 12 s is the most the wait may add; past it the attach goes ahead anyway.
_RELAY_WARMUP_WAIT_S = 12.0

# Strong references to shielded call-file saves whose handler may already be gone (asyncio keeps only weak ones).
_IN_FLIGHT_SAVES: Set["asyncio.Future[Any]"] = set()


def _control_channel_on() -> bool:
    """Kill switch of the control channel (RFC §9, §12): an optional knob, read per request. Off (the default) means
    `/connect` hands out no `control`, so the page never opens the socket."""
    return os.getenv("VOICE_CONTROL_CHANNEL", "off").strip().lower() == "on"


def create_voice_web_call_blueprint(cabinet_sessions, call_setup, media_room, ephemeral_store,
                                    relay_base_url: str, call_ttl_s: int = 3600, *, cipher,
                                    digest_key: bytes, replace_wait_s: float = _REPLACE_WAIT_S,
                                    replace_poll_s: float = _REPLACE_POLL_S, call_text_files=None,
                                    language_service=None, passkeys=None,
                                    user_repo: Optional[UserRepository] = None, tutor_handoff=None,
                                    tutor_courses: Optional[VoiceCourses] = None,
                                    relay_warmup: Optional[Callable[[], Awaitable[int]]] = None) -> Blueprint:
    bp = Blueprint("voice_web_call", __name__)
    # Strong references to the start's background warm-ups (asyncio keeps only weak ones).
    warmups: Set["asyncio.Task[Any]"] = set()

    def _log_warmup_outcome(task: "asyncio.Task[Any]") -> None:
        warmups.discard(task)
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            logger.info(f"web call: the start's relay warm-up failed: {exc!r}")
    auth_required = make_auth_required(cabinet_sessions)
    web_calls = WebCallMedia(media_room, ephemeral_store, call_setup, cipher, digest_key)

    async def _owned(call_id: str):
        return await web_calls.record(call_id, g.user_id)

    async def _ticket_of(call_id: str, record: dict) -> str:
        return await web_calls.ticket(call_id, record)

    def _control_aad(call_id: str) -> str:
        # Its own AAD: the two ciphertexts of one record cannot stand in for each other.
        return f"voice/voice_web_call:{call_id}/control"

    async def _close_media(record: dict, ticket: str) -> None:
        """End a call's media (`WebCallMedia.close`). Shared by `/hangup` and the replacing start."""
        await web_calls.close(record, ticket, g.user_id)

    async def _replace_running_call(call_id: str, holder_fields: dict) -> bool:
        """The claim for `call_id` was refused. When the holder is this user's own web call, end it and claim once its
        marker is released (RFC §7.5); True when claimed. A phone call (its marker names no web call) is never
        replaced. The marker is per user, so the holder is always this user's call.

        The replaced call's record stays: a page still showing it sees `ended` on its status poll and hangs up with
        `status_ended`, which writes no button marker either."""
        holder = await call_setup.holder(g.user_id)
        if holder is None:  # ended between the refused claim and this read
            return await call_setup.claim(g.user_id, holder_fields, ttl_s=_TICKET_TTL_S)
        old_call_id = holder.get("call_id")
        record = await _owned(old_call_id) if isinstance(old_call_id, str) and old_call_id else None
        if record is None:
            return False
        logger.info(f"web call: replacing the running call {old_call_id} of {g.user_id} with {call_id}")
        try:
            await _close_media(record, await _ticket_of(old_call_id, record))
        except Exception:
            logger.error(f"web call {old_call_id}: closing the replaced call failed", exc_info=True)
            return False
        if not await call_setup.wait_released(g.user_id, replace_wait_s, replace_poll_s):
            logger.warning(f"web call {old_call_id}: still running {replace_wait_s:.0f}s after it was replaced, "
                           f"the new call is refused")
            return False
        return await call_setup.claim(g.user_id, holder_fields, ttl_s=_TICKET_TTL_S)

    async def _drive_flag(mode: VoiceMode, user_id: str) -> bool:
        """Whether the page may offer "File to drive": only the modes with a call file, and only when the service says
        the user's drive takes a save. `drive_available` never raises."""
        if call_text_files is None or mode not in VOICE_MODES_WITH_CALL_FILE:
            return False
        try:
            return await call_text_files.drive_available(user_id)
        except Exception:  # the flag only hides a button; it never fails the start
            logger.warning("web call: drive flag unreadable", exc_info=True)
            return False

    async def _named_course(user_id: str, slug: str) -> Optional[Project]:
        """The caller's open course `slug`; None (refused) when there is none or it cannot be read, never another one."""
        if tutor_courses is None:
            return None
        try:
            return await tutor_courses.open_course(user_id, slug)
        except Exception:
            logger.error(f"web call: the course named by {user_id} could not be read, start refused", exc_info=True)
            return None

    async def _call_settings(mode: VoiceMode, user_id: str, sid: str) -> Tuple[bool, Optional[dict]]:
        """What the caller's stored settings add to this call, from one fresh user read: `(at_start, interpreter_languages)`.

        `at_start`: whether the call starts with the caller's position (NATIVE_CALL_APP_RFC §5.6): a Lelik or interpreter
        call of a caller whose Cabinet switch is on, started from an app session (a web page never sends it: it would add
        a permission prompt at every call, and the page has its geo button). `interpreter_languages`: an interpreter
        call's default pair `{"mine", "target"}`: mine is the Cabinet value, else the user's conversation (UI) language;
        target the Cabinet value or None (the relay resolves the rest). Without a user repository, outside the mode
        set, for a missing user, or when a read fails the answer is `(False, None)`: the settings only add to the call,
        they never fail the start."""
        if user_repo is None or mode not in VOICE_MODES_WITH_LOCATION_AT_START:
            return False, None
        try:
            user = await user_repo.get_user(user_id)
            if user is None:
                return False, None
            at_start = (user.config.send_location_at_call_start is True and passkeys is not None
                        and await passkeys.session_client(sid) is SessionClient.APP)
            if mode is not VoiceMode.INTERPRETER:
                return at_start, None
            mine = user.config.interpreter_my_language
            if mine is None and language_service is not None:
                language = await language_service.resolve_ui_language(user_id)
                mine = getattr(language, "value", language)
            if mine is None:
                return at_start, None
            return at_start, {"mine": mine, "target": user.config.interpreter_target_language}
        except Exception:
            logger.warning("web call: location switch unreadable (call settings left out)", exc_info=True)
            return False, None

    static_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

    @bp.route("/cabinet/call")
    async def call_page():
        response = await send_file(os.path.join(static_dir, "call.html"))
        # Revalidate on every load: send_file's 12 h max-age served a stale page after deploys.
        response.headers["Cache-Control"] = "no-cache"
        return response

    # Mode pages: call.html with the mode injected (its manifest link swapped, a one-line script
    # setting the mode). Explicit routes per mode: a catch-all would shadow the icon/manifest routes.
    def _mode_page(mode: VoiceMode, title: str):
        async def view():
            with open(os.path.join(static_dir, "call.html"), encoding="utf-8") as f:
                html = f.read()
            html = html.replace("/cabinet/call/manifest.webmanifest", f"/cabinet/call/{mode.value}/manifest.webmanifest", 1)
            html = html.replace("/cabinet/call/icon-180.png", f"/cabinet/call/{mode.value}/icon-180.png", 1)
            # The avatar in the page itself shows the mode's icon too, not Lelik's (owner, 2026-11-08).
            # A square app icon, shown with iOS-style rounded corners (`.avatar.app-icon`), not cut into a circle.
            html = html.replace('class="avatar" id="avatar" src="/cabinet/call/icon-192.png"',
                                f'class="avatar app-icon" id="avatar" src="/cabinet/call/{mode.value}/icon-192.png"', 1)
            html = html.replace('<meta name="apple-mobile-web-app-title" content="Lelik" />',
                                f'<meta name="apple-mobile-web-app-title" content="{title}" />', 1)
            html = html.replace("</head>", f'<script>window.VOICE_MODE = "{mode.value}";</script>\n  </head>', 1)
            return Response(html, mimetype="text/html", headers={"Cache-Control": "no-cache"})
        return view

    def _manifest(start_url: str, name: str, short_name: str, icon_prefix: str = "/cabinet/call"):
        async def view():
            with open(os.path.join(static_dir, "call.webmanifest"), encoding="utf-8") as f:
                manifest = json.load(f)
            manifest.update(name=name, short_name=short_name, start_url=start_url)
            for icon in manifest["icons"]:
                icon["src"] = icon["src"].replace("/cabinet/call", icon_prefix, 1)
            return Response(json.dumps(manifest), mimetype="application/manifest+json")
        return view

    def _mode_icon(mode: VoiceMode):
        # Public like call_icon: iOS fetches icons without the session cookie.
        async def view(size: int):
            if size not in _ICON_SIZES:
                return jsonify({"error": "not found"}), 404
            return await send_file(os.path.join(static_dir, f"{mode.value}-icon-{size}.png"), mimetype="image/png")
        return view

    for _mode, _title in _MODE_PAGES.items():
        bp.add_url_rule(f"/cabinet/call/{_mode.value}", f"call_page_{_mode.value}", _mode_page(_mode, _title))
        bp.add_url_rule(f"/cabinet/call/{_mode.value}/manifest.webmanifest", f"call_manifest_{_mode.value}",
                        _manifest(f"/cabinet/call/{_mode.value}", _title, _title,
                                  icon_prefix=f"/cabinet/call/{_mode.value}"))
        bp.add_url_rule(f"/cabinet/call/{_mode.value}/icon-<int:size>.png", f"call_icon_{_mode.value}",
                        _mode_icon(_mode))

    @bp.route("/cabinet/call/modes")
    async def call_modes_page():
        response = await send_file(os.path.join(static_dir, "call_modes.html"))
        response.headers["Cache-Control"] = "no-cache"
        return response

    bp.add_url_rule("/cabinet/call/modes/manifest.webmanifest", "call_modes_manifest",
                    _manifest("/cabinet/call/modes", "Lelik · Modes", "Modes"))

    # Home Screen install (the app has no static folder, so these are explicit routes). Public
    # on purpose: iOS fetches the manifest and icons without the session cookie.
    @bp.route("/cabinet/call/manifest.webmanifest")
    async def call_manifest():
        return await send_file(os.path.join(static_dir, "call.webmanifest"),
                               mimetype="application/manifest+json")

    @bp.route("/cabinet/call/icon-<int:size>.png")
    async def call_icon(size: int):
        if size not in _ICON_SIZES:
            return jsonify({"error": "not found"}), 404
        return await send_file(os.path.join(static_dir, f"call-icon-{size}.png"), mimetype="image/png")

    @bp.route("/api/voice/web-call", methods=["POST"])
    @auth_required
    async def start():
        if passkeys is not None:
            try:
                allowed = await passkeys.call_start_allowed(g.user_id, g.session_id)
            except Exception:
                logger.error(f"web call: the passkey check failed for {g.user_id}, start refused", exc_info=True)
                return jsonify({"error": "could not check the passkey"}), 503
            if not allowed:
                logger.info(f"web call: start of {g.user_id} needs a fresh passkey")
                return jsonify({"error": "passkey_required"}), 403
        body = await request.get_json()
        # Validated BEFORE claim: a malformed body must never hold the one-call marker (or a
        # ticket) for its TTL just to be rejected. "mid present" mirrors what str(body["mid"])
        # below needs — any non-None value, not necessarily non-empty (mid "0" is common).
        if (not isinstance(body, dict) or not isinstance(body.get("sdp"), str) or not body.get("sdp")
                or body.get("mid") is None):
            return jsonify({"error": "invalid request"}), 400
        try:
            mode = VoiceMode(body.get("mode", VoiceMode.LELIK.value))
        except ValueError:
            return jsonify({"error": "unknown_mode"}), 400
        # Only a tutor call has a course; checked before the claim, so a refusal neither ends a running call nor holds
        # the marker.
        slug = body.get("project") if mode is VoiceMode.TUTOR else None
        if slug is not None and not isinstance(slug, str):
            return jsonify({"error": "invalid request"}), 400
        project = await _named_course(g.user_id, slug) if slug is not None else None
        if slug is not None and project is None:
            return jsonify({"error": "course_unavailable"}), 409
        call_id, ticket = uuid.uuid4().hex, str(uuid.uuid4())
        # Minted at start, not at connect: the SFU dials the relay during attach_agent and the relay redeems the
        # ticket at once, so the digest must already be on the ticket record (RFC §4.1). Minted whatever the knob
        # says, so turning the knob on or off acts at /connect alone.
        control_token = secrets.token_urlsafe(32)
        # The marker names this call (its ticket's owner digest): a phone dial that later takes the marker over is
        # never released by this call's end-of-call report (RFC §7.5.4).
        holder_fields = {"call_id": call_id, **call_setup.owner_of(ticket)}
        if (not await call_setup.claim(g.user_id, holder_fields, ttl_s=_TICKET_TTL_S)
                and not await _replace_running_call(call_id, holder_fields)):
            return jsonify({"error": "a call is already in progress"}), 409
        at_start, interpreter_languages = await _call_settings(mode, g.user_id, g.session_id)
        try:
            await call_setup.prepare(ticket, g.user_id, g.account_id, "web", mode,
                                     control_token_sha256=control_token_digest(control_token),
                                     **({"location_at_start": True} if at_start else {}),
                                     **({"interpreter_languages": interpreter_languages}
                                        if interpreter_languages is not None else {}),
                                     **({"project": project} if project is not None else {}))
        except UnsupportedVoiceMode:
            # prepare has already released the marker and ticket, exactly as for its other failures.
            return jsonify({"error": "mode_unavailable"}), 409
        except VoiceCourseUnavailable:
            return jsonify({"error": "course_unavailable"}), 409
        except VoiceCallSetupError:
            return jsonify({"error": "could not prepare the call"}), 503
        # One try around both the SFU call and the record write: an SFU timeout/network error
        # (not just a MediaRoomError) or a store failure on the write must both release the
        # marker and ticket rather than escape as a bare 500 and hold them for the ticket's
        # full 300s TTL.
        if relay_warmup is not None:
            # Fired, not awaited: the phone does its own setup before `/connect`, which hides much of a relay cold
            # start, and `/connect` waits for the rest. Cloud Run throttles CPU once this response is
            # sent, so the task may stall; that is enough, because the request only has to reach the relay's front
            # end, which starts the instance.
            warmup = asyncio.ensure_future(relay_warmup())
            warmups.add(warmup)
            warmup.add_done_callback(_log_warmup_outcome)
        try:
            leg, file_to_drive = await asyncio.gather(
                media_room.open_caller(body["sdp"], str(body["mid"])), _drive_flag(mode, g.user_id))
            await ephemeral_store.set(f"voice_web_call:{call_id}", {
                "user_id": g.user_id, "account_id": g.account_id, "ticket_ct": await cipher.encrypt(ticket, aad=f"voice/voice_web_call:{call_id}"),
                "session_id": leg.session_id, "adapter_ids": [],
                "control_ct": await cipher.encrypt(control_token, aad=_control_aad(call_id)),
            }, ttl_s=call_ttl_s)
        except Exception:
            logger.error(f"web call: could not start the call for {g.user_id}", exc_info=True)
            await call_setup.release(ticket, g.user_id)
            return jsonify({"error": "media service unavailable"}), 502
        if project is not None and tutor_courses is not None:
            await tutor_courses.chosen(g.user_id, project.slug)
        # The marker stays at the short setup-window TTL from `claim` above — it is extended to
        # the full call TTL only once the relay actually redeems the ticket
        # (`voice_control_plane_app.session_config`), not just because the offer/answer
        # succeeded here. Extending it this early would hold the marker for up to an hour even
        # if the relay never shows up.
        return jsonify({"call_id": call_id, "sdp": leg.answer_sdp, "file_to_drive": file_to_drive,
                        **({"send_location_at_start": True} if at_start else {})}), 201

    @bp.route("/api/voice/ui-language")
    @auth_required
    async def ui_language():
        """The owner's UI language (USER -> ACCOUNT -> SYSTEM chain), the one the server uses for the call file's drive
        folder and summary. The call pages are public static HTML, so they ask here, with the session cookie, to show
        their buttons and labels in it. No service wired: 404, the page keeps its phone-language fallback."""
        if language_service is None:
            return jsonify({"error": "not found"}), 404
        try:
            language = await language_service.resolve_ui_language(g.user_id)
        except Exception:
            logger.error(f"web call: UI language not resolved for {str(g.user_id)[:8]}", exc_info=True)
            return jsonify({"error": "unavailable"}), 500
        return jsonify({"language": getattr(language, "value", language)})

    @bp.route("/api/voice/tutor-courses")
    @auth_required
    async def tutor_courses_list():
        """The caller's open courses for the tutor's choice screen, named in the UI language. 404 where no course can be
        chosen (an older server answers the same): the caller then starts the tutor without naming one."""
        if tutor_courses is None or language_service is None:
            return jsonify({"error": "not found"}), 404
        try:
            courses = await tutor_courses.open_courses(g.user_id, await language_service.resolve_ui_language(g.user_id))
        except Exception:
            logger.error(f"web call: the courses of {str(g.user_id)[:8]} could not be read", exc_info=True)
            return jsonify({"error": "unavailable"}), 503
        return jsonify({"courses": [{"project": c.project, "name": c.name, "language": c.language, "level": c.level,
                                     "last": c.last} for c in courses]})

    @bp.route("/api/voice/call-text/file", methods=["POST"])
    @auth_required
    async def call_text_file():
        """Keep the call's text as a file in the chat or the drive Inbox (VOICE_CALL_LIVE_TEXT_RFC §4.11), or send the
        page's own tutor call to its Learning project (`target: project` with the page's `call_id`,
        `TutorCallHandoff.requested`: the call the relay reported, never the body's lines; 409 `no_call` when the page
        names no kept call, `no_project` when it opened unbound, `busy` when another send of the user's calls is
        going). The owner is always the JWT user. The save runs shielded from the handler: Quart cancels a handler
        whose client disconnects, and a save cut halfway leaves a half-done side effect (a project's call kept but not
        posted, or posted with no review queued). The save takes seconds (a project send may first wait up to 20 s for
        the call's end report): the project's review runs later, in a worker task."""
        if call_text_files is None:
            return jsonify({"error": "unavailable"}), 503
        if (request.content_length or 0) > MAX_CALL_TEXT_BODY_BYTES:
            return jsonify({"error": "too large"}), 413
        raw = await request.get_data()
        if len(raw) > MAX_CALL_TEXT_BODY_BYTES:  # a body without Content-Length is not capped by Quart
            return jsonify({"error": "too large"}), 413
        try:
            body = json.loads(raw)
        except ValueError:
            return jsonify({"error": "bad request"}), 400
        try:
            parsed = parse_call_text_request(body)
        except CallTextTooLarge:
            return jsonify({"error": "too large"}), 413
        except ValueError:
            return jsonify({"error": "bad request"}), 400
        if parsed.target == TARGET_PROJECT:
            if tutor_handoff is None:
                return jsonify({"error": "unavailable"}), 503
            saving = tutor_handoff.requested(g.user_id, g.account_id, body.get("call_id"))
        else:
            saving = call_text_files.save(g.user_id, g.account_id, parsed)
        task = asyncio.ensure_future(saving)
        _IN_FLIGHT_SAVES.add(task)
        task.add_done_callback(_IN_FLIGHT_SAVES.discard)
        outcome = await asyncio.shield(task)
        if outcome.saved:
            return jsonify({"ok": True, "path": outcome.path})
        status = 502 if outcome.reason == "failed" else 409
        return jsonify({"ok": False, "reason": outcome.reason}), status

    @bp.route("/api/voice/web-call/<call_id>/connect", methods=["POST"])
    @auth_required
    async def connect(call_id):
        record = await _owned(call_id)
        if record is None:
            return jsonify({"error": "not found"}), 404
        ticket = await _ticket_of(call_id, record)
        if relay_warmup is not None:
            # A warm relay answers in milliseconds. A cold one is awaited, bounded, before the SFU dials it.
            try:
                await asyncio.wait_for(relay_warmup(), timeout=_RELAY_WARMUP_WAIT_S)
            except asyncio.TimeoutError:
                logger.warning(f"web call {call_id}: relay warm-up did not finish in {_RELAY_WARMUP_WAIT_S:g}s, "
                               f"attaching anyway")
            except Exception as exc:
                logger.warning(f"web call {call_id}: relay warm-up failed ({exc!r}), attaching anyway")
        try:
            leg = await media_room.attach_agent(
                record["session_id"],
                f"{relay_base_url}/sfu/ingest?ticket={ticket}",
                f"{relay_base_url}/sfu/egress?ticket={ticket}",
            )
        except MediaRoomError:
            logger.error(f"web call {call_id}: attaching the relay failed", exc_info=True)
            return jsonify({"error": "media service unavailable"}), 502
        # attach_agent is several SFU round-trips; a hangup in that window deletes the record
        # and closes the adapters it listed (none yet). Writing the record back here would
        # resurrect a hung-up call and leave these adapters dialling the relay.
        if await _owned(call_id) is None:
            logger.info(f"web call {call_id}: hung up while the relay was being attached")
            await media_room.close(leg.adapter_ids)
            return jsonify({"error": "not found"}), 404
        await ephemeral_store.set(f"voice_web_call:{call_id}", {**record, "adapter_ids": leg.adapter_ids},
                                  ttl_s=call_ttl_s)
        body = {"sdp": leg.offer_sdp}
        # Same relay base as the SFU URLs above: the page's socket reaches the process that runs this call.
        # A record from before the token existed has no `control_ct`, and gets no channel.
        if _control_channel_on() and record.get("control_ct"):
            body["control"] = {"url": f"{relay_base_url}/ctl",
                               "token": await cipher.decrypt(record["control_ct"], aad=_control_aad(call_id))}
        return jsonify(body)

    @bp.route("/api/voice/web-call/<call_id>/renegotiate", methods=["POST"])
    @auth_required
    async def renegotiate(call_id):
        record = await _owned(call_id)
        if record is None:
            return jsonify({"error": "not found"}), 404
        body = await request.get_json()
        try:
            await media_room.complete_negotiation(record["session_id"], body["sdp"])
        except MediaRoomError:
            return jsonify({"error": "media service unavailable"}), 502
        return jsonify({"ok": True})

    @bp.route("/api/voice/web-call/<call_id>/hangup", methods=["POST"])
    @auth_required
    async def hangup(call_id):
        record = await _owned(call_id)
        if record is None:
            return jsonify({"error": "not found"}), 404
        # The body is optional: pages from before the trigger existed send none.
        body = await request.get_json(silent=True)
        trigger = body.get("trigger") if isinstance(body, dict) else None
        if trigger not in _HANGUP_TRIGGERS:
            trigger = "unknown"
        logger.info(f"web call {call_id}: hangup trigger={trigger}")
        ticket = await _ticket_of(call_id, record)
        if tutor_handoff is not None:
            # The page's button names its call by `call_id` after the record below is gone: which kept call it is goes
            # on its own record now, while the ticket is known (never raises).
            await tutor_handoff.page_call_ended(g.user_id, call_id, ticket)
        if trigger == "button":
            # Written before the legs close: the relay's end-of-call report follows and must find it. A call ended by
            # the button is never resumed (VOICE_CALL_CONTROL_CHANNEL_RFC §6.2).
            await ephemeral_store.set(button_end_key(digest_key, ticket), {"button": True}, ttl_s=BUTTON_END_TTL_S)
        await _close_media(record, ticket)
        # The record goes last: a connect still attaching re-reads it and cleans up after itself.
        await ephemeral_store.delete(f"voice_web_call:{call_id}")
        return jsonify({"ok": True})

    @bp.route("/api/voice/web-call/<call_id>/client-report", methods=["POST"])
    @auth_required
    async def client_report(call_id):
        """One log line per playback snapshot the page sends. Observation only: nothing is stored or acted on."""
        record = await _owned(call_id)
        if record is None:
            return jsonify({"error": "not found"}), 404
        if (request.content_length or 0) > _CLIENT_REPORT_MAX_BYTES:
            return jsonify({"error": "too large"}), 413
        body = await request.get_json(silent=True)
        stage = body.get("stage") if isinstance(body, dict) else None
        if not isinstance(stage, str):
            return jsonify({"error": "bad stage"}), 400
        keys = _CLIENT_REPORT_KEYS if stage in _CLIENT_REPORT_STAGES else _APP_REPORT_KEYS.get(stage)
        if keys is None:
            return jsonify({"error": "bad stage"}), 400
        data = body.get("data")
        pairs = []
        for key in sorted(data if isinstance(data, dict) else {}):
            value = data[key]
            if key not in keys:
                continue
            if isinstance(value, float):
                value = round(value, 3)
            elif isinstance(value, str):
                value = value[:_CLIENT_REPORT_STR_MAX]
            elif not isinstance(value, (bool, int)):
                continue
            pairs.append(f"{key}={value}")
        ua = (request.headers.get("User-Agent") or "")[:_CLIENT_REPORT_UA_MAX]
        logger.info(f"web call {call_id}: client {stage} {' '.join(pairs)} ua={ua}")
        return jsonify({"ok": True})

    @bp.route("/api/voice/web-call/<call_id>/status", methods=["GET"])
    @auth_required
    async def status(call_id):
        record = await _owned(call_id)
        if record is None:
            return jsonify({"error": "not found"}), 404
        holder = await call_setup.holder(g.user_id)
        live = holder is not None and holder.get("call_id") == call_id
        return jsonify({"state": "live" if live else "ended"})

    return bp
