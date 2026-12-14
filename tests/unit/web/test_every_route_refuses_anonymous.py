"""Every route of every deployed web app refuses an anonymous request (P7, B1: the runtime probe).

Each blueprint factory main.py, indexer_main.py and sandbox_main.py register is built on a fresh Quart app with its
real gate (the device-session verifier, the OIDC gate over a non-empty identity set, the Twilio verifier, the Slack and
Telegram secrets, the sandbox caller gate), and everything behind the gate is a `Tripwire` or a real repository on
the evaluating Firestore fake. The probe walks `url_map.iter_rules()` and sends every (rule, method) outside `PUBLIC`
with no credentials, then asserts the app's refusal AND that nothing behind the gate was touched or written. A new
route is probed the day it is added; a new blueprint fails the static check below until the probe builds it.

The MCP SDK sub-app main.py dispatches to is probed the same way over ASGI; its dispatched paths must equal the
literals in `_is_mcp_path` (`src/web/mcp_dispatcher.py`, the dispatcher main.py serves).
"""
import ast
import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Callable, Dict, List, Optional, Tuple
from unittest.mock import MagicMock
from urllib.parse import urlsplit

import httpx
import pytest
from quart import Quart

from tests.support.active_users import ActiveUsers
from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.adapters.firestore_drive_link_store import FirestoreDriveLinkStore
from src.adapters.firestore_ephemeral_store import FirestoreEphemeralStore
from src.adapters.firestore_short_link_repository import FirestoreShortLinkRepository
from src.adapters.slack.http_adapter import HTTPModeAdapter
from src.adapters.telegram.webhook_adapter import TelegramWebhookAdapter
from src.composition.external_task_api_setup import build_external_task_api_limiter
from src.composition.mcp_setup import build_mcp_components
from tests.support.aes_gcm_cipher import AesGcmTestCipher
from src.domain import sandbox_contract as sc
from src.domain.sandbox_contract import SandboxLimits, SandboxOp
from src.services.drive_link_service import DriveLinkService
from src.services.file_access_token_service import FileAccessTokenService
from src.services.geo_mark_service import GeoMarkService
from src.services.short_link_service import ShortLinkService
from src.web import user_cabinet_app
from src.web.device_auth_app import create_device_auth_blueprint
from src.web.external_task_api import create_external_task_api_blueprint
from src.web.voice_notes_api import create_voice_notes_blueprint
from src.web.facts_pin_app import create_facts_pin_blueprint
from src.web.drive_link_app import create_drive_link_blueprint
from src.web.file_access_app import create_file_access_blueprint
from src.web.geo_mark_app import create_geo_mark_blueprint
from src.web.indexer_worker_app import create_indexer_worker_blueprint, worker_oidc_gate
from src.web.landing_app import create_landing_blueprint
from src.web.main_service_routes import create_main_service_blueprint
from src.web.mcp_consent_app import build_mcp_consent_blueprint
from src.web.microsoft_tasks_webhook import create_microsoft_tasks_webhook_blueprint
from src.web.oauth_app import create_oauth_blueprint
from src.web.sandbox_app import create_sandbox_blueprint
from src.web.sandbox_caller_gate import SandboxCallerGate
from src.web.sandbox_unconfigured_app import create_unconfigured_blueprint
from src.web.short_link_app import create_short_link_blueprint
from src.web.twilio_signature_verifier import verify_twilio_signature
from src.web.user_cabinet_app import create_user_cabinet_blueprint
from src.web.voice_control_plane_app import create_voice_control_plane_blueprint
from src.web.voice_web_call_app import create_voice_web_call_blueprint
from src.web.voice_webhook_app import create_voice_webhook_blueprint
from src.web.worker_oidc_verifier import build_oidc_gate
from tests.support.firestore_eval import EvalDb
from tests.support.mcp_gate_fakes import allowing_repos
from tests.unit.web.gate_fakes import SESSION_SECRET, Tripwire, cabinet_sessions
from src.composition.connector_registry import ConnectorRegistry
from tests.support.effective_config import resolving

ROOT = Path(__file__).resolve().parents[3]
SA = frozenset({"caller@example.test"})


class Probe:
    """What one probed request may disturb: the tripwires it must not touch and the databases it must not write."""

    def __init__(self, tmp_path: Path) -> None:
        self.tmp_path = tmp_path
        self.touched: List[str] = []
        self.dbs: List[EvalDb] = []

    def wire(self, name: str) -> Tripwire:
        return Tripwire(name, self.touched)

    def db(self) -> EvalDb:
        db = EvalDb()
        self.dbs.append(db)
        return db

    def writes(self) -> List[str]:
        return [f"{name}/{doc}" for db in self.dbs for name, col in db.cols.items() for doc in col.docs]


# --------------------------------------------------------------------------- the factories, as deployed

def _cabinet(p: Probe):
    w = p.wire
    return create_user_cabinet_blueprint(
        invite_service=w("invite_service"), cabinet_sessions=cabinet_sessions(), user_repo=w("user_repo"),
        fact_repo=w("fact_repo"), embedding_service=w("embedding_service"),
        oauth_credentials_port=w("oauth_credentials_port"), credential_revocation=w("credential_revocation"),
        indexed_email_repo=w("indexed_email_repo"),
        email_indexing_service=w("email_indexing_service"), email_job_repo=w("email_job_repo"),
        task_queue=w("task_queue"), task_setup=w("task_setup"), tasks_provider=w("tasks_provider"),
        language_service=w("language_service"), agent_note_port=w("agent_note_port"),
        recurrence_port=w("recurrence_port"), twilio_verify_client=w("twilio_verify_client"),
        user_drive_service=w("user_drive_service"), drive_search_service=w("drive_search_service"),
        drive_task_queue=w("drive_task_queue"), drive_transcribe_switch_on=True,
        cabinet_facts=w("cabinet_facts"),   # reviewer edit, facts S4 T2c: main.py passes it (the route delegates to it)
        # reviewer edit, facts S4 T11a/T11b: main.py passes all three (the review queue, the answers, the button labels)
        fact_review_store=w("fact_review_store"), fact_answer_service=w("fact_answer_service"),
        localization=w("localization"), connectors=ConnectorRegistry(),
        memory_inbox=w("memory_inbox"),   # memory inbox U5: main.py passes it (the three memory-inbox routes)
        owner_inbox=w("owner_inbox"),     # owner inbox Cabinet tab: main.py passes it (the three /api/user/inbox routes)
        config_admin=w("config_admin"),   # owner administration area: main.py passes it (the /api/admin routes)
    ), {}


def _facts_pin(p: Probe):
    return create_facts_pin_blueprint(cabinet_sessions(), p.wire("facts_pin"), p.wire("device_sessions")), {}


def _device_auth(p: Probe):
    return create_device_auth_blueprint(cabinet_sessions(), p.wire("device_sessions")), {}


def _oauth(p: Probe):
    w = p.wire
    return create_oauth_blueprint(user_repo=MagicMock(), 
        auth_service=w("auth_service"), cabinet_sessions=cabinet_sessions(), device_sessions=w("device_sessions"),
        auth_registry=w("auth_registry"),
        auth_config=SimpleNamespace(oauth_redirect_uri="https://app.example/auth/callback"),
        connect_service=w("connect_service"), connectors=ConnectorRegistry(),
    ), {}


def _ms_tasks(p: Probe):
    return create_microsoft_tasks_webhook_blueprint(
        task_indexing=p.wire("task_indexing"), task_setup=p.wire("task_setup"), webhook_secret="p7-client-state"), {}


def _file_access(p: Probe):
    return create_file_access_blueprint(token_service=FileAccessTokenService(SESSION_SECRET),
                                        media_storage=p.wire("media_storage"), cabinet_sessions=cabinet_sessions()), {}


def _short_link(p: Probe):
    repo = FirestoreShortLinkRepository(p.db(), SimpleNamespace(firestore_collection_prefix="p7_"))
    return create_short_link_blueprint(short_links=ShortLinkService(repo, "https://app.example")), {}


# reviewer edit, drive MCP slice 4: the one-time link route, a capability URL like /s/<code> (RFC §8): the real store on
# the evaluating fake, everything past it a tripwire, so an unknown id is refused before any grant, drive or byte read.
def _drive_link(p: Probe):
    store = FirestoreDriveLinkStore(p.db(), SimpleNamespace(drive_links_collection="p7_drive_links"))
    return create_drive_link_blueprint(DriveLinkService(
        store, p.wire("drive_service"), p.wire("media_stream"), grant_allowed=p.wire("grant_check").allowed,
        digest_key=b"k" * 32, base_url="https://app.example")), {}


def _voice_control_plane(p: Probe):
    w = p.wire
    return create_voice_control_plane_blueprint(
        ephemeral_store=w("ephemeral_store"), quota_service=w("quota_service"),
        prompt_content_store=w("prompt_content_store"), summary_consumer=w("summary").consume,
        oidc_verifier=build_oidc_gate(SA, on_cloud_run=True, label="P7 probe"), alert_sink=w("alert_sink"),
        lelik_agent_provider=w("agent_factory").get_lelik, late_answer_sink=w("notifications").post,
        relay_warmup=w("relay").warm, digest_key=b"k" * 32
    ), {}


def _voice_webhook(p: Probe):
    async def twilio(url, form_params, signature):     # main.py's wrapper with TWILIO_AUTH_TOKEN set
        return verify_twilio_signature("p7-twilio-auth-token-0123456789", url, form_params, signature)

    w = p.wire
    return create_voice_webhook_blueprint(
        user_repository=w("user_repository"), ephemeral_store=w("ephemeral_store"), alert_sink=w("alert_sink"),
        notification_service=w("notification_service"), lelik_agent_provider=w("agent_factory").get_lelik,
        answer_url="https://app.example/voice/answer", signature_verifier=twilio,
        relay_stream_url="wss://relay.example/stream", cipher=AesGcmTestCipher(), digest_key=b"k" * 32
    ), {}


def _voice_web_call(p: Probe):
    w = p.wire
    return create_voice_web_call_blueprint(cabinet_sessions=cabinet_sessions(), call_setup=w("call_setup"),
                                           media_room=w("media_room"), ephemeral_store=w("ephemeral_store"),
                                           relay_base_url="wss://relay.example", cipher=AesGcmTestCipher(), digest_key=b"k" * 32), {}


def _landing(p: Probe):
    return create_landing_blueprint(cabinet_sessions()), {}


def _mcp_consent(p: Probe):
    return build_mcp_consent_blueprint(mcp_service=p.wire("mcp_service"), cabinet_sessions=cabinet_sessions()), {}


def _slack(p: Probe):
    w = p.wire
    adapter = HTTPModeAdapter(app=w("bolt_app"), config={"SLACK_SIGNING_SECRET": "p7-signing", "SLACK_BOT_TOKEN": "x"},
                              task_service=w("task_queue"), session_store=w("session_store"),
                              conversation_handler=w("conversation_handler"), iam_service=w("iam_service"),
                              worker_queue=w("worker_queue"))
    return adapter.get_blueprint(), {"url_prefix": "/slack"}


def _telegram(p: Probe):
    w = p.wire
    adapter = TelegramWebhookAdapter(token="123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11", webhook_secret="p7-tg-secret",
                                     dedup_store=w("dedup_store"), session_store=w("session_store"),
                                     conversation_handler=w("conversation_handler"), iam_service=w("iam_service"),
                                     task_queue=w("task_queue"))
    return adapter.get_blueprint(), {"url_prefix": "/telegram"}


# reviewer edit, tidy main.py: /health, /favicon.ico and /worker moved out of main() into this factory. The gate is
# main.py's (`build_oidc_gate` over the accepted identities, on Cloud Run); the worker handler is a tripwire.
def _main_service(p: Probe):
    gate = build_oidc_gate(SA, on_cloud_run=True, label="P7 probe")
    return create_main_service_blueprint(p.wire("worker_handler"), gate,
                                         static_dir=str(ROOT / "src" / "web" / "static")), {}


def _indexer(p: Probe):
    gate = worker_oidc_gate(SA, ("https://indexer.example", "https://indexer.example/worker"), on_cloud_run=True)
    return create_indexer_worker_blueprint(p.wire("drive_indexing"), gate), {}


def _sandbox(p: Probe):
    work_root = p.tmp_path / "work"
    work_root.mkdir(exist_ok=True)
    gate = SandboxCallerGate({"render": SA}, {"render": frozenset({"render"})}, "https://sandbox.example")
    ceiling = SandboxLimits(wall_s=sc.CEILING_WALL_S, memory_bytes=sc.CEILING_MEMORY_BYTES, cpu_s=sc.CEILING_CPU_S,
                            file_bytes=sc.CEILING_FILE_BYTES)
    return create_sandbox_blueprint({SandboxOp.RENDER_DOCX: p.wire("engine")}, gate, p.wire("recycler"), ceiling,
                                    {"work_root": str(work_root), "engine_user": None, "recycle": "always"}), {}


def _sandbox_unconfigured(p: Probe):
    return create_unconfigured_blueprint(), {}


# reviewer edit, geo marks v1: the `$geo` page (GEO_MARKS_RFC §4.5), a capability URL like /d/<link_id>, so probed, not
# PUBLIC (plan): the link store is real on the evaluating fake, everything past it a tripwire, so an unknown id is
# refused before any geocode, post, append or enqueue.
def _geo_mark(p: Probe):
    service = GeoMarkService(
        links=FirestoreEphemeralStore(p.db(), "p7_geo_mark_links"), geocoder=None, sessions=p.wire("sessions"),
        channels=p.wire("channels"), task_queue=p.wire("task_queue"), users=p.wire("users"),
        localization=FileLocalizationAdapter(), digest_key=b"k" * 32, base_url="https://app.example",
        inactive_users=ActiveUsers())
    return create_geo_mark_blueprint(service), {}


# The worker REST endpoint (EXTERNAL_TASK_QUEUE_RFC §5.5): a request with no worker key is refused before the service, the
# user store or the whitelist; it writes nothing (the `401` limits are counted in memory).
def _external_task_api(p: Probe):
    limiter = build_external_task_api_limiter(
        p.db(), SimpleNamespace(worker_task_dedup_collection="p7_worker_task_dedup"))
    return create_external_task_api_blueprint(
        p.wire("external_tasks"), limiter=limiter, user_repo=p.wire("users"), whitelist_repo=p.wire("whitelist")), {}


# Voice notes (VOICE_NOTES_RFC §8): an upload with no capture key id is `401` before the intake is called (a wired intake
# here, so the 501 of an unconfigured feature is not what refuses); the key and report routes sit behind the Cabinet gate.
def _voice_notes(p: Probe):
    return create_voice_notes_blueprint(
        intake=p.wire("voice_note_intake"), opener=p.wire("voice_note_opener"), cabinet_sessions=cabinet_sessions(),
        device_sessions=p.wire("device_sessions")), {}


# The key is how main.py / indexer_main.py / sandbox_main.py name the factory (see the static check below).
FACTORIES: Dict[str, Callable[[Probe], tuple]] = {
    "create_user_cabinet_blueprint": _cabinet,
    "create_oauth_blueprint": _oauth,
    "create_device_auth_blueprint": _device_auth,
    "create_facts_pin_blueprint": _facts_pin,
    "create_microsoft_tasks_webhook_blueprint": _ms_tasks,
    "create_file_access_blueprint": _file_access,
    "create_short_link_blueprint": _short_link,
    "create_drive_link_blueprint": _drive_link,     # reviewer edit, drive MCP slice 4
    "create_geo_mark_blueprint": _geo_mark,
    "create_external_task_api_blueprint": _external_task_api,
    "create_voice_notes_blueprint": _voice_notes,
    "create_voice_control_plane_blueprint": _voice_control_plane,
    "create_voice_webhook_blueprint": _voice_webhook,
    "create_voice_web_call_blueprint": _voice_web_call,
    "create_landing_blueprint": _landing,
    "build_mcp_consent_blueprint": _mcp_consent,
    "slack_adapter.get_blueprint": _slack,
    "telegram_adapter.get_blueprint": _telegram,
    "create_main_service_blueprint": _main_service,     # reviewer edit, tidy main.py
    "create_indexer_worker_blueprint": _indexer,
    "create_sandbox_blueprint": _sandbox,
    "create_unconfigured_blueprint": _sandbox_unconfigured,
}

# Public by design: never probed. One reason each. Every entry must still exist (checked).
PUBLIC: Dict[Tuple[str, str, str], str] = {
    ("create_landing_blueprint", "GET", "/"): "the public landing page (a valid session only redirects to /cabinet)",
    ("create_landing_blueprint", "GET", "/og.png"): "share image for link previews",
    ("create_landing_blueprint", "GET", "/alek.jpg"): "brand avatar on the public landing page (hero, nav, favicon)",
    ("create_landing_blueprint", "GET", "/robots.txt"): "crawler policy",
    ("create_landing_blueprint", "GET", "/privacy"): "the public privacy policy, one fixed static page linked before sign-in",
    ("create_landing_blueprint", "GET", "/terms"): "the public terms of use, one fixed static page linked before sign-in",
    ("create_user_cabinet_blueprint", "GET", "/health"): "health check, no data",
    ("create_user_cabinet_blueprint", "GET", "/cabinet"): "static Cabinet shell; every datum comes from the gated API",
    ("create_user_cabinet_blueprint", "GET", "/cabinet/assets/<name>"):
        "the Cabinet shell's static stylesheet and scripts, an allowlist of names; every datum comes from the gated API",
    # reviewer edit, External workers help page: one fixed static file, no session read, no API call, nothing of a user.
    ("create_user_cabinet_blueprint", "GET", "/cabinet/help/workers"):
        "static External workers explainer, one fixed file; it reads no session and calls no API",
    ("create_user_cabinet_blueprint", "GET", "/cabinet/help/guide"):
        "static user guide page, one fixed file; it reads no session and calls no authenticated API",
    ("create_user_cabinet_blueprint", "GET", "/cabinet/help/guide/content"):
        "the user guide text per language, the same for everyone; it holds nothing of a user",
    ("create_voice_web_call_blueprint", "GET", "/cabinet/call"): "static call page; the call API is gated",
    ("create_voice_web_call_blueprint", "GET", "/cabinet/call/manifest.webmanifest"):
        "Home Screen install: iOS fetches it without the session cookie",
    ("create_voice_web_call_blueprint", "GET", "/cabinet/call/icon-<int:size>.png"):
        "Home Screen icon, fetched without the cookie; sizes are an allowlist (test_voice_web_call_install)",
    # reviewer edit, Lelik voice modes v1: each mode page is the static call page with a fixed mode constant injected,
    # and each mode manifest is the static manifest with a fixed name/start_url; the call API stays gated.
    ("create_voice_web_call_blueprint", "GET", "/cabinet/call/interpreter"): "static call page (interpreter mode); the call API is gated",
    ("create_voice_web_call_blueprint", "GET", "/cabinet/call/tutor"): "static call page (tutor mode); the call API is gated",
    ("create_voice_web_call_blueprint", "GET", "/cabinet/call/modes"): "static mode picker page; the call API is gated",
    ("create_voice_web_call_blueprint", "GET", "/cabinet/call/interpreter/manifest.webmanifest"):
        "Home Screen install: iOS fetches it without the session cookie",
    ("create_voice_web_call_blueprint", "GET", "/cabinet/call/tutor/manifest.webmanifest"):
        "Home Screen install: iOS fetches it without the session cookie",
    ("create_voice_web_call_blueprint", "GET", "/cabinet/call/modes/manifest.webmanifest"):
        "Home Screen install: iOS fetches it without the session cookie",
    # reviewer edit, per-mode Home Screen icons: each mode page has its own static icon, fetched like the call icon.
    ("create_voice_web_call_blueprint", "GET", "/cabinet/call/interpreter/icon-<int:size>.png"):
        "Home Screen icon (interpreter mode), fetched without the cookie; sizes are an allowlist (test_voice_web_call_mode_icons)",
    ("create_voice_web_call_blueprint", "GET", "/cabinet/call/tutor/icon-<int:size>.png"):
        "Home Screen icon (tutor mode), fetched without the cookie; sizes are an allowlist (test_voice_web_call_mode_icons)",
    ("create_oauth_blueprint", "GET", "/auth/login"): "starts sign-in: only redirects to the provider",
    ("create_oauth_blueprint", "POST", "/auth/logout"): "only clears the caller's own cookies",
    ("create_oauth_blueprint", "GET", "/auth/session.js"):
        "the shared silent-refresh script: static, no secret, and a page loads it before it has a session",
    ("create_oauth_blueprint", "GET", "/auth/login/google"):
        "the sign-in page's Google path: only redirects to the provider, like /auth/login",
    ("create_oauth_blueprint", "GET", "/auth/native/start"):
        "the app's sign-in starts before any session: validates the PKCE challenge, sets it in a cookie and only "
        "redirects to the provider, like /auth/login/google",
    ("create_oauth_blueprint", "GET", "/auth/native/done"):
        "the app's https sign-in callback, reached in a plain browser: it only burns the code in its query (single use, "
        "never redeemed or shown) and shows a fixed page (test_oauth_app_native_sign_in)",
    ("create_oauth_blueprint", "GET", "/.well-known/apple-app-site-association"):
        "Apple fetches the Associated Domains file without a session: one fixed JSON naming the app from a knob, or 404",
    ("create_oauth_blueprint", "POST", "/auth/native/exchange"):
        "the app's sign-in finishes before any session: a single-use code bound to a PKCE verifier and resume_session "
        "decide (test_oauth_app_native_sign_in)",
    ("create_device_auth_blueprint", "POST", "/auth/passkey/options"):
        "passkey sign-in starts before any session: a random challenge under a fresh nonce, nothing of a user read",
    ("create_device_auth_blueprint", "POST", "/auth/passkey/verify"):
        "passkey sign-in finishes before any session: a single-use challenge, a verified assertion and resume_session "
        "decide (test_device_auth_passkey_routes)",
    ("create_device_auth_blueprint", "POST", "/auth/app-key/options"):
        "app-key sign-in starts before any session: a random challenge under a fresh nonce, nothing of a user read",
    ("create_device_auth_blueprint", "POST", "/auth/app-key/verify"):
        "app-key sign-in finishes before any session: a single-use challenge, a verified signature of a live app key "
        "and resume_session decide (test_device_auth_app_keys)",
    # reviewer edit, tidy main.py: the two public routes that moved out of main() with /worker
    ("create_main_service_blueprint", "GET", "/health"): "health check, no data",
    ("create_main_service_blueprint", "GET", "/favicon.ico"): "the static logo browsers and link-preview bots request",
    ("create_indexer_worker_blueprint", "GET", "/health"): "health check, no data",
    ("create_sandbox_blueprint", "GET", "/health"): "health check, no data",
    ("create_unconfigured_blueprint", "GET", "/health"): "health check, no data",
}

_GRAPH_NOTIFICATION = {"value": [{"subscriptionId": "sub-1", "changeType": "updated",
                                  "resource": "me/todo/lists/L1/tasks/T1"}]}
_SLACK_EVENT = {"type": "event_callback", "event_id": "Ev1",
                "event": {"type": "message", "channel": "C1", "user": "U1", "text": "hi", "ts": "1.1"}}
# A well-formed button press (Facts S4 T5d), so an unsigned one is refused by the signature, not by a missing field.
_SLACK_PRESS = {"type": "block_actions", "user": {"id": "U1"}, "channel": {"id": "C1"}, "message": {"ts": "1.1"},
                "actions": [{"block_id": "fact_question:q1", "action_id": "still_true", "action_ts": "1.2"}]}
_TELEGRAM_UPDATE = {"update_id": 1, "message": {"message_id": 1, "date": 0, "text": "hi",
                                                "chat": {"id": 7, "type": "private"},
                                                "from": {"id": 7, "is_bot": False, "first_name": "x"}}}

# What an anonymous caller sends, where the default (no body for GET, `{"probe": true}` otherwise) would be refused
# for the wrong reason (missing input) instead of by the gate. Keyed by (method, rule).
INPUT: Dict[Tuple[str, str], dict] = {
    ("POST", "/webhook/microsoft-tasks/<user_id>"): {"json": _GRAPH_NOTIFICATION},
    ("POST", "/slack/events"): {"json": _SLACK_EVENT},
    ("POST", "/slack/interactivity"): {"form": {"payload": json.dumps(_SLACK_PRESS)}},
    ("POST", "/telegram/webhook"): {"json": _TELEGRAM_UPDATE},
    ("GET", "/mcp/consent"): {"query": {"req": "consent-jwt"}},
    ("POST", "/mcp/consent"): {"form": {"req": "consent-jwt", "action": "approve"}},
    ("GET", "/auth/callback"): {"query": {"code": "c", "state": "s"}},
    # a real kind, so the start is refused by the session gate (login), not as an unknown kind (404)
    ("GET", "/auth/connect/<kind>"): {"path": {"kind": "gmail"}},
    # a state and a code, so the callback is refused by the session gate (login), not by a missing parameter
    ("GET", "/auth/connect/callback"): {"query": {"code": "c", "state": "s"}},
    ("GET", "/join"): {"query": {"code": "INV-123"}},
    ("POST", "/v1/<op>"): {"path": {"op": "render.docx"}, "data": b"payload"},
    ("GET", "/s/<code>"): {"path": {"code": "abcdefghij"}},
    # reviewer edit, drive MCP slice 4: a well-formed id (22 URL-safe chars), so the store refuses it, not the format check
    ("GET", "/d/<link_id>"): {"path": {"link_id": "AbCdEfGhIjKlMnOpQrSt_-"}},
    # reviewer edit, geo marks v1: a well-formed id and fix, so the link store refuses them, not the shape or body checks
    ("GET", "/geo/<link_id>"): {"path": {"link_id": "AbCdEfGhIjKlMnOpQrSt_-"}},
    ("POST", "/geo/<link_id>"): {"path": {"link_id": "AbCdEfGhIjKlMnOpQrSt_-"},
                                 "json": {"latitude": 41.1, "longitude": -8.6, "accuracy": 40}},
    # A well-formed batch (Facts S4 T11b), so an anonymous one is refused by the gate, not by the body check.
    ("POST", "/api/user/facts/review-answers"): {"json": {"answers": [{"question_id": "q1", "answer": "still_true"}]}},
    # Memory inbox U5: a well-formed edit, so an anonymous confirmation is refused by the gate, not by the body check.
    ("POST", "/api/user/memory-inbox/<candidate_id>/confirm"): {"path": {"candidate_id": "c1"},
                                                                 "json": {"text": "Clara booked the Coimbra weekend"}},
    ("POST", "/api/user/memory-inbox/<candidate_id>/reject"): {"path": {"candidate_id": "c1"}},
    # Owner inbox process now: a well-formed type, so an anonymous press is refused by the gate, not by the body check.
    ("POST", "/api/user/inbox/process"): {"json": {"type": "voice_note"}},
}


def _login_redirect(resp) -> bool:
    return resp.status_code in (302, 303, 307) and urlsplit(resp.headers.get("Location", "")).path == "/auth/login"


def _default_refusal(resp) -> bool:
    return resp.status_code in (401, 403, 404) or _login_redirect(resp)


# Refusals that are not 401/403/404/login. One reason each.
REFUSAL: Dict[Tuple[str, str], Tuple[Callable, str]] = {
    ("POST", "/webhook/microsoft-tasks/<user_id>"): (
        lambda r: r.status_code == 202, "Graph requires 202 for every notification; one without the clientState is "
                                        "skipped, which the side-effect check holds"),
    ("GET", "/auth/callback"): (lambda r: r.status_code == 400, "no state cookie: the CSRF check answers 400"),
    # reviewer edit, geo marks v1
    ("POST", "/geo/<link_id>"): (lambda r: r.status_code == 410, "an unknown or used `$geo` link answers 410 (gone)"),
    # reviewer edit, voice notes: Quart's test client sends no Content-Length (checked), so 411 is the first refusal
    ("POST", "/voice-notes/v1/notes"): (
        lambda r: r.status_code == 411, "the test client declares no Content-Length, which the upload refuses first "
                                        "(411, before the key is read); `test_voice_notes_api.py` holds the 401 case"),
}
# A whole factory whose refusal is not 401/403/404/login.
FACTORY_REFUSAL: Dict[str, Tuple[Callable, str]] = {
    "create_unconfigured_blueprint": (lambda r: r.status_code == 503,
                                      "sandbox before its URL is known: every route but /health is 503 for everyone"),
}
_ARG = re.compile(r"<(?:(\w+)(?:\([^)]*\))?:)?(\w+)>")


def _url(rule: str, values: dict) -> str:
    def fill(m: "re.Match") -> str:
        converter, name = m.group(1), m.group(2)
        if name in values:
            return str(values[name])
        return {"int": "192", "path": "index.html"}.get(converter or "", "probe")
    return _ARG.sub(fill, rule)


def _build(key: str, tmp_path: Path) -> Tuple[Quart, Probe]:
    probe = Probe(tmp_path)
    blueprint, options = FACTORIES[key](probe)
    app = Quart(f"probe_{key}")
    app.register_blueprint(blueprint, **options)
    return app, probe


async def _probe_one(key: str, app: Quart, probe: Probe, method: str, rule: str) -> Optional[str]:
    """Send one anonymous request; return a failure description or None."""
    probe.touched.clear()           # construction and earlier requests do not count, only this request
    spec = INPUT.get((method, rule), {})
    kwargs: dict = {"query_string": spec.get("query")}
    if method != "GET":
        if "form" in spec:
            kwargs["form"] = spec["form"]
        elif "data" in spec:
            kwargs["data"] = spec["data"]
        else:
            kwargs["json"] = spec.get("json", {"probe": True})
    resp = await app.test_client().open(_url(rule, spec.get("path", {})), method=method, **kwargs)

    check, _ = FACTORY_REFUSAL.get(key) or REFUSAL.get((method, rule), (_default_refusal, ""))
    problems = []
    if not check(resp):
        problems.append(f"answered {resp.status_code} {resp.headers.get('Location', '')}".rstrip())
    if probe.touched:
        problems.append(f"touched {probe.touched}")
    if probe.writes():
        problems.append(f"wrote {probe.writes()}")
    return f"{method} {rule}: " + "; ".join(problems) if problems else None


def _rules(app: Quart) -> List[Tuple[str, str]]:
    return sorted((method, rule.rule) for rule in app.url_map.iter_rules() if rule.endpoint != "static"
                  for method in rule.methods - {"HEAD", "OPTIONS"})


@pytest.mark.parametrize("key", sorted(FACTORIES))
async def test_every_route_refuses_an_anonymous_caller_and_changes_nothing(key, tmp_path, monkeypatch):
    monkeypatch.setattr(user_cabinet_app, "DOCS_OWNER_USER_ID", "owner-user")  # the owner gate is live, not off
    app, probe = _build(key, tmp_path)
    routes = _rules(app)
    assert routes, f"{key} built no routes"
    failures = []
    for method, rule in routes:
        if (key, method, rule) in PUBLIC:
            continue
        failure = await _probe_one(key, app, probe, method, rule)
        if failure:
            failures.append(failure)
    assert failures == []


def test_every_public_entry_names_a_live_route(tmp_path):
    live = {key: _rules(_build(key, tmp_path)[0]) for key in {entry[0] for entry in PUBLIC}}
    stale = [entry for entry in PUBLIC if (entry[1], entry[2]) not in live[entry[0]]]
    assert stale == []


# --------------------------------------------------------------------------- the MCP SDK sub-app

# `_is_mcp_path`'s literals (src/web/mcp_dispatcher.py, checked below). The protected-resource entry is a prefix.
MCP_DISPATCHED = {"/mcp", "/mcp/", "/authorize", "/token", "/register", "/revoke",
                  "/.well-known/oauth-authorization-server", "/.well-known/oauth-protected-resource"}
MCP_PREFIXES = {"/.well-known/oauth-protected-resource"}
MCP_PUBLIC: Dict[str, str] = {
    "/.well-known/oauth-authorization-server": "RFC 8414 authorization-server metadata",
    "/.well-known/oauth-protected-resource/mcp": "RFC 9728 protected-resource metadata",
}
# OAuth endpoints answer a bad anonymous request with the RFC 6749 §5.2 errors (400/401), not a login.
_MCP_REFUSED = {400, 401, 404}
_MCP_INPUT = {
    "/register": {"json": {"redirect_uris": ["https://evil.example/cb"]}},   # anonymous DCR: the host allowlist refuses
    "/authorize": {"params": {"client_id": "unknown", "response_type": "code", "code_challenge": "c" * 43,
                              "redirect_uri": "https://claude.ai/cb"}},
    "/token": {"data": {"grant_type": "refresh_token", "refresh_token": "r"}},
}


def _mcp_world():
    db = EvalDb()
    components = build_mcp_components(
        db_client=db, env_config=SimpleNamespace(mcp_oauth_clients_collection="c", mcp_auth_codes_collection="a",
                                                 mcp_refresh_tokens_collection="r"),
        auth_config=SimpleNamespace(mcp_resource_uri="https://mcp.example.test/mcp", oauth_session_secret=SESSION_SECRET,
                                    mcp_access_token_ttl=3600, mcp_refresh_token_ttl=2592000, mcp_auth_code_ttl=600,
                                    mcp_consent_request_ttl=600),
        memory_search=MagicMock(side_effect=AssertionError("search reached anonymously")),
        cipher=AesGcmTestCipher(), digest_key=bytes(range(32)),
        user_repo=allowing_repos("u1")[0], whitelist_repo=allowing_repos("u1")[1], effective_config=resolving(allowing_repos("u1")[0]))
    return db, components.fastmcp.streamable_http_app()


def _mcp_routes(asgi) -> List[Tuple[str, str]]:
    out = []
    for route in asgi.routes:
        methods = route.methods or {"GET", "POST", "DELETE"}    # the /mcp endpoint is a raw ASGI mount: all three
        out += [(m, route.path) for m in sorted(methods - {"HEAD", "OPTIONS"})]
    return out


def _dispatched(path: str) -> bool:
    return path in MCP_DISPATCHED or any(path.startswith(p) for p in MCP_PREFIXES)


def test_every_mcp_sdk_route_is_dispatched_by_main():
    _, asgi = _mcp_world()
    assert [path for _, path in _mcp_routes(asgi) if not _dispatched(path)] == []
    assert set(MCP_PUBLIC) <= {path for _, path in _mcp_routes(asgi)}


async def test_every_mcp_route_refuses_an_anonymous_caller_and_writes_nothing():
    db, asgi = _mcp_world()
    probes = [(m, p) for m, p in _mcp_routes(asgi) if p not in MCP_PUBLIC]
    served = {path for _, path in _mcp_routes(asgi)}
    probes += [("POST", p) for p in sorted(MCP_DISPATCHED - MCP_PREFIXES - served)]   # dispatched, but no SDK route
    failures = []
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=asgi, raise_app_exceptions=False),
                                 base_url="https://mcp.example.test") as http:
        for method, path in probes:
            spec = _MCP_INPUT.get(path, {})
            resp = await http.request(method, path, **spec)
            if resp.status_code not in _MCP_REFUSED and not (path == "/mcp/" and resp.status_code == 307):
                failures.append(f"{method} {path}: answered {resp.status_code}")
    assert failures == []
    assert {name: col.docs for name, col in db.cols.items() if col.docs} == {}


# --------------------------------------------------------------------------- static companion

def _factory_name(call: ast.Call) -> str:
    return ast.unparse(call.func)


def _registered_factories(path: Path) -> List[str]:
    tree = ast.parse(path.read_text())
    assigned: Dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    assigned[target.id] = _factory_name(node.value)
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "register_blueprint":
            arg = node.args[0]
            if isinstance(arg, ast.Call):
                found.append(_factory_name(arg))
            elif isinstance(arg, ast.Name) and arg.id in assigned:
                found.append(assigned[arg.id])
            else:
                found.append(f"<unresolved {ast.unparse(arg)} in {path.name}>")
    return found


def test_every_registered_blueprint_is_one_the_probe_builds():
    registered = {name for entry in ("main.py", "indexer_main.py", "sandbox_main.py")
                  for name in _registered_factories(ROOT / entry)}
    assert registered == set(FACTORIES)


def test_main_dispatches_exactly_the_probed_mcp_paths():
    # reviewer edit, tidy main.py: the dispatcher moved out of main.py; main.py serves it through `build_shared_asgi`
    main_tree = ast.parse((ROOT / "main.py").read_text())
    assert not [n for n in ast.walk(main_tree) if isinstance(n, ast.FunctionDef) and n.name == "_is_mcp_path"]
    assert any(isinstance(n, ast.ImportFrom) and n.module == "src.web.mcp_dispatcher"
               and "build_shared_asgi" in {a.name for a in n.names} for n in ast.walk(main_tree))
    tree = ast.parse((ROOT / "src" / "web" / "mcp_dispatcher.py").read_text())
    [fn] = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_is_mcp_path"]
    literals = {n.value for n in ast.walk(fn) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    assert literals == MCP_DISPATCHED
    prefixes = {ast.literal_eval(n.args[0]) for n in ast.walk(fn)
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "startswith"}
    assert prefixes == MCP_PREFIXES
