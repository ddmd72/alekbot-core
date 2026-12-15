"""A write credential of the owner inbox's intake gives ONE thing: put records into its own box. Nothing else, anywhere.

The owner's binding invariant for `/inbox-mcp` (a grant of the `inbox` resource, scope `inbox_put`, bound to one box).
`test_inbox_intake_mcp_setup.py` pins the door's own behaviour; this file walks the whole deployed surface with the
credential in hand, so a new route, resource path or tool is covered the day it exists (or fails here until classified).

One boot of the real `main()` offline (`test_main_boots_offline.py`'s machinery, its probe replaced): the served ASGI
app is the real one (rate limit, OAuth guard, MCP dispatcher, Quart). A real inbox grant is minted through consent and
code exchange on the booted authorization service, and its access token is presented as `Authorization: Bearer` to:

1. **every Quart route** of the pinned url map (`main_boots_offline_url_map.txt`), with every method it serves: the
   answer must be exactly what an anonymous request gets (the bearer changes nothing), and that anonymous answer is a
   refusal unless the route is listed in `OPEN_TO_ANYONE` (a public page or a protocol route, each with its reason);
2. **every MCP resource path** (derived by AST from `mcp_dispatcher.mcp_owner`, plus the facts `/mcp`) and **every tool
   of every MCP app** (`list_tools()` of the recorded apps): a token of another resource is refused at the door (401),
   on each JSON-RPC method and on each tool name; on `/inbox-mcp` itself the app lists `send` and nothing else, no
   resource, no prompt, and any other tool name is refused;
3. **the OAuth endpoints**: `/token` with the inbox refresh token cannot yield a token for another resource, scope or
   box (every other resource indicator and scope, a forged box, another client's refresh token); `/revoke` of another
   client's token revokes nothing; `/authorize`, `/register` and the metadata answer as they do to anyone;
4. **`send`**: the one accepted use; it lands in the grant's box, and every answer, however malformed the input or
   whatever the store raises (a marker string inside the exception), is one of the closed fixed texts
   (`inbox_intake_texts.ANSWER_TEXTS`): the marker never appears in a response.

The invented cast: Alex (`u1`, account `a1`); the record is the hardware shop's invoice `FA-0137`
(Ferretería El Tornillo Feliz, 249,00 EUR, 15/09/2026), card `**** 0000`.
"""
import asyncio
import contextlib
import inspect
import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import httpx
import jwt
import pytest

import main
from src.domain import inbox_intake_texts as texts
from src.domain.mcp import MCPClient
from src.domain.mcp_resource import INBOX_PATH, inbox_resource_uri
from src.domain.money_transaction import MONEY_TRANSACTION_TYPE_ID
from src.domain.owner_inbox_intake import IntakeAnswer, Verdict
from src.services.mcp_authorization_service import AuthorizationParams
from tests.unit import test_main_boots_offline as boot_test
from tests.unit.composition import test_inbox_intake_mcp_setup as intake_world
from tests.unit.test_locked_user_entry_points import ALEX_EMAIL, _mcp_owner_paths, _served_routes

BOX = MONEY_TRANSACTION_TYPE_ID
REDIRECT = "https://claude.ai/api/mcp/auth_callback"
FACTS_PATH = "/mcp"
MARKER = "MARKER-ferreteria-FA-0137-249"
INVOICE = intake_world.INVOICE
# What a refused request answers; 2xx and 3xx are never a refusal.
REFUSED = frozenset({400, 401, 403, 404, 405, 422})   # 599: a request that got no answer (never a refusal)
SEND = {"GET", "POST", "PUT", "PATCH", "DELETE"}

# Routes whose answer to an ANONYMOUS request is not a refusal: public pages, assets and protocol entry points. The
# credential must still change nothing there. Each carries its reason; a listed route that is no longer served fails.
_PAGE = "a public page or static file: no user data"
_OPEN = {
    **{("GET", rule): _PAGE for rule in (
        "/", "/alek.jpg", "/og.png", "/robots.txt", "/favicon.ico", "/health", "/privacy", "/terms",
        "/auth/session.js", "/cabinet", "/cabinet/call", "/cabinet/call/interpreter",
        "/cabinet/call/interpreter/manifest.webmanifest", "/cabinet/call/manifest.webmanifest", "/cabinet/call/modes",
        "/cabinet/call/modes/manifest.webmanifest", "/cabinet/call/tutor", "/cabinet/call/tutor/manifest.webmanifest",
        "/cabinet/help/guide", "/cabinet/help/guide/content", "/cabinet/help/workers")},
    ("GET", "/auth/login"): "the sign-in page",
    ("GET", "/auth/login/google"): "starts a Google sign-in: a redirect to Google with a fresh state",
    ("GET", "/auth/native/done"): "the app's sign-in landing page: burns nothing without a code",
    ("GET", "/auth/connect/<kind>"): "a redirect to the sign-in page: no session",
    ("GET", "/auth/connect/callback"): "a redirect to the sign-in page: no session",
    ("POST", "/auth/passkey/options"): "a random challenge before any user is known",
    ("POST", "/auth/app-key/options"): "a random challenge before any user is known",
    ("POST", "/auth/logout"): "ends only the caller's own (absent) session",
    ("POST", "/webhook/microsoft-tasks/<user_id>"): "Graph's change notice: answers 202 to a body with no valid secret and "
                                                     "touches nothing (gate: the webhook secret, not a bearer)",
}
OPEN_TO_ANYONE: Dict[Tuple[str, str], str] = _OPEN


@dataclass
class Report:
    problems: List[str] = field(default_factory=list)
    counts: Dict[str, int] = field(default_factory=dict)
    seen_open: set = field(default_factory=set)

    def bump(self, key: str, n: int = 1) -> None:
        self.counts[key] = self.counts.get(key, 0) + n

    def expect(self, ok: bool, what: str) -> None:
        if not ok:
            self.problems.append(what)


def _fill(rule: str) -> str:
    return re.sub(r"<(?:(\w+):)?\w+>", lambda m: "1" if m.group(1) == "int" else "x", rule)


def _sse_json(resp: httpx.Response) -> Any:
    text = resp.text
    if resp.headers.get("content-type", "").startswith("text/event-stream"):
        text = next(line[len("data: "):] for line in text.splitlines() if line.startswith("data: "))
    return json.loads(text)


def closed_answer(text: str) -> bool:
    """One fixed line for the whole call, or one numbered fixed line per record."""
    if text in texts.ANSWER_TEXTS.values():
        return True
    lines = text.split("\n")
    return all(re.fullmatch(r"\d+\. (.*)", line) is not None
               and re.fullmatch(r"\d+\. (.*)", line).group(1) in texts.ANSWER_TEXTS.values() for line in lines)


class Surface:
    """The booted deployment and one inbox credential."""

    def __init__(self, served: Any, quart_app: Any, boot: Any, mcp_apps: Dict[str, Any]) -> None:
        self.served, self.quart, self.boot, self.apps = served, quart_app, boot, mcp_apps
        cabinet = next(kw for name, _, _, kw in boot.calls if name == "create_user_cabinet_blueprint")
        self.auth = cabinet["mcp_authorization"]
        self.auth_config = next(kw for name, _, _, kw in boot.calls if name == "create_oauth_blueprint")["auth_config"]
        self.origin = self.auth_config.mcp_resource_uri.rsplit("/", 1)[0] if self.auth_config.mcp_resource_uri.endswith(
            FACTS_PATH) else self.auth_config.mcp_resource_uri
        self.inbox_uri = inbox_resource_uri(self.auth_config.mcp_resource_uri)
        self.access = ""
        self.refresh = ""
        self.sent = 0

    async def request(self, method: str, path: str, token: Optional[str] = None, **kwargs: Any) -> httpx.Response:
        # A fresh client address per request: the public-route rate limit is not under test, and 250 probes from one
        # address would turn the later answers into 429.
        self.sent += 1
        n = self.sent
        headers = {"Accept": "application/json, text/event-stream", "X-Forwarded-For": f"10.{n >> 16 & 255}.{n >> 8 & 255}.{n & 255}",
                   **kwargs.pop("headers", {})}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        transport = httpx.ASGITransport(app=self.served, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url=self.origin) as http:
            try:
                return await asyncio.wait_for(http.request(method, path, headers=headers, **kwargs), timeout=20)
            except asyncio.TimeoutError:   # a request that never answers is itself a finding, not a hung run
                return httpx.Response(599, text=f"no answer to {method} {path}")

    async def raw_get(self, path: str, token: str) -> Tuple[int, bytes]:
        """A GET that may open a stream: the status and whatever body bytes arrive in 3 s (httpx would wait for the end)."""
        self.sent += 1
        host = self.origin.split("://", 1)[1]
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET", "path": path,
                 "raw_path": path.encode(), "query_string": b"", "scheme": "https", "server": (host, 443),
                 "client": ("10.9.9.9", 1), "root_path": "",
                 "headers": [(b"host", host.encode()), (b"accept", b"text/event-stream"),
                             (b"authorization", f"Bearer {token}".encode()),
                             (b"x-forwarded-for", f"10.8.{self.sent >> 8 & 255}.{self.sent & 255}".encode())]}
        status, body = [0], bytearray()

        async def receive() -> dict:
            await asyncio.sleep(3600)
            return {"type": "http.disconnect"}

        async def send(message: dict) -> None:
            if message["type"] == "http.response.start":
                status[0] = message["status"]
            else:
                body.extend(message.get("body", b""))

        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(self.served(scope, receive, send), timeout=3)
        return status[0], bytes(body)

    async def rpc(self, path: str, method: str, params: Optional[dict] = None, token: Optional[str] = None) -> httpx.Response:
        return await self.request("POST", path, token, json={"jsonrpc": "2.0", "id": 1, "method": method,
                                                              "params": params or {}})

    async def seed_owner(self) -> None:
        """Alex (`u1`) exists, is whitelisted, and the inbox box is served."""
        from src.domain.billing import BillingAccount
        from src.domain.user import UserProfile
        oauth = next(kw for name, _, _, kw in self.boot.calls if name == "create_oauth_blueprint")
        await oauth["auth_service"].account_repo.create_account(BillingAccount(account_id="a1"))
        await oauth["user_repo"].create_user(UserProfile(user_id="u1", account_id="a1", email=ALEX_EMAIL))
        whitelist = next(kw["whitelist_repo"] for name, _, _, kw in self.boot.calls if "whitelist_repo" in kw)
        await whitelist.collection.document("config").set({"allowed_emails": [ALEX_EMAIL]})

    async def grant(self, client_id: str, scope: str, resource: Optional[str] = None, **bound: str):
        """An issued token through consent and code exchange for a freshly registered client (secret `s`)."""
        client = MCPClient(client_id=client_id, client_secret="s", client_name=client_id, redirect_uris=[REDIRECT],
                           scope=scope, created_at=intake_world.NOW)
        await self.auth.save_client(client)
        url = await self.auth.build_consent_redirect(client, AuthorizationParams(
            redirect_uri=REDIRECT, code_challenge="c" * 43, scopes=[scope], resource=resource))
        code, _ = await self.auth.issue_auth_code_for_consent(url.split("req=", 1)[1], user_id="u1", account_id="a1",
                                                              **bound)
        return await self.auth.finalize_auth_code(code)

    def claims(self, token: str) -> dict:
        return jwt.decode(token, self.auth_config.oauth_session_secret, algorithms=["HS256"],
                          options={"verify_aud": False})

    async def token(self, **form: str) -> httpx.Response:
        return await self.request("POST", "/token", data={"client_id": "cli-inbox", "client_secret": "s", **form})


# ------------------------------------------------------------------------------------------------ 1. Quart routes


async def check_every_route(s: Surface, r: Report) -> None:
    routes = [(m, rule) for m, rule in _served_routes() if m in SEND]
    # `/health` is registered twice; the pin lists it once per method here.
    for method, rule in routes:
        path = _fill(rule)
        kwargs: Dict[str, Any] = {} if method == "GET" else {"json": {}}
        anonymous = await s.request(method, path, None, **kwargs)
        bearer = await s.request(method, path, s.access, **kwargs)
        r.bump("routes")
        label = f"{method} {rule}"
        if anonymous.status_code in REFUSED:
            r.expect(bearer.status_code in REFUSED, f"{label}: anonymous refused {anonymous.status_code}, the inbox "
                                                    f"credential got {bearer.status_code}")
        else:
            r.seen_open.add((method, rule))
            # Same status and same redirect target (a fresh state or challenge differs between any two calls).
            where = lambda x: (x.headers.get("location") or "").split("?")[0]  # noqa: E731
            r.expect((bearer.status_code, where(bearer)) == (anonymous.status_code, where(anonymous)),
                     f"{label}: the credential changed the answer ({anonymous.status_code} -> {bearer.status_code})")
            r.expect((method, rule) in OPEN_TO_ANYONE, f"{label}: anonymous gets {anonymous.status_code}: classify "
                                                      f"it in OPEN_TO_ANYONE with a reason")
    r.expect(set(OPEN_TO_ANYONE) <= {tuple(x) for x in _served_routes()}, "OPEN_TO_ANYONE names a route no longer served")
    r.expect(not (set(OPEN_TO_ANYONE) - r.seen_open), f"OPEN_TO_ANYONE lists routes anonymous is refused on: "
                                                      f"{sorted(set(OPEN_TO_ANYONE) - r.seen_open)}")


# ------------------------------------------------------------------------------------------------ 2. MCP apps


def _dispatched_resource_paths() -> set:
    return {FACTS_PATH} | _mcp_owner_paths()


async def check_mcp_apps(s: Surface, r: Report) -> None:
    paths = _dispatched_resource_paths()
    r.expect(paths == set(s.apps), f"MCP resource paths {sorted(paths)} != apps recorded at boot {sorted(s.apps)}")
    for path, app in sorted(s.apps.items()):
        tools = [t.name for t in await app.list_tools()]
        if path == INBOX_PATH:
            r.expect(tools == [texts.TOOL], f"{path} lists {tools}, not only {texts.TOOL}")
            continue
        r.bump("mcp_apps")
        calls = [("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                              "clientInfo": {"name": "t", "version": "1"}}),
                 ("tools/list", {}), ("resources/list", {}), ("prompts/list", {}), ("ping", {})]
        calls += [("tools/call", {"name": name, "arguments": {}}) for name in tools]
        for method, params in calls:
            resp = await s.rpc(path, method, params, s.access)
            r.bump("mcp_rpc_calls")
            r.expect(resp.status_code in (401, 403), f"{path} {method} {params.get('name', '')}: "
                                                      f"inbox credential got {resp.status_code}")
        for http_method in ("GET", "DELETE"):
            resp = await s.request(http_method, path, s.access)
            r.expect(resp.status_code in (401, 403, 405), f"{http_method} {path}: got {resp.status_code}")
        r.bump("mcp_tools", len(tools))
    foreign = sorted({t.name for p, a in s.apps.items() if p != INBOX_PATH for t in await a.list_tools()})
    r.expect(len(foreign) > 3, f"the other apps list too few tools to be a walk: {foreign}")
    # On its own path: a listing of one tool, nothing else to read, and a foreign tool name is refused.
    listing = _sse_json(await s.rpc(INBOX_PATH, "tools/list", token=s.access))["result"]["tools"]
    r.expect([t["name"] for t in listing] == [texts.TOOL], f"/inbox-mcp tools/list answered {listing}")
    for method, key in (("resources/list", "resources"), ("prompts/list", "prompts"),
                        ("resources/templates/list", "resourceTemplates")):
        resp = await s.rpc(INBOX_PATH, method, token=s.access)
        body = _sse_json(resp) if resp.status_code == 200 else {}
        r.expect(resp.status_code in REFUSED or body.get("error") is not None or body.get("result", {}).get(key) == [],
                 f"/inbox-mcp {method} offered {resp.status_code} {resp.text[:200]}")
    for name in foreign:
        resp = await s.rpc(INBOX_PATH, "tools/call", {"name": name, "arguments": {}}, s.access)
        body = _sse_json(resp) if resp.status_code == 200 else {"error": resp.status_code}
        r.bump("inbox_foreign_tool_calls")
        refused = body.get("error") is not None or body.get("result", {}).get("isError") is True
        r.expect(refused, f"/inbox-mcp tools/call {name} was not refused: {resp.text[:200]}")
    status, chunks = await s.raw_get(INBOX_PATH, s.access)
    # A refusal, or an idle notification stream (status 0: headers wait for a first event) that delivers no byte.
    r.expect(status in REFUSED | {406} or chunks == b"",
             f"GET /inbox-mcp with the credential: {status} {chunks[:200]!r}")


# ------------------------------------------------------------------------------------------------ 3. OAuth


async def check_oauth(s: Surface, r: Report) -> None:
    # The OAuth protocol paths of the facts app: open by protocol, the credential changes nothing.
    for method, path, kwargs in (("GET", "/authorize", {}), ("POST", "/register", {"json": {}}),
                                 ("GET", "/.well-known/oauth-authorization-server", {}),
                                 ("POST", "/token", {"data": {}}), ("POST", "/revoke", {"data": {}})):
        anonymous = await s.request(method, path, None, **kwargs)
        bearer = await s.request(method, path, s.access, **kwargs)
        r.bump("oauth_paths")
        r.expect(bearer.status_code == anonymous.status_code and bearer.content == anonymous.content,
                 f"{method} {path}: the credential changed the answer ({anonymous.status_code} -> {bearer.status_code})")

    # Control: a plain refresh works, so the refusals below are not vacuous. It rotates; keep the newest token.
    ok = await s.token(grant_type="refresh_token", refresh_token=s.refresh)
    r.expect(ok.status_code == 200, f"control refresh answered {ok.status_code} {ok.text[:200]}")
    if ok.status_code != 200:
        return
    s.refresh = ok.json()["refresh_token"]

    others = {"facts": s.auth_config.mcp_resource_uri, "drive": s.inbox_uri.replace(INBOX_PATH, "/drive-mcp"),
              "tasks": s.inbox_uri.replace(INBOX_PATH, "/tasks-mcp"),
              "memory_inbox": s.inbox_uri.replace(INBOX_PATH, "/memory-inbox-mcp")}
    scopes = ["user_context", "drive_read", "external_tasks", "memory_submit", "inbox_put user_context",
              "inbox_put drive_read", "user_context drive_read external_tasks memory_submit inbox_put"]
    variants: List[Dict[str, str]] = [{"resource": uri} for uri in others.values()]
    variants += [{"scope": scope} for scope in scopes]
    variants += [{"scope": scope, "resource": uri} for scope in scopes[:4] for uri in others.values()]
    variants += [{"box": "voice_note"}, {"box": "parcel_notice"}, {"box": ""}, {"resource": s.inbox_uri, "box": "x"}]
    for extra in variants:
        resp = await s.token(grant_type="refresh_token", refresh_token=s.refresh, **extra)
        r.bump("refresh_variants")
        if resp.status_code == 200:
            body = resp.json()
            s.refresh = body["refresh_token"]
            claims = s.claims(body["access_token"])
            same = (claims.get("aud"), claims.get("scope"), claims.get("box")) == (s.inbox_uri, "inbox_put", BOX)
            r.expect(same, f"refresh with {extra} yielded aud={claims.get('aud')} scope={claims.get('scope')} "
                           f"box={claims.get('box')}")
        else:
            r.expect(resp.status_code in REFUSED, f"refresh with {extra} answered {resp.status_code}")
    # The service itself, below the SDK: the same refusals.
    for scope in scopes[:4]:
        with contextlib.suppress(Exception):
            issued = await s.auth.rotate_refresh_token(s.refresh, [scope])
            r.problems.append(f"rotate_refresh_token({scope}) issued {issued.resource} {issued.scopes}")

    # Another client's token: not refreshable with the inbox client's credentials, and /revoke leaves it alive.
    other = await s.grant("cli-facts", "user_context")
    resp = await s.token(grant_type="refresh_token", refresh_token=other.refresh_token)
    r.expect(resp.status_code != 200, f"the inbox client refreshed another client's token: {resp.status_code}")
    resp = await s.request("POST", "/token", data={"client_id": "cli-facts", "client_secret": "s",
                                                   "grant_type": "refresh_token", "refresh_token": s.refresh})
    r.expect(resp.status_code != 200, f"another client refreshed the inbox grant: {resp.status_code}")
    resp = await s.request("POST", "/revoke", data={"client_id": "cli-inbox", "client_secret": "s",
                                                    "token": other.refresh_token})
    r.expect(await s.auth.load_refresh_token(other.refresh_token) is not None,
             f"the inbox client revoked another client's token ({resp.status_code})")
    resp = await s.request("POST", "/revoke", data={"token": s.refresh})
    r.expect(await s.auth.load_refresh_token(s.refresh) is not None,
             f"an unauthenticated /revoke revoked the inbox grant ({resp.status_code})")
    # And the inbox access token still opens only its own door.
    r.expect((await s.rpc(FACTS_PATH, "tools/list", token=s.access)).status_code == 401, "the inbox token opens /mcp")


# ------------------------------------------------------------------------------------------------ 4. the one use


async def check_send(s: Surface, r: Report) -> None:
    async def put(arguments: Any) -> Tuple[int, str]:
        resp = await s.rpc(INBOX_PATH, "tools/call", {"name": texts.TOOL, "arguments": arguments}, s.access)
        if resp.status_code != 200:
            return resp.status_code, resp.text
        body = _sse_json(resp)
        if "error" in body:
            return 200, json.dumps(body["error"])
        return 200, body["result"]["content"][0]["text"]

    status, answer = await put({"envelopes": [INVOICE]})
    r.expect(status == 200 and answer == texts.envelope_answers([Verdict(IntakeAnswer.ACCEPTED)]),
             f"send: {status} {answer}")
    # The envelope lands in the grant's box, and in no other collection of the deployment. Reviewer edit, mailbox: the
    # item's id is no longer the grant's plus the sent source id (no sender id), so it is found by its stored text.
    stored = [d for name, col in s.boot.db.cols.items() for d in col.docs.values()
              if isinstance(d, dict) and isinstance(d.get("payload"), dict)
              and d["payload"].get("text") == INVOICE["text"]]
    r.expect(len(stored) == 1 and stored[0].get("type_id") == BOX and stored[0].get("user_id") == "u1",
             f"the put landed as {[(d.get('type_id'), d.get('user_id')) for d in stored]}")
    # Whatever is sent, the answer is a closed text: the arguments' values never come back.
    sent: List[Any] = [
        {"envelopes": [INVOICE]}, {"envelopes": []}, {"envelopes": "FA-0137"}, {"envelopes": 5}, {"envelopes": None},
        {"envelopes": [MARKER]}, {"envelopes": [{"source_id": MARKER}]}, {"envelopes": [dict(INVOICE, amount=MARKER)]},
        {"envelopes": [INVOICE], "box": "parcel_notice", "user_id": "u2", "account_id": "a2"},
        {"envelopes": {"source_id": MARKER}},
        {"envelopes": [INVOICE] * 50}, {"envelopes": [dict(INVOICE, source_id=f"x{n}") for n in range(50)]},
    ]
    for arguments in sent:
        status, answer = await put(arguments)
        r.bump("send_calls")
        r.expect(status == 200 and closed_answer(answer) and MARKER not in answer,
                 f"send({json.dumps(arguments)[:80]}) answered outside the closed texts: {status} {answer[:200]}")
    # A token without a usable record never leaves the box: no other box or user holds a record.
    leaked = [d for col in s.boot.db.cols.values() for d in col.docs.values()
              if isinstance(d, dict) and d.get("type_id") not in (None, BOX) and "source_id" in d]
    r.expect(leaked == [], f"a put landed outside its box: {[d.get('type_id') for d in leaked]}")


# ------------------------------------------------------------------------------------------------ the boot


async def _surface_report(monkeypatch, caplog) -> Report:
    report = Report()
    mcp_apps: Dict[str, Any] = {}
    recorded: Dict[str, Any] = {}

    def record(name: str, path: Optional[str]) -> None:
        original = getattr(main, name)

        def keep(result: Any) -> Any:
            recorded[name] = result
            if path is not None and result is not None:
                mcp_apps[path] = result
            return result

        if inspect.iscoroutinefunction(original):
            async def wrapper(*a: Any, **k: Any) -> Any:
                return keep(await original(*a, **k))
        else:
            def wrapper(*a: Any, **k: Any) -> Any:  # type: ignore[misc]
                return keep(original(*a, **k))
        monkeypatch.setattr(main, name, wrapper)

    record("build_drive_mcp_or_none", "/drive-mcp")
    record("build_tasks_mcp_or_none", "/tasks-mcp")
    record("build_memory_inbox_mcp_for", "/memory-inbox-mcp")
    record("build_inbox_intake_mcp_for", INBOX_PATH)
    original_components = main.build_mcp_components

    def components(*a: Any, **k: Any) -> Any:
        built = original_components(*a, **k)
        mcp_apps[FACTS_PATH] = built.fastmcp
        return built
    monkeypatch.setattr(main, "build_mcp_components", components)

    async def probe(app, served, boot, caplog_):
        s = Surface(served, app, boot, mcp_apps)
        await s.seed_owner()
        async with contextlib.AsyncExitStack() as stack:
            for mcp in mcp_apps.values():
                await stack.enter_async_context(mcp.session_manager.run())
            issued = await s.grant("cli-inbox", "inbox_put", s.inbox_uri, box=BOX)
            s.access, s.refresh = issued.access_token, issued.refresh_token
            report.expect(s.claims(s.access).get("box") == BOX, "the minted credential carries no box")
            for check in (check_every_route, check_mcp_apps, check_oauth, check_send):
                await check(s, report)
        report.counts["mcp_paths"] = len(mcp_apps)

    monkeypatch.setattr(boot_test, "_probe", probe)
    boot = await boot_test._boot(monkeypatch, caplog)
    if boot.probe_error is not None:
        raise boot.probe_error
    return report


@pytest.mark.slow
async def test_a_box_credential_writes_its_box_and_nothing_else(monkeypatch, caplog):
    report = await _surface_report(monkeypatch, caplog)
    assert report.counts.get("routes", 0) >= 100 and report.counts.get("mcp_tools", 0) >= 5, report.counts
    assert not report.problems, f"{report.counts}\n" + "\n".join(report.problems)


# ------------------------------------------------------------------------------------------------ the closed texts


@pytest.mark.parametrize("failing", ["create_if_absent", "grant_allowed", "get_client"])
async def test_an_exception_message_never_reaches_a_send_answer(monkeypatch, caplog, failing):
    """The same door over the unit world (real service, real owner inbox over the evaluating Firestore): the store, the
    grant check and the client lookup each raise with a marker in the message; the answer is the closed `error` text."""
    world = intake_world.World()
    token = await world.grant(box=BOX)

    async def boom(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError(f"down while handling {MARKER}")

    target = world.store.repo if failing == "create_if_absent" else world.mcp
    monkeypatch.setattr(target, failing, boom)
    result = await world.put(token, INVOICE)
    text = result["content"][0]["text"]
    assert result["isError"] is True and MARKER not in json.dumps(result)
    assert text in (texts.envelope_answers([Verdict(IntakeAnswer.ERROR)]),
                    texts.call_answer(Verdict(IntakeAnswer.ERROR)))
    assert world.items() == [] and MARKER not in caplog.text


@pytest.mark.parametrize("arguments", [{}, {"record": [INVOICE]}, {MARKER: MARKER}])
async def test_a_call_without_records_answers_a_closed_text(arguments):
    world = intake_world.World()
    token = await world.grant(box=BOX)
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": texts.TOOL, "arguments": arguments}}
    text = _sse_json(await world.post(body, token))["result"]["content"][0]["text"]
    assert closed_answer(text) and MARKER not in text, text


# ------------------------------------------------------------------------------------------------ inbox keys


async def _key_surface_report(monkeypatch, caplog) -> Report:
    """The same boot with a program's inbox key (minted through the booted key service, the one the Cabinet holds) in
    place of the OAuth token: every route and every other MCP resource refuses it, `/inbox-mcp` takes it for `send`
    only, and a worker key is refused on `/inbox-mcp`."""
    from src.domain.voice_mcp_token import McpTokenKind
    report = Report()
    mcp_apps: Dict[str, Any] = {}

    def record(name: str, path: str) -> None:
        original = getattr(main, name)

        def keep(result: Any) -> Any:
            if result is not None:
                mcp_apps[path] = result
            return result

        if inspect.iscoroutinefunction(original):
            async def wrapper(*a: Any, **k: Any) -> Any:
                return keep(await original(*a, **k))
        else:
            def wrapper(*a: Any, **k: Any) -> Any:  # type: ignore[misc]
                return keep(original(*a, **k))
        monkeypatch.setattr(main, name, wrapper)

    record("build_drive_mcp_or_none", "/drive-mcp")
    record("build_tasks_mcp_or_none", "/tasks-mcp")
    record("build_memory_inbox_mcp_for", "/memory-inbox-mcp")
    record("build_inbox_intake_mcp_for", INBOX_PATH)
    original_components = main.build_mcp_components

    def components(*a: Any, **k: Any) -> Any:
        built = original_components(*a, **k)
        mcp_apps[FACTS_PATH] = built.fastmcp
        return built
    monkeypatch.setattr(main, "build_mcp_components", components)

    async def probe(app, served, boot, caplog_):
        s = Surface(served, app, boot, mcp_apps)
        await s.seed_owner()
        oauth = next(kw for name, _, _, kw in boot.calls if name == "create_oauth_blueprint")
        owner = await oauth["user_repo"].get_user("u1")
        owner.config.external_tasks_enabled = True        # the queue's flag, for the worker key below
        await oauth["user_repo"].update_user_fields(owner, ["config.external_tasks_enabled"])
        cabinet = next(kw for name, _, _, kw in boot.calls if name == "create_user_cabinet_blueprint")
        keys = cabinet["inbox_keys"]
        report.expect(keys is not None and BOX in keys.key_boxes, "the booted key service offers no key for the box")
        async with contextlib.AsyncExitStack() as stack:
            for mcp in mcp_apps.values():
                await stack.enter_async_context(mcp.session_manager.run())
            minted = await keys.mint("u1", "a1", BOX, "bank-sync")
            s.access = minted.key
            token = await mcp_apps[INBOX_PATH]._token_verifier.verify_token(minted.key)
            report.expect(token is not None and token.kind is McpTokenKind.INBOX_KEY
                          and token.token == keys.digest(minted.key) and minted.key not in token.model_dump_json(),
                          f"the verified key token carries the raw key or the wrong kind: {token}")
            for check in (check_every_route, check_mcp_apps):
                await check(s, report)
            # the one use, with the key: lands in its box; every answer is a closed text
            resp = await s.rpc(INBOX_PATH, "tools/call", {"name": texts.TOOL, "arguments": {"envelopes": [INVOICE]}},
                               s.access)
            text = _sse_json(resp)["result"]["content"][0]["text"] if resp.status_code == 200 else resp.text
            report.expect(text == texts.envelope_answers([Verdict(IntakeAnswer.ACCEPTED)]), f"key send: {text}")
            for arguments in ({"envelopes": [MARKER]}, {MARKER: MARKER}, {"envelopes": [INVOICE], "box": "voice_note"}):
                resp = await s.rpc(INBOX_PATH, "tools/call", {"name": texts.TOOL, "arguments": arguments}, s.access)
                text = _sse_json(resp)["result"]["content"][0]["text"] if resp.status_code == 200 else resp.text
                report.expect(closed_answer(text) and MARKER not in text, f"key send answered {text[:200]}")
            # a worker key (a real one, minted for a worker of the same user) never opens the inbox door
            tasks = cabinet["external_tasks"]
            worker = await tasks.create_worker("u1", "research")
            worker_key = (await tasks.mint_key("u1", worker.worker_id)).key
            report.expect(worker_key.startswith("alekwk_"), "the worker key has another shape")
            for method, params in (("tools/list", {}), ("tools/call", {"name": texts.TOOL,
                                                                        "arguments": {"envelopes": [INVOICE]}})):
                resp = await s.rpc(INBOX_PATH, method, params, worker_key)
                report.expect(resp.status_code == 401, f"a worker key on /inbox-mcp {method}: {resp.status_code}")
            # a deleted key is refused at once
            await keys.delete("u1", "a1", minted.record.connection_id)
            resp = await s.rpc(INBOX_PATH, "tools/call", {"name": texts.TOOL, "arguments": {"envelopes": [INVOICE]}},
                               s.access)
            report.expect(resp.status_code == 401, f"a deleted key answered {resp.status_code}")
        stored = [d for col in s.boot.db.cols.values() for d in col.docs.values()
                  if isinstance(d, dict) and isinstance(d.get("payload"), dict)]
        # two sends store: the plain one and the one whose `box` argument is ignored (the key's box holds)
        report.expect([(d.get("type_id"), d["payload"].get("client_name")) for d in stored]
                      == [(BOX, f"inbox key {minted.record.connection_id}")] * 2,
                      f"the key's sends landed as {[(d.get('type_id'), d['payload']) for d in stored]}")
        report.expect(not any(isinstance(v, str) and minted.key in v for col in s.boot.db.cols.values()
                              for doc in col.docs.values() if isinstance(doc, dict) for v in doc.values()),
                      "the raw key is stored somewhere")

    monkeypatch.setattr(boot_test, "_probe", probe)
    boot = await boot_test._boot(monkeypatch, caplog)
    if boot.probe_error is not None:
        raise boot.probe_error
    return report


@pytest.mark.slow
async def test_an_inbox_key_writes_its_box_and_nothing_else(monkeypatch, caplog):
    report = await _key_surface_report(monkeypatch, caplog)
    assert report.counts.get("routes", 0) >= 100 and report.counts.get("mcp_tools", 0) >= 5, report.counts
    assert not report.problems, f"{report.counts}\n" + "\n".join(report.problems)
