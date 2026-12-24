"""A locked user is refused at every entry point (CABINET_DEVICE_SESSIONS_RFC §7.8 "Entry points", §10 "A check is
forgotten on a new entry point").

`ENTRY_POINTS` is the RFC's table, one row per entry point, each with the production class or route that holds its
check. `test_a_locked_user_is_refused_at_every_entry_point` builds the production graph (`prod_graph`), gives its user
`u1` a whitelisted Google identity, Slack and Telegram identities, a stored channel, a Cabinet session and an MCP grant,
then writes the lock flag the way the facts PIN transaction does (`is_active = false`, `inactive_reason = duress`) and
walks the table: each row's probe drives the production object (or the blueprint main.py builds over the graph's
objects) with the locked user and asserts the refusal. The flag alone is written first, so every check is shown to hold
by itself, without the lock's follow-up (`AccountLockService`: sessions, MCP grants, the notice), whose own row runs
last. The failures of all rows are reported together.

A new entry point cannot slip past: `test_every_route_is_an_entry_point_or_says_why_not` classifies every route the
main service serves (the pinned `main_boots_offline_url_map.txt`), the indexer's and the MCP apps' paths: each is a row of
`ENTRY_POINTS`, behind the Cabinet gate (every `/api/` route), or listed in `NOT_A_USER_ENTRY` with the reason. A new
route fails until it is classified, and classifying it as a row means adding its probe here. The wiring that lives in
the entry modules, outside the graph, is pinned by `test_the_entry_modules_hand_every_holder_its_check`.
"""
import ast
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

import httpx
import pytest
from mcp.server.fastmcp.exceptions import ToolError
from quart import Quart

from src.domain.user import InactiveReason
from tests.support.prod_graph import prod_graph  # noqa: F401  (the fixture)
from tests.support.effective_config import resolving

ROOT = Path(__file__).resolve().parents[2]
URL_MAP = Path(__file__).with_name("main_boots_offline_url_map.txt")
ALEX_EMAIL = "alex@example.com"
USER, ACCOUNT = "u1", "a1"    # the prod_graph user (tests/support/prod_graph.py)

# The RFC §7.8 table: row -> where its check lives (what the probe of the same name drives).
ENTRY_POINTS: Dict[str, str] = {
    "google_sign_in": "AuthenticationService.handle_oauth_callback (GET /auth/callback)",
    "passkey_sign_in_and_refresh": "AuthenticationService.resume_session (POST /auth/refresh, POST /auth/passkey/verify, "
                                   "POST /auth/native/exchange, POST /auth/app-key/verify)",
    "chat": "IAMService.authorize, the one IAM of the Slack and Telegram adapters (every message, queued event, "
            "slash command, button press and `$` command)",
    "worker": "create_main_service_blueprint `/worker` (inactive_users): every task type whose payload names a user",
    "proactive_delivery": "UserNotificationService.resolve_channel: every background post",
    "drive_indexer": "create_indexer_worker_blueprint `/worker` (inactive_users): drive_sync",
    "voice_session_config": "create_voice_control_plane_blueprint POST /voice/session-config (web and phone calls)",
    "voice_delegate": "create_voice_control_plane_blueprint POST /voice/delegate",
    "voice_manner": "create_voice_control_plane_blueprint POST /voice/manner",
    "mcp_grants": "MCPAuthorizationService: the code exchange, the refresh rotation, the drive-link grant",
    "mcp_facts_tool": "build_mcp_components get_user_context: a call on an access token already issued",
    "mcp_drive_tools": "build_drive_mcp_or_none (inactive_users): every drive tool call",
    "external_task_api": "create_external_task_api_blueprint (resolve_key, over the service's account-lock check): "
                         "every worker call of /external-tasks/v1",
    "voice_note_upload": "VoiceNoteIntakeService.submit (inactive_users, read fresh after the capture key's signature): "
                        "POST /voice-notes/v1/notes answers 403 account_locked and stores nothing",
    "mcp_task_tools": "build_tasks_mcp_or_none: TasksTokenVerifier (resolve_key and ExternalWorkerUserGate, each "
                      "with its account-lock check) refuses the key at the door (401); _TaskCaller.run "
                      "(inactive_users) refuses a key verified before the lock",
    "mcp_inbox_tool": "build_memory_inbox_mcp_or_none (inactive_users): _InboxCaller.run refuses every "
                      "submit_user_information call of a locked account before anything is stored",
    "mcp_inbox_intake": "build_inbox_intake_mcp_or_none (inactive_users): _IntakeCaller.run refuses every send "
                        "call of a locked account before anything is stored",
    "lesson_call_send": "OwnerInboxService.send_one (inactive_users, read fresh): the one path of a lesson call to its "
                        "project, from the Cabinet's Send, the call page's To project and Lelik's flag at the call's "
                        "end; a locked account's call is not sent and stays in the inbox",
    "cabinet_sessions": "AccountLockService.lock step 2: every device session revoked (the gate then answers 401)",
}

# Routes that are not an entry point a locked user could use, each with the reason. Keyed by (method, rule).
NOT_A_USER_ENTRY: Dict[Tuple[str, str], str] = {
    **{("GET", rule): "public page or static file: no user data" for rule in (
        "/", "/alek.jpg", "/og.png", "/robots.txt", "/health", "/favicon.ico", "/static/<path:filename>",
        "/cabinet", "/cabinet/call", "/cabinet/call/icon-<int:size>.png", "/cabinet/call/interpreter",
        "/cabinet/call/interpreter/icon-<int:size>.png", "/cabinet/call/interpreter/manifest.webmanifest",
        "/cabinet/call/manifest.webmanifest", "/cabinet/call/modes", "/cabinet/call/modes/manifest.webmanifest",
        "/cabinet/call/tutor", "/cabinet/call/tutor/icon-<int:size>.png", "/cabinet/call/tutor/manifest.webmanifest",
        "/auth/session.js", "/cabinet/assets/<name>",
        "/cabinet/help/guide", "/cabinet/help/guide/content",  # user guide: fixed static file and public text, no session read
        "/cabinet/help/workers",  # reviewer edit, External workers help page: one fixed static file, no session read
        "/privacy", "/terms")},  # reviewer edit, legal pages (consent_records_and_legal_pages.md): fixed static files, no session read
    ("GET", "/join"): "the invite confirm page, served after a session check (no live session: a redirect to the "
                       "sign-in); one fixed static file that redeems nothing (its Join button posts to "
                       "/api/user/join-team, behind the Cabinet gate)",
    ("GET", "/auth/login"): "starts a sign-in; the callback (google_sign_in) or the passkey verify decides",
    ("GET", "/auth/login/google"): "starts a Google sign-in; the callback (google_sign_in) decides",
    ("GET", "/auth/native/start"): "starts a Google sign-in for the app; the callback (google_sign_in) decides",
    ("GET", "/auth/native/done"): "the app's sign-in callback reached in a browser: burns the code, redeems nothing; "
                                  "the exchange (passkey_sign_in_and_refresh) decides",
    ("GET", "/.well-known/apple-app-site-association"): "the Associated Domains file: one fixed JSON from a knob, "
                                                        "no user data",
    ("POST", "/auth/passkey/options"): "a random challenge before any user is known; the verify decides",
    ("POST", "/auth/app-key/options"): "a random challenge before any user is known; the verify decides",
    ("POST", "/auth/logout"): "only ends the caller's own session",
    ("POST", "/voice/relay-warmup"): "Cloud Scheduler keeps the relay warm; no user",
    ("POST", "/voice/auth"): "Twilio's call webhook; the call reaches the user only through /voice/session-config",
    ("POST", "/voice/answer"): "Twilio's call webhook; the call reaches the user only through /voice/session-config",
    ("POST", "/voice/status"): "Twilio's status callback; no user data out",
    ("POST", "/voice/inbound-status"): "Twilio's status callback; no user data out",
    ("POST", "/voice/submit-transcript"): "the end of a call already connected (runs to its end by decision, §7.8); "
                                          "its summary posts through channel resolution (proactive_delivery)",
    ("POST", "/voice/delegate/abandon"): "a late answer posts through channel resolution (proactive_delivery)",
    ("GET", "/geo/<link_id>"): "a one-time link page; the turn its POST queues re-authorizes through IAM (chat)",
    ("POST", "/geo/<link_id>"): "a one-time link: the redeem reads the stored user fresh and refuses an inactive one "
                                "(GeoMarkService); the turn it queues re-authorizes through IAM (chat, geo_mark_turn)",
    ("GET", "/d/<link_id>"): "a one-time drive link: MCPAuthorizationService.grant_allowed decides (mcp_grants)",
    ("GET", "/f/<token>"): "a capability link to one file, sent to the chat before the lock: not covered by decision "
                           "(it gives what the chat history already showed)",
    ("GET", "/f/<token>/raw"): "a capability link to one file, sent to the chat before the lock: not covered by decision",
    ("GET", "/s/<code>"): "a short link to one file, sent to the chat before the lock: not covered by decision",
    ("POST", "/webhook/microsoft-tasks/<user_id>"): "Microsoft Graph's change notice: keeps the user's task index "
                                                     "current, nothing reaches the user (data is untouched, §7.8)",
}

# Routes that are a row of ENTRY_POINTS.
ROUTE_ROWS: Dict[Tuple[str, str], str] = {
    ("GET", "/auth/callback"): "google_sign_in",
    ("POST", "/auth/refresh"): "passkey_sign_in_and_refresh",
    ("POST", "/auth/passkey/verify"): "passkey_sign_in_and_refresh",
    ("POST", "/auth/native/exchange"): "passkey_sign_in_and_refresh",
    ("POST", "/auth/app-key/verify"): "passkey_sign_in_and_refresh",
    ("POST", "/slack/events"): "chat",
    ("POST", "/slack/commands"): "chat",
    ("POST", "/slack/interactivity"): "chat",
    ("POST", "/telegram/webhook"): "chat",
    ("POST", "/worker"): "worker",
    ("POST", "/voice/session-config"): "voice_session_config",
    ("POST", "/voice/delegate"): "voice_delegate",
    ("POST", "/voice/manner"): "voice_manner",
    ("POST", "/voice-notes/v1/notes"): "voice_note_upload",
    ("POST", "/api/user/inbox/<item_id>/send"): "lesson_call_send",
    ("GET", "/api/voice-notes/key"): "cabinet_sessions",
    ("POST", "/api/voice-notes/report"): "cabinet_sessions",
    **{(m, f"/external-tasks/v1{rule}"): "external_task_api" for m, rule in (
        ("GET", "/tasks"), ("POST", "/claim"), ("POST", "/tasks/<task_id>/renew"),
        ("POST", "/tasks/<task_id>/result"), ("POST", "/tasks/<task_id>/release"),
        ("POST", "/tasks/<task_id>/fail"), ("GET", "/tasks/<task_id>/files/<int:number>"))},
    **{(m, rule): "cabinet_sessions" for m, rule in (
        ("GET", "/auth/me"), ("POST", "/auth/link-oauth"), ("GET", "/auth/connect/<kind>"),
        ("GET", "/auth/connect/callback"), ("GET", "/mcp/consent"), ("POST", "/mcp/consent"), ("GET", "/cabinet/docs"),
        ("GET", "/cabinet/docs/"), ("GET", "/cabinet/docs/<path:filename>"))},
}
CABINET_GATE_PREFIX = "/api/"    # every /api/ route sits behind the Cabinet gate (cabinet_sessions)

# The indexer service's routes and the MCP apps' paths (main.py dispatches the latter before the Quart app).
INDEXER_ROUTES = {("POST", "/worker"): "drive_indexer", ("GET", "/health"): None}
MCP_PATHS = {"/mcp": "mcp_facts_tool", "/token": "mcp_grants", "/authorize": "cabinet_sessions",
             "/register": None, "/revoke": None, "/drive-mcp": "mcp_drive_tools", "/tasks-mcp": "mcp_task_tools",
             "/memory-inbox-mcp": "mcp_inbox_tool", "/inbox-mcp": "mcp_inbox_intake"}


# ---------------------------------------------------------------------------------------------- static checks

def _served_routes() -> List[Tuple[str, str]]:
    lines = [line for line in URL_MAP.read_text().splitlines() if line and not line.startswith("#")]
    return sorted({tuple(line.split(" ", 1)) for line in lines})  # type: ignore[misc]


def _mcp_literals() -> set:
    tree = ast.parse((ROOT / "src/web/mcp_dispatcher.py").read_text())
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_is_mcp_path")
    found = {n.value for n in ast.walk(fn) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    return {p.rstrip("/") or "/" for p in found if not p.startswith("/.well-known")}


def _mcp_owner_paths() -> set:
    """The resource paths `mcp_owner` routes to an app of its own (the `*_PATH` names it reads), so a new MCP app is
    classified the day the dispatcher routes to it. A path written there as a literal fails instead of slipping by."""
    from src.domain import mcp_resource
    tree = ast.parse((ROOT / "src/web/mcp_dispatcher.py").read_text())
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "mcp_owner")
    literals = {n.value for n in ast.walk(fn) if isinstance(n, ast.Constant) and isinstance(n.value, str)
                and n.value.startswith("/")}
    assert literals <= {"/", "/.well-known/oauth-protected-resource"}, literals
    names = {n.id for n in ast.walk(fn) if isinstance(n, ast.Name) and n.id.endswith("_PATH")}
    return {getattr(mcp_resource, name) for name in names}


def test_every_route_is_an_entry_point_or_says_why_not():
    unclassified = [r for r in _served_routes() if r not in ROUTE_ROWS and r not in NOT_A_USER_ENTRY
                    and not r[1].startswith(CABINET_GATE_PREFIX)]
    assert unclassified == [], "classify each new route: a row of ENTRY_POINTS (and its probe) or NOT_A_USER_ENTRY"
    stale = [r for r in [*ROUTE_ROWS, *NOT_A_USER_ENTRY] if r not in _served_routes()]
    assert stale == []
    assert set(ROUTE_ROWS.values()) <= set(ENTRY_POINTS)


def test_the_indexer_and_mcp_paths_are_classified():
    from src.domain.mcp_resource import DRIVE_PATH, TASKS_PATH
    from src.web.indexer_worker_app import create_indexer_worker_blueprint
    app = Quart("indexer")
    app.register_blueprint(create_indexer_worker_blueprint(None, None))   # type: ignore[arg-type]
    served = {(m, r.rule) for r in app.url_map.iter_rules() if r.endpoint != "static"
              for m in r.methods - {"HEAD", "OPTIONS"}}
    assert served == set(INDEXER_ROUTES)
    # reviewer edit, /tasks-mcp: the path set is derived from the dispatcher (`mcp_owner`), not a hand list beside it,
    # which had gone blind to the tasks app; DRIVE_PATH and TASKS_PATH are both in the derived set.
    assert {DRIVE_PATH, TASKS_PATH} <= _mcp_owner_paths()
    assert _mcp_literals() | _mcp_owner_paths() == set(MCP_PATHS)
    assert {v for v in [*INDEXER_ROUTES.values(), *MCP_PATHS.values()] if v} <= set(ENTRY_POINTS)


def _calls(path: str, name: str) -> List[ast.Call]:
    tree = ast.parse((ROOT / path).read_text())
    return [n for n in ast.walk(tree) if isinstance(n, ast.Call) and ast.unparse(n.func).endswith(name)]


@pytest.mark.parametrize("path,factory,expected", [
    ("main.py", "create_main_service_blueprint", "app.inactive_users"),
    ("main.py", "create_voice_control_plane_blueprint", "app.inactive_users"),
    ("main.py", "build_drive_mcp_or_none", "mcp_components.inactive_users"),
    ("main.py", "build_tasks_mcp_or_none", "mcp_components.inactive_users"),
    # main.py's one call `build_memory_inbox_mcp_for(app, mcp_components)` hands the facts app's check on here
    ("src/composition/memory_inbox_mcp_setup.py", "build_memory_inbox_mcp_or_none", "mcp.inactive_users"),
    # main.py's one call `build_inbox_intake_mcp_for(app, mcp_components, ...)` hands the facts app's check on here
    ("src/composition/inbox_intake_mcp_setup.py", "build_inbox_intake_mcp_or_none", "mcp.inactive_users"),
    ("indexer_main.py", "create_indexer_worker_blueprint", "InactiveUserCheck(users)"),
])
def test_the_entry_modules_hand_every_holder_its_check(path, factory, expected):
    """The holders whose check is optional (None does not check) get it where the entry module builds them; a holder
    built without it would serve a locked user."""
    calls = _calls(path, factory)
    assert calls, f"{path} no longer calls {factory}"
    for call in calls:
        given = {k.arg: ast.unparse(k.value) for k in call.keywords}
        if path == "indexer_main.py" and ast.unparse(call.args[0]) == "None":
            continue   # the first deploy pass: no tick service, /worker answers 503
        assert given.get("inactive_users") == expected, ast.unparse(call)


# ---------------------------------------------------------------------------------------------- the walk

class Recorder:
    """A dependency the refused path must never reach: every call is recorded and answers None."""

    def __init__(self) -> None:
        self.calls: List[str] = []

    def __getattr__(self, name: str):
        if name.startswith("__"):
            raise AttributeError(name)

        async def call(*args: Any, **kwargs: Any) -> None:
            self.calls.append(name)
        return call


class World:
    """The prod graph and what the probes share."""

    def __init__(self, graph: Any, monkeypatch: Any) -> None:
        self.graph, self.app, self.db = graph, graph.app, graph.offline.db
        self.monkeypatch = monkeypatch
        self.mcp: Any = None
        self.codes: List[str] = []
        self.refresh_token = ""
        self.grant_id: Optional[str] = None
        self.posts_before_lock = 0
        self.slack_posts: List[Tuple[str, str]] = []   # (channel, text) of every Slack post, at the SDK boundary

        async def chat_post_message(client: Any, *, channel: str, text: Optional[str] = None, **_: Any) -> dict:
            self.slack_posts.append((channel, text or ""))
            return {"ok": True, "channel": channel, "ts": "1.1"}
        import slack_sdk.web.async_client
        monkeypatch.setattr(slack_sdk.web.async_client.AsyncWebClient, "chat_postMessage", chat_post_message)

    async def prepare(self) -> None:
        """Alex's identities, channel, Cabinet session and MCP grant, all made while the account is open."""
        from src.config.environment import EnvironmentConfig
        from src.composition.mcp_setup import build_mcp_components
        from src.domain.device_session import SessionAuthKind
        from src.domain.mcp import MCPClient
        from src.services.mcp_authorization_service import AuthorizationParams
        app = self.app
        await app.whitelist_repo.collection.document("config").set({"allowed_emails": [ALEX_EMAIL]})
        user = await app.user_repo.get_user(USER)
        user.email, user.external_user_id = ALEX_EMAIL, "firebase|alex"
        user.auth_metadata = {"email": ALEX_EMAIL}
        user.platform_identities = {"slack": "U-alex", "telegram": "7001"}
        await app.user_repo.create_user(user)
        await app.notification_service.save_primary(USER, "slack", "C-alex")
        account = await app.account_repo.get_account(ACCOUNT)
        await app.device_sessions.start(user, account, label="iPhone", platform_hint="iPhone",
                                        auth_kind=SessionAuthKind.GOOGLE)
        self.mcp = build_mcp_components(
            db_client=self.db, env_config=EnvironmentConfig(), auth_config=app.auth_config,
            memory_search=app.agent_factory.get_memory_search, cipher=app.cipher, digest_key=app.digest_key,
            user_repo=app.user_repo, whitelist_repo=app.whitelist_repo, effective_config=resolving(app.user_repo))
        auth = self.mcp.authorization_service
        client = MCPClient(client_id="mcp-claude", client_secret="s", client_name="Claude",
                           redirect_uris=["https://claude.ai/api/mcp/auth_callback"],
                           created_at=datetime.now(timezone.utc))
        await auth.save_client(client)
        for _ in range(2):
            url = await auth.build_consent_redirect(client, AuthorizationParams(
                redirect_uri="https://claude.ai/api/mcp/auth_callback", code_challenge="c" * 43,
                scopes=["user_context"]))
            code, _ = await auth.issue_auth_code_for_consent(url.split("req=")[1], USER, ACCOUNT)
            self.codes.append(code)
        issued = await auth.finalize_auth_code(self.codes.pop())
        self.refresh_token = issued.refresh_token
        self.grant_id = auth.verify_access_token(issued.access_token).grant_id
        assert await auth.grant_allowed(USER, self.grant_id) is True

    async def lock(self) -> None:
        """The flag as the facts PIN transaction writes it; nothing else of the lock runs yet."""
        self.posts_before_lock = len(self.slack_posts)   # the new-sign-in notice of `prepare`
        user = await self.app.user_repo.get_user(USER)
        user.is_active, user.inactive_reason = False, InactiveReason.DURESS
        await self.app.user_repo.update_user_fields(user, ("is_active", "inactive_reason"))

    def token_ctx(self) -> Any:
        from src.composition.mcp_sdk_oauth_provider import AlekAccessToken
        token = AlekAccessToken(token="jwt", client_id="mcp-claude", scopes=["user_context"], expires_at=4102444800,
                                resource=self.app.auth_config.mcp_resource_uri, user_id=USER, account_id=ACCOUNT)
        return SimpleNamespace(request_context=SimpleNamespace(request=SimpleNamespace(
            user=SimpleNamespace(access_token=token))))


Probe = Callable[[World], Awaitable[None]]
PROBES: Dict[str, Probe] = {}


def probe(name: str) -> Callable[[Probe], Probe]:
    def register(fn: Probe) -> Probe:
        PROBES[name] = fn
        return fn
    return register


@probe("google_sign_in")
async def _google_sign_in(w: World) -> None:
    from src.domain.exceptions import AccountLockedError
    from src.ports.auth_port import OAuthTokens, OAuthUserInfo, TokenClaims
    provider = w.app.auth_registry.get_provider()

    async def tokens(code: str, redirect_uri: str) -> OAuthTokens:
        return OAuthTokens(access_token="at", id_token="it", expires_in=3600)

    async def claims(id_token: str) -> TokenClaims:
        return TokenClaims(sub="alex", iss="https://accounts.google.com", aud="client", exp=datetime.now(),
                           iat=datetime.now(), email=ALEX_EMAIL, email_verified=True)

    async def info(access_token: str) -> OAuthUserInfo:
        return OAuthUserInfo(sub="alex", email=ALEX_EMAIL, email_verified=True)

    for name, fn in (("exchange_code_for_tokens", tokens), ("verify_token", claims), ("get_user_info", info)):
        w.monkeypatch.setattr(provider, name, fn)
    with pytest.raises(AccountLockedError):
        await w.app.auth_service.handle_oauth_callback(code="c", redirect_uri=w.app.auth_config.oauth_redirect_uri)


@probe("passkey_sign_in_and_refresh")
async def _resume(w: World) -> None:
    from src.domain.exceptions import AccessDeniedError
    with pytest.raises(AccessDeniedError):
        await w.app.auth_service.resume_session(USER)


@probe("chat")
async def _chat(w: World) -> None:
    from src.services.iam_service import ACCOUNT_LOCKED_REPLY
    adapters = [a for a in (w.app.slack_adapter, w.app.telegram_adapter) if a is not None]
    assert w.app.slack_adapter is not None
    for adapter, (platform, platform_id) in zip(adapters, (("slack", "U-alex"), ("telegram", "7001"))):
        decision = await adapter.iam_service.authorize(platform, platform_user_id=platform_id)
        assert (decision.action, decision.user, decision.message) == ("reject", None, ACCOUNT_LOCKED_REPLY), platform


@probe("worker")
async def _worker(w: World) -> None:
    from src.web.main_service_routes import create_main_service_blueprint

    async def open_gate(_: Optional[str]) -> bool:
        return True
    app = Quart("worker")
    app.register_blueprint(create_main_service_blueprint(
        w.app.worker_handler, open_gate, static_dir=str(ROOT / "src/web/static"),
        inactive_users=w.app.inactive_users))
    for payload in ({"task_type": "fact_review", "user_id": USER, "account_id": ACCOUNT},
                    {"task_type": "agent_execution", "context": {"user_id": USER, "account_id": ACCOUNT}}):
        response = await app.test_client().post("/worker", json=payload)
        assert (response.status_code, await response.get_json()) == (200, {"skipped": "user_inactive"}), payload


@probe("proactive_delivery")
async def _delivery(w: World) -> None:
    service = w.app.notification_service
    assert await service.resolve_channel(USER) is None
    assert await service.resolve_channel(USER, "C-origin", "slack") is None
    assert await service.notify_raw(USER, ACCOUNT, "Reminder: water the plants") is False


@probe("drive_indexer")
async def _indexer(w: World) -> None:
    from src.domain.connection_scope import ConnectionScope
    from src.domain.drive_task_keys import scope_payload
    from src.services.inactive_user_check import InactiveUserCheck
    from src.web.indexer_worker_app import create_indexer_worker_blueprint
    indexing = Recorder()

    async def open_gate(_: Optional[str]) -> bool:
        return True
    app = Quart("indexer")
    app.register_blueprint(create_indexer_worker_blueprint(indexing, open_gate,   # type: ignore[arg-type]
                                                           inactive_users=InactiveUserCheck(w.app.user_repo)))
    response = await app.test_client().post("/worker", json={"task_type": "drive_sync",
                                                             **scope_payload(ConnectionScope(USER, "c1"), None)})
    assert (response.status_code, await response.get_json()) == (200, {"skipped": "user_inactive"})
    assert indexing.calls == []


def _voice_app(w: World, lelik: Recorder, tokens: Recorder, manner: Optional[Recorder] = None) -> Tuple[Any, Any]:
    from src.adapters.firestore_ephemeral_store import FirestoreEphemeralStore
    from src.web.voice_control_plane_app import create_voice_control_plane_blueprint
    store = FirestoreEphemeralStore(w.db, "entry_point_voice")

    async def open_gate(_: Optional[str]) -> bool:
        return True

    async def lelik_of(user_id: str) -> None:
        lelik.calls.append(user_id)
    app = Quart("voice")
    app.register_blueprint(create_voice_control_plane_blueprint(
        ephemeral_store=store, quota_service=Recorder(), prompt_content_store=Recorder(), summary_consumer=Recorder(),
        oidc_verifier=open_gate, alert_sink=Recorder(), lelik_agent_provider=lelik_of, digest_key=w.app.digest_key,
        voice_mcp_tokens=tokens, voice_mcp_minting=True, inactive_users=w.app.inactive_users, manner_service=manner))
    return app.test_client(), store


@probe("voice_session_config")
async def _session_config(w: World) -> None:
    from src.domain.voice_ticket_keys import ticket_key
    lelik, tokens = Recorder(), Recorder()
    client, store = _voice_app(w, lelik, tokens)
    await store.set(ticket_key(w.app.digest_key, "t-alex"), {"user_id": USER, "account_id": ACCOUNT,
                                                            "mode": "companion", "voice": {"provider": "xai"}},
                    ttl_s=300)
    response = await client.post("/voice/session-config", json={"ticket": "t-alex"})
    assert (response.status_code, await response.get_json()) == (403, {"error": "account locked"})
    assert tokens.calls == []


@probe("voice_delegate")
async def _delegate(w: World) -> None:
    lelik = Recorder()
    client, _ = _voice_app(w, lelik, Recorder())
    response = await client.post("/voice/delegate", json={"user_id": USER, "account_id": ACCOUNT,
                                                          "request": "what is on my list"})
    assert (response.status_code, await response.get_json()) == (403, {"error": "account locked"})
    assert lelik.calls == []


@probe("voice_manner")
async def _manner(w: World) -> None:
    from src.domain.voice_manner import DEFAULT_MANNER
    manner = Recorder()
    client, _ = _voice_app(w, Recorder(), Recorder(), manner)
    pair = {"tone": DEFAULT_MANNER.tone, "role": DEFAULT_MANNER.role}
    response = await client.post("/voice/manner", json={
        "ticket": "t-alex", "user_id": USER, "account_id": ACCOUNT, **pair, "slots": {"identity": "a", "voice": "b"},
        "turns": [{"caller": "Tell me a riddle.", "reply": "What has keys?", **pair}]})
    assert (response.status_code, await response.get_json()) == (403, {"error": "account locked"})
    assert manner.calls == []


@probe("mcp_grants")
async def _mcp_grants(w: World) -> None:
    from src.services.mcp_authorization_service import MCPInvalidGrant
    auth = w.mcp.authorization_service
    with pytest.raises(MCPInvalidGrant):
        await auth.finalize_auth_code(w.codes.pop())
    assert await auth.grant_allowed(USER, w.grant_id) is False
    with pytest.raises(MCPInvalidGrant):
        await auth.rotate_refresh_token(w.refresh_token)


@probe("mcp_facts_tool")
async def _mcp_facts(w: World) -> None:
    from src.composition.mcp_setup import FACTS_TOOL
    from src.domain.mcp import ACCOUNT_LOCKED_TOOL_ERROR
    tool = w.mcp.fastmcp._tool_manager.get_tool(FACTS_TOOL)
    with pytest.raises(ToolError) as err:
        await tool.run({"queries": ["car"], "need": "What the user's car is"}, context=w.token_ctx())
    assert ACCOUNT_LOCKED_TOOL_ERROR in str(err.value)


@probe("mcp_drive_tools")
async def _mcp_drive(w: World) -> None:
    from src.composition.drive_connector_tools import build_drive_connector_tools
    from src.composition.drive_mcp_setup import build_drive_mcp_or_none
    from src.domain.mcp import ACCOUNT_LOCKED_TOOL_ERROR
    from src.domain.mcp_resource import DRIVE_PATH, drive_resource_uri
    from src.services.mcp_authorization_service import VerifiedAccessToken
    from tests.support.drive_connector_texts import TokenStore
    drive_uri = drive_resource_uri(w.app.auth_config.mcp_resource_uri)
    reads = Recorder()

    class Auth:
        def verify_access_token(self, token: str, *, resource: Optional[str] = None) -> Optional[VerifiedAccessToken]:
            return VerifiedAccessToken(token=token, client_id="mcp-claude", user_id=USER, account_id=ACCOUNT,
                                       scopes=["drive_read"], resource=drive_uri, expires_at=4_102_444_800)

    tools = await build_drive_connector_tools(conversion_service=reads, drive_service=reads,   # type: ignore[arg-type]
                                              drive_search=reads, drive_notes=None, token_repo=TokenStore(),  # type: ignore[arg-type]
                                              alert_sink=None, links=object())  # type: ignore[arg-type]
    drive = build_drive_mcp_or_none(Auth(), w.app.auth_config, tools=tools, inactive_users=w.mcp.inactive_users)
    assert drive is not None
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "search_drive", "arguments": {"query": "Tom's plan"}}}
    headers = {"Accept": "application/json, text/event-stream", "Authorization": "Bearer drive-token"}
    base = drive_uri[: -len(DRIVE_PATH)]
    transport = httpx.ASGITransport(app=drive.streamable_http_app(), raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url=base) as http:
        async with drive.session_manager.run():
            resp = await http.post(DRIVE_PATH, json=body, headers=headers)
    data = next(line[len("data: "):] for line in resp.text.splitlines() if line.startswith("data: ")) \
        if resp.headers["content-type"].startswith("text/event-stream") else resp.text
    result = json.loads(data)["result"]
    assert result["isError"] is True and result["content"][0]["text"] == ACCOUNT_LOCKED_TOOL_ERROR
    assert reads.calls == []


@probe("external_task_api")
async def _external_task_api(w: World) -> None:
    """A worker with a live key of the locked user: the flag is on and the worker and key are written into the stores
    directly (the service refuses to mint for a locked user), and a claim on the blueprint main.py builds is refused
    with the lock's code."""
    from src.adapters.firestore_external_worker_store import FirestoreExternalWorkerStore
    from src.composition.external_task_api_setup import build_external_task_api_limiter
    from src.config.environment import EnvironmentConfig
    from src.domain.external_worker import ExternalWorker
    from src.domain.external_worker_key import (
        WORKER_KEY_DIGEST_PURPOSE,
        WORKER_KEY_PREFIX,
        ExternalWorkerKey,
        key_hint,
    )
    from src.domain.secret_digest import keyed_digest
    from src.web.external_task_api import create_external_task_api_blueprint
    assert w.app.external_tasks is not None
    env, now = EnvironmentConfig(), datetime.now(timezone.utc)
    await w.db.collection(env.domain_users_collection).document(USER).update({"config.external_tasks_enabled": True})
    raw = WORKER_KEY_PREFIX + "E" * 43
    store = FirestoreExternalWorkerStore(w.db, env)
    assert await store.create_worker(ExternalWorker(worker_id="wrk-1", user_id=USER, account_id=ACCOUNT,
                                                    label="research", created_at=now, updated_at=now), 10) is None
    assert await store.create_key(ExternalWorkerKey(
        key_digest=keyed_digest(w.app.digest_key, WORKER_KEY_DIGEST_PURPOSE, raw), user_id=USER, account_id=ACCOUNT,
        worker_id="wrk-1", hint=key_hint(raw), created_at=now), 3) is None
    app = Quart("external_task_api")
    app.register_blueprint(create_external_task_api_blueprint(
        w.app.external_tasks, limiter=build_external_task_api_limiter(w.db, env), user_repo=w.app.user_repo,
        whitelist_repo=w.app.whitelist_repo))
    response = await app.test_client().post("/external-tasks/v1/claim", headers={"Authorization": f"Bearer {raw}"})
    assert (response.status_code, await response.get_json()) == (403, {"code": "account_locked"})


@probe("voice_note_upload")
async def _voice_note_upload(w: World) -> None:
    """A capture key of the locked user (stored directly: the signature is real, the ceremony is not what is probed) signs
    an upload; the blueprint main.py builds over the graph's intake answers 403 and stores nothing."""
    import hashlib

    from src.domain.owner_inbox import item_id_for
    from src.domain.passkey import Passkey, PasskeyKind, credential_hash
    from src.domain.passkey_app_key import APP_KEY_ALGORITHM
    from src.domain.voice_note import note_submit_message
    from src.web.cabinet_auth import CabinetSessionVerifier
    from src.web.voice_notes_api import create_voice_notes_blueprint
    from tests.support.app_key_device import AppKeyDevice
    voice = w.app.owner_inbox.voice_notes
    assert voice is not None
    device, now, body = AppKeyDevice(), datetime.now(timezone.utc), b"sealed"
    key = Passkey(cred_hash=credential_hash(device.key_id()), credential_id=device.key_id(), user_id=USER,
                  account_id=ACCOUNT, kind=PasskeyKind.CAPTURE_KEY, public_key=device.public_key(),
                  algorithm=APP_KEY_ALGORITHM, sign_count=0, label="iPhone", platform_hint="iPhone",
                  backup_eligible=False, created_at=now, install_id="install-0001-invented")
    assert await w.app.passkeys._repo.add_passkey(key)
    note_id, sealed_at = "9f1c2a3b-7d4e-4f5a-8b6c-1d2e3f4a5b6c", int(now.timestamp())
    signed = device.sign(note_submit_message(uuid.UUID(note_id), hashlib.sha256(body).digest(), sealed_at))
    app = Quart("voice_notes")
    app.register_blueprint(create_voice_notes_blueprint(
        intake=voice.intake, opener=voice.opener, cabinet_sessions=CabinetSessionVerifier(
            w.app.session_service, w.app.device_sessions), device_sessions=w.app.device_sessions))
    response = await app.test_client().post("/voice-notes/v1/notes", data=body, headers={
        "Content-Length": str(len(body)), "X-Alek-Key-Id": signed["key_id"], "X-Alek-Note-Id": note_id,
        "X-Alek-Sealed-At": str(sealed_at), "X-Alek-Signature": signed["signature"],
        "X-Alek-Mldsa-Signature": signed["mldsa_signature"]})
    assert (response.status_code, await response.get_json()) == (403, {"error": "account_locked"})
    assert await w.app.owner_inbox.store.get(item_id_for(USER, "voice_note", note_id)) is None


@probe("mcp_task_tools")
async def _mcp_tasks(w: World) -> None:
    """A worker with a live key of the locked user (written into the stores directly, as for the REST row), and the
    tasks app built as main.py builds it over the graph's objects (the texts from the marker tokens: the offline graph
    holds no prompt tokens). The key is refused at the door with 401; a call on a key verified before the lock answers
    the lock's text."""
    from src.adapters.firestore_external_worker_store import FirestoreExternalWorkerStore
    from src.composition.mcp_sdk_oauth_provider import AlekAccessToken
    from src.composition.mcp_setup import TASKS_SCOPE
    from src.composition.tasks_mcp_setup import build_tasks_mcp_or_none
    from src.config.environment import EnvironmentConfig
    from src.domain import external_task_mcp_contract as contract
    from src.domain.external_worker import ExternalWorker
    from src.domain.external_worker_key import (
        WORKER_KEY_DIGEST_PURPOSE,
        WORKER_KEY_PREFIX,
        ExternalWorkerKey,
        key_hint,
    )
    from src.domain.mcp import ACCOUNT_LOCKED_TOOL_ERROR
    from src.domain.mcp_resource import TASKS_PATH, tasks_resource_uri
    from src.domain.secret_digest import keyed_digest
    from src.domain.voice_mcp_token import McpTokenKind
    from tests.support.task_mcp_texts import TaskTokenStore
    assert w.app.external_tasks is not None
    env, now = EnvironmentConfig(), datetime.now(timezone.utc)
    await w.db.collection(env.domain_users_collection).document(USER).update({"config.external_tasks_enabled": True})
    raw = WORKER_KEY_PREFIX + "T" * 43
    digest = keyed_digest(w.app.digest_key, WORKER_KEY_DIGEST_PURPOSE, raw)
    store = FirestoreExternalWorkerStore(w.db, env)
    assert await store.create_worker(ExternalWorker(worker_id="wrk-mcp", user_id=USER, account_id=ACCOUNT,
                                                    label="mcp-research", created_at=now, updated_at=now), 10) is None
    assert await store.create_key(ExternalWorkerKey(
        key_digest=digest, user_id=USER, account_id=ACCOUNT, worker_id="wrk-mcp", hint=key_hint(raw),
        created_at=now), 3) is None
    tasks = await build_tasks_mcp_or_none(
        external_tasks=w.app.external_tasks, db_client=w.db, env_config=env, user_repo=w.app.user_repo,
        whitelist_repo=w.app.whitelist_repo, token_repo=TaskTokenStore(),  # type: ignore[arg-type]
        alert_sink=None, inactive_users=w.mcp.inactive_users, auth_config=w.app.auth_config)
    assert tasks is not None
    tasks_uri = tasks_resource_uri(w.app.auth_config.mcp_resource_uri)

    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": contract.CLAIM_TASK, "arguments": {}}}
    headers = {"Accept": "application/json, text/event-stream", "Authorization": f"Bearer {raw}"}
    transport = httpx.ASGITransport(app=tasks.streamable_http_app(), raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url=tasks_uri[: -len(TASKS_PATH)]) as http:
        async with tasks.session_manager.run():
            resp = await http.post(TASKS_PATH, json=body, headers=headers)
    assert resp.status_code == 401

    token = AlekAccessToken(token=digest, client_id=McpTokenKind.WORKER_KEY.value, scopes=[TASKS_SCOPE],
                            expires_at=None, resource=tasks_uri, user_id=USER, account_id=ACCOUNT,
                            kind=McpTokenKind.WORKER_KEY, worker_id="wrk-mcp")
    ctx = SimpleNamespace(request_context=SimpleNamespace(request=SimpleNamespace(
        user=SimpleNamespace(access_token=token))))
    result = await tasks._tool_manager.get_tool(contract.CLAIM_TASK).run({}, context=ctx)
    assert (result.isError, [c.text for c in result.content]) == (True, [ACCOUNT_LOCKED_TOOL_ERROR])


@probe("mcp_inbox_tool")
async def _mcp_inbox(w: World) -> None:
    """The inbox app built as main.py builds it over the graph's objects (the texts from the marker tokens: the offline
    graph holds no prompt tokens), and a call on an access token of the inbox resource issued before the lock: it
    answers the lock's text and stores nothing."""
    from src.composition.mcp_sdk_oauth_provider import AlekAccessToken
    from src.composition.mcp_setup import MEMORY_INBOX_SCOPE
    from src.composition.memory_inbox_mcp_setup import build_memory_inbox_mcp_or_none
    from src.domain import memory_inbox_mcp_contract as contract
    from src.domain.mcp import ACCOUNT_LOCKED_TOOL_ERROR
    from src.domain.mcp_resource import memory_inbox_resource_uri
    from tests.support.memory_inbox_mcp_texts import InboxTokenStore
    assert w.app.memory_inbox is not None
    inbox = await build_memory_inbox_mcp_or_none(
        inbox=w.app.memory_inbox.service, token_repo=InboxTokenStore(),  # type: ignore[arg-type]
        alert_sink=None, inactive_users=w.mcp.inactive_users, auth_config=w.app.auth_config,
        authorization_service=w.mcp.authorization_service)
    assert inbox is not None
    token = AlekAccessToken(token="jwt", client_id="mcp-claude", scopes=[MEMORY_INBOX_SCOPE], expires_at=4102444800,
                            resource=memory_inbox_resource_uri(w.app.auth_config.mcp_resource_uri), user_id=USER,
                            account_id=ACCOUNT)
    ctx = SimpleNamespace(request_context=SimpleNamespace(request=SimpleNamespace(
        user=SimpleNamespace(access_token=token))))
    result = await inbox._tool_manager.get_tool(contract.TOOL).run({"items": ["Clara booked the Coimbra weekend"]},
                                                                   context=ctx)
    assert (result.isError, [c.text for c in result.content]) == (True, [ACCOUNT_LOCKED_TOOL_ERROR])
    assert await w.app.memory_inbox.store.received(USER, 40) == []


@probe("mcp_inbox_intake")
async def _mcp_inbox_intake(w: World) -> None:
    """The intake app built as main.py builds it over the graph's owner inbox, and a send call on an access token
    of the inbox resource (bound to the money box) issued before the lock: it answers the closed `refused` line of the
    connection and stores nothing."""
    from src.composition.inbox_intake_mcp_setup import build_inbox_intake_mcp_or_none
    from src.composition.mcp_sdk_oauth_provider import AlekAccessToken
    from src.composition.mcp_setup import INBOX_SCOPE
    from src.config.environment import EnvironmentConfig
    from src.domain import inbox_intake_texts as texts
    from src.domain.mcp_resource import inbox_resource_uri
    from src.domain.money_transaction import MONEY_TRANSACTION_TYPE_ID
    from src.domain.owner_inbox import OwnerInboxState
    from src.domain.owner_inbox_intake import RefusalReason, Verdict
    assert w.app.owner_inbox is not None
    intake = build_inbox_intake_mcp_or_none(
        owner_inbox=w.app.owner_inbox, db_client=w.db, env_config=EnvironmentConfig(),
        inactive_users=w.mcp.inactive_users, auth_config=w.app.auth_config,
        authorization_service=w.mcp.authorization_service)
    assert intake is not None
    token = AlekAccessToken(token="jwt", client_id="mcp-claude", scopes=[INBOX_SCOPE], expires_at=4102444800,
                            resource=inbox_resource_uri(w.app.auth_config.mcp_resource_uri), user_id=USER,
                            account_id=ACCOUNT, grant_id=w.grant_id, box=MONEY_TRANSACTION_TYPE_ID)
    ctx = SimpleNamespace(request_context=SimpleNamespace(request=SimpleNamespace(
        user=SimpleNamespace(access_token=token))))
    record = {"source_id": "FA-0137", "occurred_at": "2026-09-15", "text": "FA-0137 249,00 EUR"}
    result = await intake._tool_manager.get_tool(texts.TOOL).run({"envelopes": [record]}, context=ctx)
    # reviewer edit, mailbox: the whole-call refusal names its reason, the connection
    assert (result.isError, [c.text for c in result.content]) == (
        True, [texts.call_answer(Verdict.refused(RefusalReason.CONNECTION))])
    assert await w.app.owner_inbox.store.list_items(
        USER, {OwnerInboxState.RECEIVED, OwnerInboxState.PENDING}, MONEY_TRANSACTION_TYPE_ID) == []


@probe("lesson_call_send")
async def _lesson_call_send(w: World) -> None:
    """A lesson call kept for its project (received as the relay's report is, decisions/lesson_calls_in_owner_inbox.md):
    a press on it after the lock (any of the three, they share `send_one`) answers locked, sends nothing and leaves the
    call in the inbox."""
    from src.domain.coaching_types.learning.lesson_call import LESSON_CALL_TYPE_ID, lesson_call_payload, payload_hash
    from src.domain.owner_inbox import OwnerInboxState, SendOutcome, item_id_for
    from tests.support.lesson_call_world import NOW, OPENING, turns
    assert w.app.owner_inbox is not None
    service = w.app.owner_inbox.service
    payload = lesson_call_payload(turns("Guten Morgen"), OPENING, NOW, 360.0)
    await service.receive(LESSON_CALL_TYPE_ID, USER, ACCOUNT, "lesson-call-1", payload, NOW, payload_hash(payload))
    item_id = item_id_for(USER, LESSON_CALL_TYPE_ID, "lesson-call-1")
    posts = len(w.slack_posts)

    assert await service.send_one(USER, item_id) is SendOutcome.LOCKED
    assert (await w.app.owner_inbox.store.get(item_id)).state is OwnerInboxState.RECEIVED
    assert len(w.slack_posts) == posts


@probe("cabinet_sessions")
async def _sessions(w: World) -> None:
    """The rest of the lock: every session revoked, and the lock notice, the one post that bypasses channel
    resolution, is the only thing the locked user was ever sent."""
    assert len(await w.app.device_sessions.list_for_user(USER)) == 1
    await w.app.account_lock.lock(USER, InactiveReason.DURESS)
    assert await w.app.device_sessions.list_for_user(USER) == []
    from src.domain.ui_messages import UIMessage
    notice = w.app.localization.get_ui_string(await w.app.language_service.resolve_ui_language(USER),
                                              UIMessage.ACCOUNT_LOCKED_DURESS_NOTICE)
    assert w.slack_posts[w.posts_before_lock:] == [("C-alex", notice)]


def test_every_row_has_a_probe():
    assert list(PROBES) == list(ENTRY_POINTS)


@pytest.mark.slow   # builds and starts the production graph
async def test_a_locked_user_is_refused_at_every_entry_point(prod_graph, monkeypatch):
    world = World(prod_graph, monkeypatch)
    await world.prepare()
    await world.lock()

    failures: Dict[str, str] = {}
    for name in ENTRY_POINTS:   # cabinet_sessions last: it runs the rest of the lock
        try:
            await PROBES[name](world)
        except BaseException as exc:   # noqa: BLE001 - every row is reported, not only the first
            failures[name] = f"{type(exc).__name__}: {exc}"
    assert failures == {}
    assert os.environ.get("K_SERVICE")   # the sealed deploy environment was in force
