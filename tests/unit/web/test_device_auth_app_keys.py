"""The app key over HTTP (NATIVE_CALL_APP_RFC §5.3): registering the Face ID key from an app session, the call-start
step-up, and signing in with it, beside the passkey routes of `device_auth_app.py`.

The harness of `test_device_auth_passkeys.py` (the real `AuthenticationService` over the evaluating Firestore fake, the
device sessions of `CabinetSessionKit`, the real `PasskeyService` with its challenges in the real `FirestoreEphemeralStore`,
the deployed oauth, devices and web-call blueprints) with the real `AppKeySignerVerifier` added, answered by an
`AppKeyDevice` (a P-256 key made at test time). A first sign-in is always a Google one; the app session is then started
for the same user with `client=APP`, as the native exchange will."""
import base64
import logging
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from quart import Quart

from src.adapters.app_key_signer_verifier import AppKeySignerVerifier
from src.adapters.firestore_account_repo import FirestoreAccountRepository
from src.adapters.firestore_ephemeral_store import FirestoreEphemeralStore
from src.adapters.firestore_user_repo import FirestoreUserRepository
from src.adapters.firestore_whitelist_repo import FirestoreWhitelistRepository
from src.adapters.webauthn_signer_verifier import WebAuthnSignerVerifier
from src.composition.connector_registry import ConnectorRegistry
from src.domain.device_session import SessionAuthKind, SessionClient, SessionRevokeReason
from src.domain.passkey_app_key import AppKeyPurpose, app_key_message
from src.services.auth_provider_registry import AuthProviderRegistry
from src.services.authentication_service import AuthenticationService
from src.services.passkey_service import PasskeyService
from src.web.cabinet_auth import ACCESS_COOKIE, session_token_body
from src.web.device_auth_app import (
    APP_KEY_REGISTER_COOKIE, APP_KEY_SIGN_IN_COOKIE, APP_KEY_STEP_UP_COOKIE, create_device_auth_blueprint)
from src.web.oauth_app import create_oauth_blueprint
from src.web.voice_web_call_app import create_voice_web_call_blueprint
from tests.support.app_key_device import AppKeyDevice
from tests.support.cabinet_session_kit import CabinetSessionKit
from tests.support.firestore_eval import EvalDb, eval_transactions
from tests.support.webauthn_authenticator import SoftAuthenticator
from tests.unit.web.test_device_auth_passkeys import (
    ACCOUNTS, ALEX, CALL, CHALLENGES, ORIGIN, RP, USERS, WHITELIST, _deleted, _Google, _set_cookies, _values)
from tests.unit.web.test_voice_web_call_app import CIPHER, MemoryStore, _room, _setup

INSTALL = "install-0001-invented"
APP_UA = "Lelik/1 (iPhone; iOS 18.1) CFNetwork/1568 Darwin/24.1"
APP_LABEL = "iPhone — Lelik app"
NEW_ROUTES = ("/api/user/app-key/register/options", "/api/user/app-key/register/verify",
              "/api/user/app-key/step-up/options", "/api/user/app-key/step-up/verify",
              "/auth/app-key/options", "/auth/app-key/verify")


def _raw(options: dict) -> bytes:
    return base64.urlsafe_b64decode(options["challenge"] + "==")


class World:
    def __init__(self, *, passkeys_wired: bool = True, app_verifier: bool = True) -> None:
        self.db = EvalDb()
        env = SimpleNamespace(domain_users_collection=USERS, domain_whitelist_collection=WHITELIST,
                              is_production=False)
        self.accounts = FirestoreAccountRepository(self.db, ACCOUNTS)
        self.users = FirestoreUserRepository(self.db, env, self.accounts)
        registry = AuthProviderRegistry({"google": _Google()}, default_provider_name="google")
        self.auth = AuthenticationService(registry, self.users, self.accounts,
                                          whitelist_repo=FirestoreWhitelistRepository(self.db, env))
        self.kit = CabinetSessionKit()
        self.passkeys = PasskeyService(
            self.kit.repo, WebAuthnSignerVerifier(rp_id=RP, rp_name="Alek", origin=ORIGIN),
            FirestoreEphemeralStore(self.db, CHALLENGES), self.kit.notices,
            app_key_verifier=AppKeySignerVerifier() if app_verifier else None, clock=self.kit.clock)
        self.authenticator = SoftAuthenticator(RP, ORIGIN)
        self.calls = MemoryStore()
        app = Quart("device_auth_app_keys")
        app.register_blueprint(create_oauth_blueprint(
            user_repo=MagicMock(), auth_service=self.auth, cabinet_sessions=self.kit.verifier,
            device_sessions=self.kit.device_sessions, auth_registry=registry,
            auth_config=SimpleNamespace(oauth_redirect_uri=f"{ORIGIN}/auth/callback"), connectors=ConnectorRegistry()))
        app.register_blueprint(create_device_auth_blueprint(
            self.kit.verifier, self.kit.device_sessions, passkeys=self.passkeys if passkeys_wired else None,
            auth_service=self.auth if passkeys_wired else None))
        app.register_blueprint(create_voice_web_call_blueprint(
            cabinet_sessions=self.kit.verifier, call_setup=_setup(self.calls), media_room=_room(),
            ephemeral_store=self.calls, relay_base_url="wss://relay.example.com", cipher=CIPHER,
            digest_key=b"k" * 32, passkeys=self.passkeys if passkeys_wired else None))
        self.app = app
        self.client = app.test_client()
        self.jar: dict = {}

    def browser(self):
        self.client = self.app.test_client()
        self.jar = {}

    def keep(self, resp) -> None:
        for name, value in _values(resp).items():
            if _deleted(resp, name):
                self.client.delete_cookie("localhost", name)
                self.jar.pop(name, None)
            else:
                self.client.set_cookie("localhost", name, value)
                self.jar[name] = value

    async def allow(self, *emails: str) -> None:
        await self.db.collection(WHITELIST).document("config").set({"allowed_emails": list(emails),
                                                                    "allowed_domains": []})

    async def post(self, path: str, body=None, headers=None):
        resp = await self.client.post(path, json=body if body is not None else {}, headers=headers)
        self.keep(resp)
        return resp

    async def google_sign_in(self) -> None:
        """Alex's first Google sign-in on a Mac (this creates the user); the browser is clean afterwards."""
        self.client.set_cookie("localhost", "oauth_state", "s1")
        self.client.set_cookie("localhost", "auth_next", "/cabinet")
        resp = await self.client.get("/auth/callback?code=c1&state=s1")
        assert resp.status_code == 302
        self.keep(resp)

    def user_id(self) -> str:
        (user,) = self.db.collection(USERS).docs.values()
        return user["user_id"]

    async def app_session(self):
        """A Google-signed-in app session of Alex (what the native exchange starts): (sid, Bearer headers)."""
        user, account = await self.auth.resume_session(self.user_id())
        session, access_token, _ = await self.kit.device_sessions.start(
            user, account, label=APP_LABEL, platform_hint=APP_LABEL, auth_kind=SessionAuthKind.GOOGLE,
            client=SessionClient.APP)
        return session.sid, {"Authorization": f"Bearer {access_token}"}

    async def register(self, device: AppKeyDevice, headers: dict, install_id=INSTALL):
        options = await self.post("/api/user/app-key/register/options", headers=headers)
        assert options.status_code == 200
        message = app_key_message(AppKeyPurpose.REGISTER, _raw((await options.get_json())["options"]), None)
        return await self.post("/api/user/app-key/register/verify",
                               {"credential": device.register(message), "install_id": install_id}, headers=headers)

    async def step_up_options(self, headers: dict) -> dict:
        resp = await self.post("/api/user/app-key/step-up/options", headers=headers)
        assert resp.status_code == 200
        return await resp.get_json()

    async def step_up(self, device: AppKeyDevice, sid: str, headers: dict):
        body = await self.step_up_options(headers)
        assert body["required"] is True
        message = app_key_message(AppKeyPurpose.STEP_UP, _raw(body["options"]), sid)
        return await self.post("/api/user/app-key/step-up/verify", {"credential": device.sign(message)},
                               headers=headers)

    async def sign_in(self, device: AppKeyDevice, user_agent: str = APP_UA):
        options = await self.post("/auth/app-key/options")
        assert options.status_code == 200
        message = app_key_message(AppKeyPurpose.SIGN_IN, _raw((await options.get_json())["options"]), None)
        return await self.post("/auth/app-key/verify", {"credential": device.sign(message)},
                               headers={"User-Agent": user_agent})

    async def start_call(self, headers: dict):
        return await self.client.post("/api/voice/web-call", json=CALL, headers=headers)


@pytest.fixture(autouse=True)
def _transactions():
    with eval_transactions():
        yield


@pytest.fixture
async def w():
    world = World()
    await world.allow(ALEX)
    await world.google_sign_in()
    world.browser()
    return world


async def test_the_app_registers_its_key_right_after_the_google_sign_in(w):
    sid, headers = await w.app_session()
    device = AppKeyDevice()
    resp = await w.register(device, headers)
    body = await resp.get_json()
    assert resp.status_code == 201 and _deleted(resp, APP_KEY_REGISTER_COOKIE)
    assert body["key_id"] == base64.urlsafe_b64encode(device.key_id()).rstrip(b"=").decode()
    assert body["passkey"]["kind"] == "app_key" and body["passkey"]["label"] == APP_LABEL
    listed = await (await w.client.get("/api/user/passkeys", headers=headers)).get_json()
    assert [row["kind"] for row in listed["passkeys"]] == ["app_key"]
    (stored,) = w.kit.repo.passkeys.values()
    assert stored.install_id == INSTALL and stored.user_id == w.user_id()


async def test_a_registration_without_an_install_id_is_refused(w):
    _, headers = await w.app_session()
    resp = await w.register(AppKeyDevice(), headers, install_id=None)
    assert resp.status_code == 400 and await resp.get_json() == {"error": "passkey_refused"}
    assert w.kit.repo.passkeys == {}


async def test_a_web_session_on_an_app_key_route_is_400_wrong_client(w):
    await w.google_sign_in()
    for path in ("/api/user/app-key/register/options", "/api/user/app-key/step-up/options"):
        resp = await w.post(path)
        assert resp.status_code == 400 and await resp.get_json() == {"error": "wrong_client"}
    w.client.set_cookie("localhost", APP_KEY_REGISTER_COOKIE, "nonce-x")
    resp = await w.post("/api/user/app-key/register/verify", {"credential": {"public_key": "x", "signature": "y"},
                                                             "install_id": INSTALL})
    assert resp.status_code == 400 and await resp.get_json() == {"error": "wrong_client"}
    w.client.set_cookie("localhost", APP_KEY_STEP_UP_COOKIE, "nonce-x")
    resp = await w.post("/api/user/app-key/step-up/verify", {"credential": {"key_id": "x", "signature": "y"}})
    assert resp.status_code == 400 and await resp.get_json() == {"error": "passkey_refused"}
    assert w.kit.repo.passkeys == {}


async def test_an_app_session_on_a_passkey_route_is_400_never_401(w):
    _, headers = await w.app_session()
    for path in ("/api/user/passkeys/register/options", "/api/user/passkeys/step-up/options"):
        resp = await w.post(path, headers=headers)
        assert resp.status_code == 400 and await resp.get_json() == {"error": "wrong_client"}


async def test_the_step_up_options_name_the_session_and_the_call_then_starts(w):
    sid, headers = await w.app_session()
    device = AppKeyDevice()
    await w.register(device, headers)
    assert (await w.start_call(headers)).status_code == 403
    body = await w.step_up_options(headers)
    assert body["required"] is True and body["options"]["session_id"] == sid
    message = app_key_message(AppKeyPurpose.STEP_UP, _raw(body["options"]), sid)
    resp = await w.post("/api/user/app-key/step-up/verify", {"credential": device.sign(message)}, headers=headers)
    assert resp.status_code == 200 and await resp.get_json() == {"ok": True} and _deleted(resp, APP_KEY_STEP_UP_COOKIE)
    assert (await w.start_call(headers)).status_code == 201
    assert await w.step_up_options(headers) == {"required": False}


async def test_a_refused_step_up_is_400_and_spends_the_nonce(w):
    sid, headers = await w.app_session()
    device = AppKeyDevice()
    await w.register(device, headers)
    body = await w.step_up_options(headers)
    nonce = w.jar[APP_KEY_STEP_UP_COOKIE]
    wrong = app_key_message(AppKeyPurpose.STEP_UP, _raw(body["options"]), "sid-other")
    resp = await w.post("/api/user/app-key/step-up/verify", {"credential": device.sign(wrong)}, headers=headers)
    assert resp.status_code == 400 and await resp.get_json() == {"error": "passkey_refused"}
    assert _deleted(resp, APP_KEY_STEP_UP_COOKIE)
    right = app_key_message(AppKeyPurpose.STEP_UP, _raw(body["options"]), sid)
    w.client.set_cookie("localhost", APP_KEY_STEP_UP_COOKIE, nonce)            # the same nonce, again, now correct
    resp = await w.post("/api/user/app-key/step-up/verify", {"credential": device.sign(right)}, headers=headers)
    assert resp.status_code == 400
    assert (await w.start_call(headers)).status_code == 403
    w.client.delete_cookie("localhost", APP_KEY_STEP_UP_COOKIE)
    resp = await w.post("/api/user/app-key/step-up/verify", {"credential": device.sign(right)}, headers=headers)
    assert resp.status_code == 400 and await resp.get_json() == {"error": "No app key ceremony to finish"}


async def test_the_app_key_signs_in_a_new_app_session(w):
    sid, headers = await w.app_session()
    device = AppKeyDevice()
    await w.register(device, headers)
    await w.kit.device_sessions.revoke(w.user_id(), sid, SessionRevokeReason.DEVICE_LIST)
    w.browser()
    before, notices = set(w.kit.repo.sessions), len(w.kit.notices.sent)
    resp = await w.sign_in(device)
    body = await resp.get_json()
    assert resp.status_code == 200 and _deleted(resp, APP_KEY_SIGN_IN_COOKIE)
    (new_sid,) = set(w.kit.repo.sessions) - before
    session = w.kit.repo.sessions[new_sid]
    assert (session.client, session.auth_kind, session.label) == (SessionClient.APP, SessionAuthKind.APP_KEY, APP_LABEL)
    assert session.passkey_at == session.auth_at
    assert body["session_id"] == new_sid and set(body) == {"access_token", "expires_at", "refresh_secret",
                                                           "session_id", "session_expires_at"}
    assert w.kit.tokens.verify_device_access_token(body["access_token"])["sid"] == new_sid
    assert ACCESS_COOKIE not in _values(resp) and not [n for n in _set_cookies(resp) if "access" in n or "refresh" in n]
    assert len(w.kit.notices.sent) == notices                                  # a key sign-in is not announced
    authed = await w.client.get("/api/user/devices", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert authed.status_code == 200
    assert session_token_body(session, body["access_token"], body["refresh_secret"])["session_id"] == new_sid


async def test_the_app_key_sign_in_answer_is_not_stored_and_logs_no_secret(w, caplog):   # Review Focus 2
    caplog.set_level(logging.DEBUG)
    sid, headers = await w.app_session()
    device = AppKeyDevice()
    await w.register(device, headers)
    options = await w.post("/auth/app-key/options")
    nonce = w.jar[APP_KEY_SIGN_IN_COOKIE]
    message = app_key_message(AppKeyPurpose.SIGN_IN, _raw((await options.get_json())["options"]), None)
    credential = device.sign(message)
    resp = await w.post("/auth/app-key/verify", {"credential": credential}, headers={"User-Agent": APP_UA})
    body = await resp.get_json()
    assert resp.status_code == 200 and resp.headers["Cache-Control"] == "no-store"
    for secret in (body["access_token"], body["refresh_secret"], credential["signature"], nonce):
        assert secret not in caplog.text


async def test_a_locked_or_delisted_user_cannot_sign_in_with_the_app_key(w):
    sid, headers = await w.app_session()
    device = AppKeyDevice()
    await w.register(device, headers)
    w.browser()
    before = set(w.kit.repo.sessions)
    await w.db.collection(USERS).document(w.user_id()).update({"is_active": False})
    resp = await w.sign_in(device)
    assert resp.status_code == 403 and await resp.get_json() == {"error": "access_denied"}
    await w.db.collection(USERS).document(w.user_id()).update({"is_active": True})
    await w.allow("someone-else@example.com")
    assert (await w.sign_in(device)).status_code == 403
    assert set(w.kit.repo.sessions) == before


async def test_an_unknown_or_revoked_key_sign_in_is_401_and_starts_nothing(w):
    sid, headers = await w.app_session()
    device = AppKeyDevice()
    await w.register(device, headers)
    w.browser()
    before = set(w.kit.repo.sessions)
    unknown = await w.sign_in(AppKeyDevice())
    assert unknown.status_code == 401 and await unknown.get_json() == {"error": "passkey_refused"}
    (cred_hash,) = w.kit.repo.passkeys
    await w.kit.repo.revoke_passkey(cred_hash, w.kit.clock())
    assert (await w.sign_in(device)).status_code == 401
    assert set(w.kit.repo.sessions) == before


@pytest.mark.parametrize("path", ["/auth/app-key/verify"])
async def test_a_verify_without_a_ceremony_is_400(w, path):
    assert (await w.post(path, {"credential": {"key_id": "x"}})).status_code == 400
    w.client.set_cookie("localhost", APP_KEY_SIGN_IN_COOKIE, "nonce-x")
    assert (await w.post(path, {"credential": "x"})).status_code == 400
    assert len(w.kit.repo.sessions) == 1                                       # only the Mac session


async def test_a_stale_session_must_prove_itself_before_changing_the_set_of_keys(w):
    _, headers = await w.app_session()
    assert (await w.register(AppKeyDevice(), headers)).status_code == 201
    options = await w.post("/api/user/app-key/register/options", headers=headers)
    assert options.status_code == 200
    w.kit.clock.advance(minutes=10)
    message = app_key_message(AppKeyPurpose.REGISTER, _raw((await options.get_json())["options"]), None)
    stale = await w.post("/api/user/app-key/register/verify",
                         {"credential": AppKeyDevice().register(message), "install_id": INSTALL}, headers=headers)
    assert stale.status_code == 400 and await stale.get_json() == {"error": "passkey_required"}
    again = await w.post("/api/user/app-key/register/options", headers=headers)
    assert again.status_code == 400 and await again.get_json() == {"error": "passkey_required"}


async def test_an_access_denied_user_cannot_register_a_key(w):
    _, headers = await w.app_session()
    await w.db.collection(USERS).document(w.user_id()).update({"is_active": False})
    resp = await w.post("/api/user/app-key/register/options", headers=headers)
    assert resp.status_code == 403
    w.client.set_cookie("localhost", APP_KEY_REGISTER_COOKIE, "nonce-x")
    resp = await w.post("/api/user/app-key/register/verify", {"credential": {"public_key": "x", "signature": "y"}},
                        headers=headers)
    assert resp.status_code == 403


async def test_a_register_verify_without_a_ceremony_is_400(w):
    _, headers = await w.app_session()
    resp = await w.post("/api/user/app-key/register/verify", {"credential": {"public_key": "x"}}, headers=headers)
    assert resp.status_code == 400


async def test_without_the_app_key_verifier_the_routes_refuse_and_nothing_is_stored():
    world = World(app_verifier=False)
    await world.allow(ALEX)
    await world.google_sign_in()
    world.browser()
    sid, headers = await world.app_session()
    assert (await world.post("/auth/app-key/options")).status_code == 501
    for path in ("/api/user/app-key/register/options", "/api/user/app-key/step-up/options"):
        resp = await world.post(path, headers=headers)
        assert resp.status_code == 400 and await resp.get_json() == {"error": "passkey_refused"}
    assert world.kit.repo.passkeys == {}


async def test_without_the_passkey_service_every_app_key_route_is_501():
    world = World(passkeys_wired=False)
    headers = (await world.kit.sign_in()).bearer
    for path in NEW_ROUTES:
        resp = await world.post(path, {"credential": {"key_id": "x"}}, headers=headers)
        assert resp.status_code == 501, path


@pytest.mark.parametrize("dropped", ["signature", "mldsa_signature"])
async def test_every_app_key_route_needs_both_signatures_of_the_hybrid_key(w, dropped):
    """App key v2: the P-256 and the ML-DSA-65 signature are both required at registration, step-up and sign-in; one
    alone is refused (400 behind the gate, 401 at the anonymous sign-in) and nothing is recorded."""
    def without(credential: dict) -> dict:
        return {k: v for k, v in credential.items() if k != dropped}

    sid, headers = await w.app_session()
    device = AppKeyDevice()
    options = await w.post("/api/user/app-key/register/options", headers=headers)
    message = app_key_message(AppKeyPurpose.REGISTER, _raw((await options.get_json())["options"]), None)
    resp = await w.post("/api/user/app-key/register/verify",
                        {"credential": without(device.register(message)), "install_id": INSTALL}, headers=headers)
    assert resp.status_code == 400 and await resp.get_json() == {"error": "passkey_refused"}
    assert w.kit.repo.passkeys == {}
    assert (await w.register(device, headers)).status_code == 201

    body = await w.step_up_options(headers)
    message = app_key_message(AppKeyPurpose.STEP_UP, _raw(body["options"]), sid)
    resp = await w.post("/api/user/app-key/step-up/verify", {"credential": without(device.sign(message))},
                        headers=headers)
    assert resp.status_code == 400 and await resp.get_json() == {"error": "passkey_refused"}
    assert (await w.start_call(headers)).status_code == 403

    w.browser()
    before = set(w.kit.repo.sessions)
    options = await w.post("/auth/app-key/options")
    message = app_key_message(AppKeyPurpose.SIGN_IN, _raw((await options.get_json())["options"]), None)
    resp = await w.post("/auth/app-key/verify", {"credential": without(device.sign(message))},
                        headers={"User-Agent": APP_UA})
    assert resp.status_code == 401 and await resp.get_json() == {"error": "passkey_refused"}
    assert set(w.kit.repo.sessions) == before


@pytest.mark.parametrize("padding", [20 * 1024, 200 * 1024])
async def test_an_oversized_app_key_verify_body_is_413_before_any_ceremony_is_read(w, padding):
    w.client.set_cookie("localhost", APP_KEY_SIGN_IN_COOKIE, "nonce-x")
    resp = await w.post("/auth/app-key/verify", {"credential": {"key_id": "x"}, "pad": "x" * padding})
    assert resp.status_code == 413 and (await resp.get_json()) == {"error": "too_large"}
    assert len(w.kit.repo.sessions) == 1


# ---------------------------------------------------------------------------------------------- the capture key
# (VOICE_NOTES_RFC §6.2): the same ceremony on its own routes and cookie, kept apart from the app key.

async def _register_capture(w, device, headers, install_id=INSTALL, *, stepped_up=True):
    if stepped_up:      # a capture key needs a fresh app-key step-up on the session (round-3 audit F5)
        sid = next(s.sid for s in w.kit.repo.sessions.values() if s.client is SessionClient.APP)
        assert await w.kit.repo.record_passkey_assertion(sid, w.user_id(), w.kit.clock())
    options = await w.post("/api/user/capture-key/register/options", headers=headers)
    assert options.status_code == 200
    message = app_key_message(AppKeyPurpose.REGISTER, _raw((await options.get_json())["options"]), None)
    return await w.post("/api/user/capture-key/register/verify",
                        {"credential": device.register(message), "install_id": install_id}, headers=headers)


async def test_the_app_registers_a_capture_key_beside_its_app_key(w):
    _, headers = await w.app_session()
    app_device, capture_device = AppKeyDevice(), AppKeyDevice()
    assert (await w.register(app_device, headers)).status_code == 201

    resp = await _register_capture(w, capture_device, headers)

    body = await resp.get_json()
    assert resp.status_code == 201 and _deleted(resp, "__Host-capture-key-register")
    assert body["key_id"] == base64.urlsafe_b64encode(capture_device.key_id()).rstrip(b"=").decode()
    assert body["passkey"]["kind"] == "capture_key"
    assert sorted(p.kind.value for p in w.kit.repo.passkeys.values() if p.revoked_at is None) == [
        "app_key", "capture_key"]


async def test_a_capture_key_registration_without_an_install_id_is_refused(w):
    _, headers = await w.app_session()
    resp = await _register_capture(w, AppKeyDevice(), headers, install_id=None)
    assert resp.status_code == 400 and await resp.get_json() == {"error": "passkey_refused"}
    assert w.kit.repo.passkeys == {}


async def test_a_web_session_on_a_capture_key_route_is_400_wrong_client(w):
    await w.google_sign_in()
    resp = await w.post("/api/user/capture-key/register/options")
    assert resp.status_code == 400 and await resp.get_json() == {"error": "wrong_client"}
    w.client.set_cookie("localhost", "__Host-capture-key-register", "nonce-x")
    resp = await w.post("/api/user/capture-key/register/verify", {"credential": {"public_key": "x"},
                                                                 "install_id": INSTALL})
    assert resp.status_code == 400 and await resp.get_json() == {"error": "wrong_client"}
    assert w.kit.repo.passkeys == {}


async def test_a_capture_key_verify_without_a_ceremony_is_400(w):
    _, headers = await w.app_session()
    resp = await w.post("/api/user/capture-key/register/verify", {"credential": {"public_key": "x"}}, headers=headers)
    assert resp.status_code == 400 and "capture key" in (await resp.get_json())["error"]


async def test_a_ceremony_begun_for_the_app_key_cannot_finish_a_capture_key(w):
    _, headers = await w.app_session()
    options = await w.post("/api/user/app-key/register/options", headers=headers)
    message = app_key_message(AppKeyPurpose.REGISTER, _raw((await options.get_json())["options"]), None)
    nonce = w.jar["__Host-app-key-register"]
    w.client.set_cookie("localhost", "__Host-capture-key-register", nonce)
    resp = await w.post("/api/user/capture-key/register/verify",
                        {"credential": AppKeyDevice().register(message), "install_id": INSTALL}, headers=headers)
    assert resp.status_code == 400 and await resp.get_json() == {"error": "passkey_refused"}
    assert w.kit.repo.passkeys == {}


async def test_without_the_passkey_service_the_capture_key_routes_are_501():
    world = World(passkeys_wired=False)
    headers = (await world.kit.sign_in()).bearer
    for path in ("/api/user/capture-key/register/options", "/api/user/capture-key/register/verify"):
        assert (await world.post(path, {"credential": {"key_id": "x"}}, headers=headers)).status_code == 501, path
