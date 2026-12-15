"""The native call app's Google sign-in handoff over the OAuth blueprint (NATIVE_CALL_APP_RFC §5.2): `/auth/native/start`
keeps the app's PKCE challenge in a cookie across the Google round trip, the callback hands the app a one-time code
instead of a session, and `/auth/native/exchange` redeems it for an `app` device session whose tokens come in the body.

The harness of `test_oauth_app_device_sessions.py` (real `AuthenticationService` over `EvalDb` repositories, scripted
Google, the device sessions of `CabinetSessionKit`) plus a real `NativeSignInService` over a `FirestoreEphemeralStore`.
The sheet's cookie jar is the test client's, fed from each response's `Set-Cookie` the way a browser would (the client
does not keep `Secure` cookies over http).
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from quart import Quart
from unittest.mock import MagicMock

from src.adapters.firestore_account_repo import FirestoreAccountRepository
from src.adapters.firestore_ephemeral_store import FirestoreEphemeralStore
from src.adapters.firestore_user_repo import FirestoreUserRepository
from src.adapters.firestore_whitelist_repo import FirestoreWhitelistRepository
from src.domain.auth import OAuthTokens, OAuthUserInfo, TokenClaims
from src.domain.device_session import SessionAuthKind, SessionClient
from src.domain.native_handoff import pkce_s256
from src.ports.auth_port import AuthPort
from src.services.auth_provider_registry import AuthProviderRegistry
from src.services.authentication_service import AuthenticationService
from src.services.native_sign_in_service import NativeSignInService
from src.web.cabinet_auth import ACCESS_COOKIE, REFRESH_COOKIE
from src.web.oauth_app import NATIVE_COOKIE, create_oauth_blueprint
from tests.support.cabinet_session_kit import CabinetSessionKit
from tests.support.firestore_eval import EvalDb, eval_transactions

USERS, ACCOUNTS, WHITELIST, HANDOFF = "users", "accounts", "whitelist", "native_handoff"
ALEX = "alex@example.com"
VERIFIER = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
CHALLENGE = pkce_s256(VERIFIER)
APP_UA = "Lelik/1 (iPhone; iOS 18.1) CFNetwork/1568 Darwin/24.1"


class _Google(AuthPort):
    def get_provider_name(self) -> str:
        return "google"

    def get_authorization_url(self, state: str, redirect_uri: str) -> str:
        return f"https://accounts.example/auth?state={state}"

    async def exchange_code_for_tokens(self, code: str, redirect_uri: str) -> OAuthTokens:
        return OAuthTokens(access_token="tok-test-1", id_token="id-test-1", expires_in=3600)

    async def verify_token(self, id_token: str) -> TokenClaims:
        now = datetime.now(timezone.utc)
        return TokenClaims(sub="sub-alex", iss="https://accounts.google.com", aud="client",
                           exp=now + timedelta(hours=1), iat=now, email=ALEX, email_verified=True)

    async def get_user_info(self, access_token: str) -> OAuthUserInfo:
        return OAuthUserInfo(sub="sub-alex", email=ALEX, email_verified=True, name="Alex")

    async def refresh_access_token(self, refresh_token: str) -> OAuthTokens:
        raise NotImplementedError


def _headers(resp) -> dict:
    """cookie name -> its whole Set-Cookie header (the last one wins)."""
    return {h.split("=", 1)[0]: h for h in resp.headers.get_all("Set-Cookie")}


def _set_cookie_names(resp) -> set:
    return set(_headers(resp))


def _deleted(resp, name: str) -> bool:
    header = _headers(resp).get(name)
    return header is not None and header.startswith(f"{name}=;") and "Max-Age=0" in header


def _cookie(resp, name: str) -> dict:
    """The attributes of one Set-Cookie header, lower-cased names."""
    value, *attrs = [part.strip() for part in _headers(resp)[name].split(";")]
    out = {"value": value.split("=", 1)[1]}
    for attr in attrs:
        key, _, val = attr.partition("=")
        key = key.lower().replace("-", "_")
        out[key] = int(val) if key == "max_age" else (val if val else True)
    return out


class World:
    def __init__(self, with_service: bool = True) -> None:
        self.db = EvalDb()
        env = SimpleNamespace(domain_users_collection=USERS, domain_whitelist_collection=WHITELIST,
                              is_production=False)
        self.accounts = FirestoreAccountRepository(self.db, ACCOUNTS)
        self.users = FirestoreUserRepository(self.db, env, self.accounts)
        registry = AuthProviderRegistry({"google": _Google()}, default_provider_name="google")
        self.auth = AuthenticationService(registry, self.users, self.accounts,
                                          whitelist_repo=FirestoreWhitelistRepository(self.db, env))
        self.kit = CabinetSessionKit()
        self.handoff = NativeSignInService(FirestoreEphemeralStore(self.db, HANDOFF)) if with_service else None
        app = Quart("oauth_native")
        app.register_blueprint(create_oauth_blueprint(
            auth_service=self.auth, cabinet_sessions=self.kit.verifier, device_sessions=self.kit.device_sessions,
            auth_registry=registry, auth_config=SimpleNamespace(oauth_redirect_uri="https://app.example/auth/callback"),
            user_repo=MagicMock(), native_sign_in=self.handoff))
        self.client = app.test_client()
        self._state = None

    async def allow(self, *emails: str) -> None:
        await self.db.collection(WHITELIST).document("config").set({"allowed_emails": list(emails),
                                                                    "allowed_domains": []})

    def take(self, resp) -> None:
        """What a browser does with a response's cookies."""
        for name in _headers(resp):
            if name in (ACCESS_COOKIE, REFRESH_COOKIE):
                continue
            if _deleted(resp, name):
                self.client.delete_cookie("localhost", name)
            else:
                self.client.set_cookie("localhost", name, _cookie(resp, name)["value"])
                if name == "oauth_state":
                    self._state = _cookie(resp, name)["value"]

    async def native_start(self, challenge: str = CHALLENGE):
        resp = await self.client.get(f"/auth/native/start?challenge={challenge}")
        self.take(resp)
        return resp

    async def web_start(self, query: str = ""):
        resp = await self.client.get(f"/auth/login/google{query}")
        self.take(resp)
        return resp

    async def google_back(self):
        resp = await self.client.get(f"/auth/callback?code=c1&state={self._state}")
        self.take(resp)
        return resp

    async def native_code(self) -> str:
        await self.native_start()
        resp = await self.google_back()
        return parse_qs(urlsplit(resp.headers["Location"]).query)["code"][0]

    def user_doc(self) -> dict:
        (user,) = self.db.collection(USERS).docs.values()
        return user


@pytest.fixture(autouse=True)
def _transactions():
    with eval_transactions():
        yield


@pytest.fixture
async def w():
    world = World()
    await world.allow(ALEX)
    return world


async def test_the_start_keeps_the_challenge_in_its_cookie_and_goes_to_google(w):
    resp = await w.native_start()
    assert resp.status_code == 302 and resp.headers["Location"].startswith("https://accounts.example/auth?state=")
    cookie = _cookie(resp, NATIVE_COOKIE)
    assert {k: cookie.get(k) for k in ("value", "path", "max_age", "samesite")} == {
        "value": CHALLENGE, "path": "/", "max_age": 600, "samesite": "Lax"}
    assert cookie["httponly"] is True and cookie["secure"] is True


@pytest.mark.parametrize("query", ["", "?challenge=short", "?challenge=" + "A" * 44])
async def test_a_start_without_a_valid_challenge_is_400_and_sets_nothing(w, query):
    resp = await w.client.get(f"/auth/native/start{query}")
    assert resp.status_code == 400 and _set_cookie_names(resp) == set()


async def test_the_callback_hands_a_code_to_the_app_and_starts_no_session(w):
    await w.native_start()
    resp = await w.google_back()
    target = urlsplit(resp.headers["Location"])
    assert f"{target.scheme}://{target.netloc}{target.path}" == "https://app.example/auth/native/done"
    assert set(parse_qs(target.query)) == {"code"}
    assert ACCESS_COOKIE not in _set_cookie_names(resp) and REFRESH_COOKIE not in _set_cookie_names(resp)
    assert _deleted(resp, NATIVE_COOKIE) and _deleted(resp, "oauth_state")
    assert w.kit.repo.sessions == {}


async def test_a_pending_invite_stays_in_its_cookie(w):
    w.client.set_cookie("localhost", "invite_code", "invite-0001-invented")
    await w.native_start()
    resp = await w.google_back()
    assert not _deleted(resp, "invite_code") and "invite_code" not in _headers(resp)
    target = urlsplit(resp.headers["Location"])
    assert f"{target.scheme}://{target.netloc}{target.path}" == "https://app.example/auth/native/done"


async def test_the_exchange_starts_an_app_session_and_answers_the_tokens(w):
    code = await w.native_code()
    resp = await w.client.post("/auth/native/exchange", json={"code": code, "verifier": VERIFIER},
                               headers={"User-Agent": APP_UA})
    body = await resp.get_json()
    session = w.kit.repo.sessions[body["session_id"]]
    assert resp.status_code == 200 and set(body) == {"access_token", "expires_at", "refresh_secret", "session_id",
                                                     "session_expires_at"}
    assert (session.client, session.auth_kind, session.label) == (SessionClient.APP, SessionAuthKind.GOOGLE,
                                                                  "iPhone — Lelik app")
    assert w.kit.notices.sent == []                                   # an app sign-in is not announced in the chat
    assert _set_cookie_names(resp) == set()


async def test_the_exchange_answer_is_not_stored_and_logs_no_secret(w, caplog):
    caplog.set_level("DEBUG")
    code = await w.native_code()
    resp = await w.client.post("/auth/native/exchange", json={"code": code, "verifier": VERIFIER})
    body = await resp.get_json()
    assert resp.headers["Cache-Control"] == "no-store"
    for secret in (code, VERIFIER, body["access_token"], body["refresh_secret"]):
        assert secret not in caplog.text


@pytest.mark.parametrize("body", [{}, {"code": "c"}, {"code": 1, "verifier": VERIFIER},
                                  {"code": "code-0001-invented", "verifier": VERIFIER}, ["not", "an", "object"]])
async def test_a_malformed_or_unknown_exchange_is_400_and_starts_nothing(w, body):
    resp = await w.client.post("/auth/native/exchange", json=body)
    assert resp.status_code == 400 and await resp.get_json() == {"error": "invalid_grant"}
    assert w.kit.repo.sessions == {}


async def test_a_code_exchanges_once_and_a_wrong_verifier_burns_it(w):
    code = await w.native_code()
    wrong = await w.client.post("/auth/native/exchange", json={"code": code, "verifier": "x" * 43})
    right = await w.client.post("/auth/native/exchange", json={"code": code, "verifier": VERIFIER})
    assert (wrong.status_code, right.status_code) == (400, 400)
    assert w.kit.repo.sessions == {}


@pytest.mark.parametrize("change", ["locked", "off the whitelist"])
async def test_a_user_locked_or_taken_off_the_list_after_the_callback_is_refused_at_the_exchange(w, change):
    code = await w.native_code()
    if change == "locked":
        await w.db.collection(USERS).document(w.user_doc()["user_id"]).update({"is_active": False})
    else:
        await w.allow("someone-else@example.com")
    resp = await w.client.post("/auth/native/exchange", json={"code": code, "verifier": VERIFIER})
    assert resp.status_code == 403 and await resp.get_json() == {"error": "access_denied"}
    assert w.kit.repo.sessions == {}


async def test_an_account_changed_after_the_callback_is_refused_at_the_exchange(w):
    code = await w.native_code()
    user = w.user_doc()
    moved = dict(w.db.collection(ACCOUNTS).docs[user["account_id"]], account_id="acct-moved-invented")
    await w.db.collection(ACCOUNTS).document("acct-moved-invented").set(moved)
    await w.db.collection(USERS).document(user["user_id"]).update({"account_id": "acct-moved-invented"})
    resp = await w.client.post("/auth/native/exchange", json={"code": code, "verifier": VERIFIER})
    assert resp.status_code == 403 and await resp.get_json() == {"error": "access_denied"}
    assert w.kit.repo.sessions == {}


@pytest.mark.parametrize("change", ["locked", "off the whitelist"])
async def test_a_refused_user_gets_the_page_and_no_code(w, change):
    await w.native_start()
    await w.google_back()                       # Alex is registered by the first handoff
    await w.native_start()
    if change == "locked":
        await w.db.collection(USERS).document(w.user_doc()["user_id"]).update({"is_active": False})
    else:
        await w.allow("someone-else@example.com")
    resp = await w.google_back()
    assert resp.status_code == 403 and "Location" not in resp.headers
    assert _deleted(resp, NATIVE_COOKIE) and _deleted(resp, "oauth_state")


async def test_a_web_google_start_after_an_abandoned_native_start_signs_in_the_browser(w):
    await w.native_start()                      # the sheet is closed here
    start = await w.web_start("?next=/cabinet")
    assert _deleted(start, NATIVE_COOKIE)
    resp = await w.google_back()
    assert resp.headers["Location"] == "/cabinet" and ACCESS_COOKIE in _set_cookie_names(resp)


async def test_the_sign_in_page_s_provider_start_also_deletes_the_native_cookie(w):
    await w.native_start()
    resp = await w.client.get("/auth/login?provider=google")
    assert _deleted(resp, NATIVE_COOKIE)


async def test_a_tampered_native_cookie_is_400_and_starts_nothing(w):
    await w.native_start()
    w.client.set_cookie("localhost", NATIVE_COOKIE, "tampered")
    resp = await w.google_back()
    assert resp.status_code == 400 and "Location" not in resp.headers
    assert _deleted(resp, NATIVE_COOKIE) and w.kit.repo.sessions == {}


async def test_without_the_handoff_service_both_native_routes_are_501():
    world = World(with_service=False)
    start = await world.client.get(f"/auth/native/start?challenge={CHALLENGE}")
    exchange = await world.client.post("/auth/native/exchange", json={"code": "c", "verifier": VERIFIER})
    assert (start.status_code, exchange.status_code) == (501, 501)


# ---------------------------------------------------------------- the https callback and Associated Domains

APPLE_APP_ID = "ABCDE12345.com.example.lelikcall"


async def test_the_callback_reached_in_a_browser_burns_the_code_and_shows_the_page(w, caplog):
    caplog.set_level("DEBUG")
    code = await w.native_code()
    resp = await w.client.get(f"/auth/native/done?code={code}")
    page = await resp.get_data(as_text=True)
    assert resp.status_code == 200 and resp.headers["Content-Type"] == "text/html; charset=utf-8"
    assert resp.headers["Cache-Control"] == "no-store" and "Open the Lelik app to finish signing in" in page
    assert code not in page and code not in caplog.text and _set_cookie_names(resp) == set()
    late = await w.client.post("/auth/native/exchange", json={"code": code, "verifier": VERIFIER})
    assert late.status_code == 400 and await late.get_json() == {"error": "invalid_grant"}
    assert w.kit.repo.sessions == {}


@pytest.mark.parametrize("query", ["", "?code=", "?code=code-0001-invented"])
async def test_the_callback_page_without_a_live_code_is_the_same_page(w, query):
    resp = await w.client.get(f"/auth/native/done{query}")
    assert resp.status_code == 200 and "Open the Lelik app" in await resp.get_data(as_text=True)


async def test_a_failing_store_still_answers_the_callback_page(w, monkeypatch, caplog):
    code = await w.native_code()

    async def failing(self, key):
        raise RuntimeError("store unavailable")

    monkeypatch.setattr(FirestoreEphemeralStore, "get_and_delete", failing)
    caplog.set_level("DEBUG")
    resp = await w.client.get(f"/auth/native/done?code={code}")
    page = await resp.get_data(as_text=True)
    assert resp.status_code == 200 and "Open the Lelik app to finish signing in" in page
    assert code not in page and code not in caplog.text
    assert any(r.levelname == "ERROR" and r.exc_info for r in caplog.records)


async def test_without_the_handoff_service_the_callback_page_still_answers():
    resp = await World(with_service=False).client.get("/auth/native/done?code=code-0001-invented")
    assert resp.status_code == 200 and "Open the Lelik app" in await resp.get_data(as_text=True)


async def test_the_association_file_names_the_app_for_web_credentials(w, monkeypatch):
    monkeypatch.setenv("NATIVE_APP_APPLE_ID", APPLE_APP_ID)
    resp = await w.client.get("/.well-known/apple-app-site-association")
    assert resp.status_code == 200 and resp.headers["Content-Type"] == "application/json"
    assert await resp.get_json() == {"webcredentials": {"apps": [APPLE_APP_ID]}}
    assert "Location" not in resp.headers and _set_cookie_names(resp) == set()


@pytest.mark.parametrize("value", [None, "", "  ", "com.example.lelikcall", "abcde12345.com.example.lelikcall",
                                   "ABCDE1234.com.example.lelikcall", "ABCDE12345.lelikcall",
                                   "ABCDE12345.com.example.lelik call"])
async def test_without_a_valid_app_id_the_association_file_is_404(w, monkeypatch, value):
    if value is None:
        monkeypatch.delenv("NATIVE_APP_APPLE_ID", raising=False)
    else:
        monkeypatch.setenv("NATIVE_APP_APPLE_ID", value)
    resp = await w.client.get("/.well-known/apple-app-site-association")
    assert resp.status_code == 404


@pytest.mark.parametrize("padding", [20 * 1024, 200 * 1024])
async def test_an_oversized_exchange_body_is_413_and_makes_no_session(w, padding):
    before = set(w.kit.repo.sessions)
    resp = await w.client.post("/auth/native/exchange", json={"code": "c", "verifier": VERIFIER, "pad": "x" * padding})
    assert resp.status_code == 413 and (await resp.get_json()) == {"error": "too_large"}
    assert set(w.kit.repo.sessions) == before
