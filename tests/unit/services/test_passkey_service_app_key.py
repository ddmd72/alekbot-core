"""PasskeyService with the app key (NATIVE_CALL_APP_RFC §5.3): the world of `test_passkey_service.py` rebuilt with both
verifiers, the real WebAuthn one answered by `SoftAuthenticator` and the real `AppKeySignerVerifier` answered by
`AppKeyDevice` (a P-256 key made at test time), the repository twin, the real challenge store and the real notification
service, with a controlled clock.

Covers: registering an app key from an app session (its install id, the one notice), a new key revoking only its own
install's older app keys, the client-to-kind rule (each session proves with its own kind), the step-up and sign-in
ceremonies, a signature never crossing a ceremony, a session or a key kind, and the kill switch ending app keys."""
import base64
import hashlib
from datetime import datetime, timedelta, timezone

import pytest

from src.adapters.app_key_signer_verifier import AppKeySignerVerifier
from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.adapters.firestore_ephemeral_store import FirestoreEphemeralStore
from src.adapters.webauthn_signer_verifier import WebAuthnSignerVerifier
from src.domain.device_session import DeviceSession, SessionAuthKind, SessionClient, SessionRevokeReason
from src.domain.device_session_policy import DeviceSessionPolicy as P
from src.domain.passkey import Passkey, PasskeyKind, credential_hash
from src.domain.passkey_app_key import AppKeyPurpose, app_key_message
from src.domain.passkey_ceremony import PasskeyFreshRequired, PasskeyRejected
from src.domain.user import UserProfile
from src.services.device_session_service import DeviceSessionService
from src.services.localization_service import LocalizationService
from src.services.passkey_service import PasskeyService
from src.services.user_notification_service import UserNotificationService
from tests.support.app_key_device import AppKeyDevice
from tests.support.device_session_repo import FakeDeviceSessionRepository
from tests.support.fact_review_world import FakeNotificationState, RecordingChannelFactory
from tests.support.firestore_eval import EvalDb
from tests.support.webauthn_authenticator import SoftAuthenticator, b64u

T0 = datetime(2026, 11, 1, 9, 0, tzinfo=timezone.utc)
RP, ORIGIN = "cabinet.example.com", "https://cabinet.example.com"
APP_LABEL, MAC = "iPhone — Lelik app", "Mac — Chrome"
INSTALL_A, INSTALL_B = "install-0001-invented", "install-0002-invented"
ALEX = UserProfile(user_id="user-alex", external_user_id="firebase|alex", email="alex@example.com",
                   display_name="Alex", account_id="acct-alex")
HANNA = UserProfile(user_id="user-hanna", external_user_id="firebase|hanna", email="hanna@example.org",
                    display_name="Hanna", account_id="acct-hanna")


def session(sid: str, user: UserProfile = ALEX, client: SessionClient = SessionClient.APP,
            auth_kind: SessionAuthKind = SessionAuthKind.GOOGLE) -> DeviceSession:
    label = APP_LABEL if client is SessionClient.APP else MAC
    return DeviceSession(sid=sid, user_id=user.user_id, account_id=user.account_id or "", label=label,
                         platform_hint=label, auth_kind=auth_kind, client=client, auth_at=T0, created_at=T0,
                         last_seen_at=T0, expires_at=P.absolute_end(T0), refresh_hash="h", purge_after=P.purge_after(T0))


APP, APP2, WEB = session("sid-app"), session("sid-app2"), session("sid-web", client=SessionClient.WEB)
HANNA_APP = session("sid-happ", HANNA)


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now


def counter(prefix: str):
    n = iter(range(1, 1000))
    return lambda: f"{prefix}-{next(n)}"


def challenges():
    n = iter(range(1, 1000))
    return lambda: f"challenge-{next(n):03d}".encode().ljust(32, b".")


def raw(start) -> bytes:
    """The raw challenge an app-key ceremony's options carry."""
    return base64.urlsafe_b64decode(start.options["challenge"] + "==")


class World:
    def __init__(self, with_app_verifier: bool = True) -> None:
        self.clock = Clock()
        self.repo = FakeDeviceSessionRepository()
        self.state = FakeNotificationState(T0)
        self.channels = RecordingChannelFactory()
        self.notifier = UserNotificationService(
            self.state, self.channels, coordinator=None, notification_sla={},
            localization=LocalizationService(FileLocalizationAdapter()))
        self.service = PasskeyService(
            self.repo, WebAuthnSignerVerifier(rp_id=RP, rp_name="Alek", origin=ORIGIN),
            FirestoreEphemeralStore(EvalDb(), "t_auth_passkey_challenges"), self.notifier,
            app_key_verifier=AppKeySignerVerifier() if with_app_verifier else None, clock=self.clock,
            new_nonce=counter("nonce"), new_challenge=challenges())
        self.authenticator = SoftAuthenticator(RP, ORIGIN)

    async def register(self, device: AppKeyDevice, sess: DeviceSession = APP, user: UserProfile = ALEX,
                       install_id: str = INSTALL_A) -> Passkey:
        start = await self.service.begin_registration(user, sess, kind=PasskeyKind.APP_KEY)
        message = app_key_message(AppKeyPurpose.REGISTER, raw(start), None)
        return await self.service.finish_registration(
            start.nonce, device.register(message), user, sess, kind=PasskeyKind.APP_KEY, install_id=install_id)

    async def step_up(self, device: AppKeyDevice, sid: str = "sid-app", user_id: str = "user-alex") -> None:
        start = await self.service.begin_step_up(user_id, sid, kind=PasskeyKind.APP_KEY)
        message = app_key_message(AppKeyPurpose.STEP_UP, raw(start), sid)
        await self.service.finish_step_up(start.nonce, device.sign(message), user_id, sid, kind=PasskeyKind.APP_KEY)

    async def sign_in(self, device: AppKeyDevice) -> str:
        start = await self.service.begin_sign_in(kind=PasskeyKind.APP_KEY)
        message = app_key_message(AppKeyPurpose.SIGN_IN, raw(start), None)
        return await self.service.finish_sign_in(start.nonce, device.sign(message), kind=PasskeyKind.APP_KEY)

    def webauthn_key(self, cred_hash: str = "web-key", install_id=None) -> Passkey:
        return Passkey(cred_hash=cred_hash, credential_id=b"web-credential", user_id="user-alex",
                       account_id="acct-alex", kind=PasskeyKind.WEBAUTHN, public_key=b"k", algorithm=-7, sign_count=0,
                       label=MAC, platform_hint=MAC, backup_eligible=False, created_at=T0, install_id=install_id)


@pytest.fixture
async def w():
    world = World()
    await world.state.save("user-alex", "telegram", "chat-alex")
    for s in (APP, APP2, WEB, HANNA_APP):
        await world.repo.create(s)
    return world


class TestAppKeyRegistration:
    async def test_an_app_session_registers_a_key_with_its_install(self, w):
        start = await w.service.begin_registration(ALEX, APP, kind=PasskeyKind.APP_KEY)
        assert start.options == {"challenge": b64u(b"challenge-001".ljust(32, b"."))}
        device = AppKeyDevice()
        message = app_key_message(AppKeyPurpose.REGISTER, raw(start), None)
        stored = await w.service.finish_registration(
            start.nonce, device.register(message), ALEX, APP, kind=PasskeyKind.APP_KEY, install_id=INSTALL_A)
        assert w.repo.passkeys == {stored.cred_hash: stored}
        assert stored == Passkey(
            cred_hash=credential_hash(device.key_id()), credential_id=device.key_id(), user_id="user-alex",
            account_id="acct-alex", kind=PasskeyKind.APP_KEY, public_key=device.public_key(), algorithm=-65537,
            sign_count=0, label=APP_LABEL, platform_hint=APP_LABEL, backup_eligible=False, created_at=T0,
            install_id=INSTALL_A)
        assert len(w.channels.sent) == 1                                      # the "Passkey added" notice

    async def test_a_new_key_revokes_only_its_installs_older_app_keys(self, w):          # Review Focus 4
        older, other_install, hanna = AppKeyDevice(), AppKeyDevice(), AppKeyDevice()
        a = await w.register(older, install_id=INSTALL_A)
        b = await w.register(other_install, install_id=INSTALL_B)
        h = await w.register(hanna, HANNA_APP, HANNA, install_id=INSTALL_A)
        web = w.webauthn_key(install_id=INSTALL_A)
        await w.repo.add_passkey(web)
        c = await w.register(AppKeyDevice(), install_id=INSTALL_A)
        revoked = {k: v.revoked_at for k, v in w.repo.passkeys.items()}
        assert revoked[a.cred_hash] == T0
        assert [revoked[x] for x in (b.cred_hash, web.cred_hash, h.cred_hash, c.cred_hash)] == [None] * 4

    @pytest.mark.parametrize("install_id", [None, "short", "has space in it ok?"])
    async def test_a_key_without_a_valid_install_id_is_refused_and_not_stored(self, w, install_id):
        with pytest.raises(PasskeyRejected):
            await w.register(AppKeyDevice(), install_id=install_id)
        assert w.repo.passkeys == {} and w.channels.sent == []

    async def test_a_web_session_cannot_register_an_app_key_nor_an_app_session_a_passkey(self, w):
        with pytest.raises(PasskeyRejected, match="cannot register"):
            await w.service.begin_registration(ALEX, WEB, kind=PasskeyKind.APP_KEY)
        with pytest.raises(PasskeyRejected, match="cannot register"):
            await w.service.begin_registration(ALEX, APP)

    async def test_without_a_fresh_proof_a_user_with_keys_cannot_register(self, w):
        await w.repo.add_passkey(w.webauthn_key())
        w.clock.now = T0 + timedelta(minutes=10)
        with pytest.raises(PasskeyFreshRequired):
            await w.service.begin_registration(ALEX, APP, kind=PasskeyKind.APP_KEY)

    async def test_a_registration_signed_for_another_purpose_is_refused(self, w):
        device = AppKeyDevice()
        start = await w.service.begin_registration(ALEX, APP, kind=PasskeyKind.APP_KEY)
        wrong = app_key_message(AppKeyPurpose.SIGN_IN, raw(start), None)
        with pytest.raises(PasskeyRejected):
            await w.service.finish_registration(start.nonce, device.register(wrong), ALEX, APP,
                                                kind=PasskeyKind.APP_KEY, install_id=INSTALL_A)
        assert w.repo.passkeys == {}

    async def test_a_registration_begun_in_another_session_is_refused(self, w):
        device = AppKeyDevice()
        start = await w.service.begin_registration(ALEX, APP, kind=PasskeyKind.APP_KEY)
        message = app_key_message(AppKeyPurpose.REGISTER, raw(start), None)
        with pytest.raises(PasskeyRejected):
            await w.service.finish_registration(start.nonce, device.register(message), ALEX, APP2,
                                                kind=PasskeyKind.APP_KEY, install_id=INSTALL_A)

    async def test_the_same_key_registered_twice_is_refused(self, w):
        device = AppKeyDevice()
        await w.register(device)
        with pytest.raises(PasskeyRejected, match="already registered"):
            await w.register(device)


class TestAppKeyStepUp:
    async def test_a_step_up_proves_the_app_session_for_the_grace(self, w):
        device = AppKeyDevice()
        stored = await w.register(device)
        assert await w.service.call_start_allowed("user-alex", "sid-app") is False
        w.clock.now = T0 + timedelta(hours=1)
        await w.step_up(device)
        assert w.repo.sessions["sid-app"].passkey_at == T0 + timedelta(hours=1)
        assert w.repo.passkeys[stored.cred_hash].last_used_at == T0 + timedelta(hours=1)
        w.clock.now = T0 + timedelta(hours=1) + P.CALL_PASSKEY_GRACE - timedelta(seconds=1)
        assert await w.service.call_start_allowed("user-alex", "sid-app") is True
        w.clock.now = T0 + timedelta(hours=1) + P.CALL_PASSKEY_GRACE
        assert await w.service.call_start_allowed("user-alex", "sid-app") is False

    async def test_an_app_session_needs_the_app_key_even_without_any_passkey(self, w):
        assert await w.service.call_start_allowed("user-alex", "sid-app") is False
        assert await w.service.call_start_allowed("user-alex", "sid-web") is True

    async def test_a_user_whose_only_key_is_an_app_key_calls_from_the_web_as_before(self, w):
        await w.register(AppKeyDevice())
        assert await w.service.call_start_allowed("user-alex", "sid-web") is True

    async def test_a_signature_for_another_session_or_purpose_never_steps_up(self, w):     # Review Focus 3
        device = AppKeyDevice()
        await w.register(device)
        for message in (lambda r: app_key_message(AppKeyPurpose.STEP_UP, r, "sid-app2"),
                        lambda r: app_key_message(AppKeyPurpose.SIGN_IN, r, None),
                        lambda r: app_key_message(AppKeyPurpose.REGISTER, r, None)):
            start = await w.service.begin_step_up("user-alex", "sid-app", kind=PasskeyKind.APP_KEY)
            with pytest.raises(PasskeyRejected):
                await w.service.finish_step_up(start.nonce, device.sign(message(raw(start))), "user-alex", "sid-app",
                                               kind=PasskeyKind.APP_KEY)
        assert [w.repo.sessions[s].passkey_at for s in ("sid-app", "sid-app2")] == [None, None]

    async def test_a_step_up_begun_for_one_session_cannot_finish_for_another(self, w):
        device = AppKeyDevice()
        await w.register(device)
        start = await w.service.begin_step_up("user-alex", "sid-app", kind=PasskeyKind.APP_KEY)
        message = app_key_message(AppKeyPurpose.STEP_UP, raw(start), "sid-app2")
        with pytest.raises(PasskeyRejected, match="not begun by"):
            await w.service.finish_step_up(start.nonce, device.sign(message), "user-alex", "sid-app2",
                                           kind=PasskeyKind.APP_KEY)
        assert w.repo.sessions["sid-app2"].passkey_at is None

    async def test_a_key_answers_only_on_the_routes_of_its_kind(self, w):                   # Review Focus 3
        device = AppKeyDevice()
        await w.register(device)
        web_start = await w.service.begin_step_up("user-alex", "sid-web")
        with pytest.raises(PasskeyRejected):                  # an app-key response to a WebAuthn step-up challenge
            await w.service.finish_step_up(web_start.nonce, device.sign(app_key_message(
                AppKeyPurpose.STEP_UP, b"c" * 32, "sid-web")), "user-alex", "sid-web")
        start = await w.service.begin_step_up("user-alex", "sid-app", kind=PasskeyKind.APP_KEY)
        passkey_start = await w.service.begin_registration(ALEX, WEB)
        w.authenticator.register(passkey_start.options)
        assertion = w.authenticator.sign_in({"challenge": start.options["challenge"], "rpId": RP})
        with pytest.raises(PasskeyRejected):                  # a WebAuthn assertion to an app-key step-up
            await w.service.finish_step_up(start.nonce, assertion, "user-alex", "sid-app", kind=PasskeyKind.APP_KEY)
        with pytest.raises(PasskeyRejected, match="steps up with"):     # an app session on the WebAuthn step-up
            await w.service.begin_step_up("user-alex", "sid-app")
        with pytest.raises(PasskeyRejected, match="steps up with"):     # a web session on the app-key step-up
            await w.service.begin_step_up("user-alex", "sid-web", kind=PasskeyKind.APP_KEY)

    async def test_a_missing_session_still_gets_a_challenge_and_is_refused_at_the_record(self, w):
        device = AppKeyDevice()
        await w.register(device)
        with pytest.raises(PasskeyRejected, match="could not record"):
            await w.step_up(device, sid="sid-unknown")

    async def test_an_app_key_challenge_cannot_finish_a_passkey_ceremony(self, w):          # _take by kind
        device = AppKeyDevice()
        await w.register(device)
        start = await w.service.begin_sign_in(kind=PasskeyKind.APP_KEY)
        message = app_key_message(AppKeyPurpose.SIGN_IN, raw(start), None)
        with pytest.raises(PasskeyRejected, match="another kind"):
            await w.service.finish_sign_in(start.nonce, device.sign(message))
        web_start = await w.service.begin_sign_in()
        with pytest.raises(PasskeyRejected, match="another kind"):
            await w.service.finish_sign_in(web_start.nonce, device.sign(message), kind=PasskeyKind.APP_KEY)

    async def test_a_stored_key_of_another_kind_is_refused(self, w):
        device = AppKeyDevice()
        stored = await w.register(device)
        w.repo.passkeys[stored.cred_hash] = stored.model_copy(update={"kind": PasskeyKind.WEBAUTHN})
        with pytest.raises(PasskeyRejected, match="not a key of this kind"):
            await w.sign_in(device)


class TestAppKeySignIn:
    async def test_the_key_signs_in_and_returns_its_user(self, w):
        device = AppKeyDevice()
        stored = await w.register(device)
        w.clock.now = T0 + timedelta(days=1)
        assert await w.sign_in(device) == "user-alex"
        assert w.repo.passkeys[stored.cred_hash].last_used_at == T0 + timedelta(days=1)

    async def test_a_revoked_or_unknown_key_is_refused(self, w):
        device = AppKeyDevice()
        stored = await w.register(device)
        with pytest.raises(PasskeyRejected, match="not a live passkey"):
            await w.sign_in(AppKeyDevice())
        await w.repo.revoke_passkey(stored.cred_hash, T0)
        with pytest.raises(PasskeyRejected, match="not a live passkey"):
            await w.sign_in(device)

    async def test_a_challenge_serves_one_sign_in(self, w):
        device = AppKeyDevice()
        await w.register(device)
        start = await w.service.begin_sign_in(kind=PasskeyKind.APP_KEY)
        response = device.sign(app_key_message(AppKeyPurpose.SIGN_IN, raw(start), None))
        await w.service.finish_sign_in(start.nonce, response, kind=PasskeyKind.APP_KEY)
        with pytest.raises(PasskeyRejected, match="unknown, expired or already used"):
            await w.service.finish_sign_in(start.nonce, response, kind=PasskeyKind.APP_KEY)

    async def test_the_kill_switch_ends_the_app_key_too(self, w):                           # RFC §6
        device = AppKeyDevice()
        await w.register(device)
        await DeviceSessionService(w.repo, None, w.notifier, clock=w.clock).revoke_all(  # type: ignore[arg-type]
            "user-alex", SessionRevokeReason.KILL_SWITCH)
        with pytest.raises(PasskeyRejected, match="not a live passkey"):
            await w.sign_in(device)


async def test_without_the_app_key_verifier_an_app_key_ceremony_is_refused():
    world = World(with_app_verifier=False)
    await world.repo.create(APP)
    with pytest.raises(PasskeyRejected, match="not configured"):
        await world.service.begin_registration(ALEX, APP, kind=PasskeyKind.APP_KEY)
    with pytest.raises(PasskeyRejected, match="not configured"):
        await world.service.begin_sign_in(kind=PasskeyKind.APP_KEY)


class TestAStoredV1AppKey:
    """App key v1 (a P-256 key alone, stored under SHA-256 of its point) was replaced by the v2 hybrid pair outright: a
    v1 record still in the store is refused by every ceremony as not a v2 key, and is removed like any key."""

    def v1_record(self, w, device: AppKeyDevice) -> Passkey:
        point = device.p256_public_key()
        key_id = hashlib.sha256(point).digest()
        record = Passkey(cred_hash=credential_hash(key_id), credential_id=key_id, user_id="user-alex",
                         account_id="acct-alex", kind=PasskeyKind.APP_KEY, public_key=point, algorithm=-7,
                         sign_count=0, label=APP_LABEL, platform_hint=APP_LABEL, backup_eligible=False,
                         created_at=T0, install_id=INSTALL_A)
        w.repo.passkeys[record.cred_hash] = record
        return record

    async def test_a_v1_record_signs_in_nobody_and_proves_no_call_start(self, w):
        device = AppKeyDevice()
        record = self.v1_record(w, device)
        start = await w.service.begin_sign_in(kind=PasskeyKind.APP_KEY)
        response = device.sign(app_key_message(AppKeyPurpose.SIGN_IN, raw(start), None), key_id=record.credential_id)
        with pytest.raises(PasskeyRejected):
            await w.service.finish_sign_in(start.nonce, response, kind=PasskeyKind.APP_KEY)
        start = await w.service.begin_step_up("user-alex", "sid-app", kind=PasskeyKind.APP_KEY)
        response = device.sign(app_key_message(AppKeyPurpose.STEP_UP, raw(start), "sid-app"),
                               key_id=record.credential_id)
        with pytest.raises(PasskeyRejected):
            await w.service.finish_step_up(start.nonce, response, "user-alex", "sid-app", kind=PasskeyKind.APP_KEY)
        assert w.repo.passkeys[record.cred_hash].last_used_at is None
        assert (await w.repo.get("sid-app")).passkey_at is None

    async def test_a_v1_record_is_removed_like_any_key(self, w):
        record = self.v1_record(w, AppKeyDevice())
        assert await w.service.remove("user-alex", record.cred_hash, APP) is True
        assert await w.service.live_passkeys("user-alex") == []
