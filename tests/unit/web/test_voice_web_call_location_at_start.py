"""The start answer and the ticket field of the location at call start (NATIVE_CALL_APP_RFC §5.6): a plain Lelik call
from an app session of a caller whose Cabinet switch is on answers `send_location_at_start` and marks its ticket for the
relay, and so does an interpreter call (its place sets the default pair); a web or missing session, a tutor call, a switch that is off and a switch that cannot be read leave both untouched. Real `VoiceCallSetupService`, a real
user repository over the evaluating Firestore fake holding Alex (the invented cast)."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from quart import Quart

from src.adapters.firestore_account_repo import FirestoreAccountRepository
from src.adapters.firestore_user_repo import FirestoreUserRepository
from src.domain.billing import BillingAccount
from src.domain.media_room_agent_leg import AgentLeg
from src.domain.media_room_caller_leg import CallerLeg
from src.domain.user import UserProfile
from src.domain.voice_control_protocol import LOCATION_AT_START_FIELD
from src.services.voice_call_setup_service import VoiceCallSetupService
from src.web.voice_web_call_app import create_voice_web_call_blueprint
from tests.support.aes_gcm_cipher import AesGcmTestCipher
from tests.support.firestore_eval import EvalDb
from tests.support.voice_tickets import DIGEST_KEY, open_ticket, ticket_key
from tests.unit.web.test_voice_web_call_app import AUTH, MemoryStore, signed_in_verifier

RELAY = "wss://relay.example.test"


class World:
    def __init__(self, *, user_repo=None):
        self.store = MemoryStore()
        self.cipher = AesGcmTestCipher()
        self.room = AsyncMock()
        self.room.open_caller.return_value = CallerLeg("S1", "ANSWER")
        self.room.attach_agent.return_value = AgentLeg(["A-in", "A-eg"], "OFFER2")
        agent = MagicMock()
        agent.session_config = AsyncMock(return_value={"instructions": "you are Lelik", "tools": []})
        env = SimpleNamespace(domain_users_collection="users")
        self.db = EvalDb()
        self.accounts = FirestoreAccountRepository(self.db, "accounts")
        self.users = FirestoreUserRepository(self.db, env, self.accounts)
        app = Quart(__name__)
        app.register_blueprint(create_voice_web_call_blueprint(
            cabinet_sessions=signed_in_verifier("usr-1", "acc-1"),
            call_setup=VoiceCallSetupService(self.store, AsyncMock(), AsyncMock(return_value=agent),
                                             digest_key=DIGEST_KEY),
            media_room=self.room, ephemeral_store=self.store, relay_base_url=RELAY, cipher=self.cipher,
            digest_key=DIGEST_KEY, user_repo=user_repo or self.users))
        self.client = app.test_client()

    async def seed(self, on: bool) -> None:
        await self.accounts.create_account(BillingAccount(account_id="acc-1", iam_policy={"usr-1": "owner"}))
        await self.users.create_user(UserProfile(user_id="usr-1", account_id="acc-1", email="alex@example.com"))
        user = await self.users.get_user("usr-1")
        user.config.send_location_at_call_start = on
        await self.users.update_user_fields(user, ("config.send_location_at_call_start",))

    async def start(self, **extra):
        return await self.client.post("/api/voice/web-call", json={"sdp": "OFFER", "mid": "0", **extra}, headers=AUTH)

    async def ticket_record(self, call_id: str) -> dict:
        key = f"voice_web_call:{call_id}"
        return self.store.data[ticket_key(await open_ticket(self.cipher, key, self.store.data[key]))]


@pytest.fixture
def w():
    return World()


@pytest.mark.parametrize("mode", ["interpreter", "tutor"])
async def test_a_mode_call_never_carries_the_flag(w, mode):
    await w.seed(True)
    resp = await w.start(mode=mode)
    body = await resp.get_json()
    assert resp.status_code == 201 and "send_location_at_start" not in body
    assert LOCATION_AT_START_FIELD not in await w.ticket_record(body["call_id"])


async def test_with_the_switch_off_nothing_changes(w):
    await w.seed(False)
    resp = await w.start()
    body = await resp.get_json()
    assert resp.status_code == 201 and "send_location_at_start" not in body
    assert LOCATION_AT_START_FIELD not in await w.ticket_record(body["call_id"])


async def test_a_caller_with_no_record_starts_without_the_flag(w):
    resp = await w.start()
    body = await resp.get_json()
    assert resp.status_code == 201 and "send_location_at_start" not in body


async def test_an_unreadable_switch_starts_the_call_without_the_flag(caplog):
    broken = MagicMock()
    broken.get_user = AsyncMock(side_effect=RuntimeError("store down"))
    w = World(user_repo=broken)
    resp = await w.start()
    body = await resp.get_json()
    assert resp.status_code == 201 and "send_location_at_start" not in body
    assert LOCATION_AT_START_FIELD not in await w.ticket_record(body["call_id"])
    assert "location switch unreadable" in caplog.text


# ------------------------------------------------- only an app session gets it (owner, 2026-12-11)

from src.domain.device_session import SessionClient  # noqa: E402
from src.services.passkey_service import PasskeyService  # noqa: E402
from tests.support.cabinet_session_kit import CabinetSessionKit  # noqa: E402


class SessionWorld(World):
    """`World` with the start route wired to a real device-session store, so the caller's session has a client."""

    def __init__(self, client: SessionClient, *, record_stored: bool = True):
        super().__init__()
        self.kit = CabinetSessionKit()
        signed_in = self.kit.sign_in_now("usr-1", "acc-1")
        # An app session proves itself with a fresh app-key assertion before it may start a call.
        self.kit.repo.sessions[signed_in.sid] = signed_in.session.model_copy(
            update={"client": client, "passkey_at": self.kit.clock()})
        self.headers = signed_in.bearer
        verifier = self.kit.verifier
        if not record_stored:  # the verifier still names the caller, but the store holds no record of its session
            del self.kit.repo.sessions[signed_in.sid]
            verifier = signed_in_verifier("usr-1", "acc-1")
            self.headers = AUTH
        passkeys = PasskeyService(self.kit.repo, MagicMock(), self.store, self.kit.notices, clock=self.kit.clock)
        agent = MagicMock()
        agent.session_config = AsyncMock(return_value={"instructions": "you are Lelik", "tools": []})
        app = Quart(__name__)
        app.register_blueprint(create_voice_web_call_blueprint(
            cabinet_sessions=verifier,
            call_setup=VoiceCallSetupService(self.store, AsyncMock(), AsyncMock(return_value=agent),
                                             digest_key=DIGEST_KEY),
            media_room=self.room, ephemeral_store=self.store, relay_base_url=RELAY, cipher=self.cipher,
            digest_key=DIGEST_KEY, user_repo=self.users, passkeys=passkeys))
        self.client = app.test_client()

    async def start(self, **extra):
        return await self.client.post("/api/voice/web-call", json={"sdp": "OFFER", "mid": "0", **extra},
                                      headers=self.headers)


async def test_a_web_session_with_the_switch_on_gets_no_flag_and_no_ticket_field():
    w = SessionWorld(SessionClient.WEB)
    await w.seed(True)
    resp = await w.start()
    body = await resp.get_json()
    assert resp.status_code == 201 and "send_location_at_start" not in body
    assert LOCATION_AT_START_FIELD not in await w.ticket_record(body["call_id"])


async def test_an_app_session_with_the_switch_on_gets_the_flag_and_the_ticket_field():
    w = SessionWorld(SessionClient.APP)
    await w.seed(True)
    resp = await w.start()
    body = await resp.get_json()
    assert resp.status_code == 201 and body["send_location_at_start"] is True
    assert (await w.ticket_record(body["call_id"]))[LOCATION_AT_START_FIELD] is True


async def test_an_app_session_in_a_tutor_call_gets_neither():
    # An interpreter call gets both now (the place it learns sets the default pair's other language):
    # test_an_interpreter_app_call_with_the_switch_on_gets_the_flag.
    w = SessionWorld(SessionClient.APP)
    await w.seed(True)
    resp = await w.start(mode="tutor")
    body = await resp.get_json()
    assert resp.status_code == 201 and "send_location_at_start" not in body
    assert LOCATION_AT_START_FIELD not in await w.ticket_record(body["call_id"])


async def test_an_app_session_with_the_switch_off_gets_neither():
    w = SessionWorld(SessionClient.APP)
    await w.seed(False)
    resp = await w.start()
    body = await resp.get_json()
    assert resp.status_code == 201 and "send_location_at_start" not in body
    assert LOCATION_AT_START_FIELD not in await w.ticket_record(body["call_id"])


async def test_a_session_with_no_stored_record_gets_neither():
    w = SessionWorld(SessionClient.APP, record_stored=False)
    await w.seed(True)
    resp = await w.start()
    body = await resp.get_json()
    assert resp.status_code == 201 and "send_location_at_start" not in body
    assert LOCATION_AT_START_FIELD not in await w.ticket_record(body["call_id"])


# ------------------------------------------------- the interpreter call: the position flag and the default pair

from src.domain.voice_language_pair import INTERPRETER_LANGUAGES_FIELD  # noqa: E402


class InterpreterWorld(SessionWorld):
    """`SessionWorld` with the language service wired, as the main service wires it."""

    def __init__(self, client: SessionClient, ui_language: str = "en"):
        super().__init__(client)
        agent = MagicMock()
        agent.session_config = AsyncMock(return_value={"instructions": "you are the interpreter", "tools": []})
        app = Quart(__name__)
        app.register_blueprint(create_voice_web_call_blueprint(
            cabinet_sessions=self.kit.verifier,
            call_setup=VoiceCallSetupService(self.store, AsyncMock(), AsyncMock(return_value=agent),
                                             digest_key=DIGEST_KEY),
            media_room=self.room, ephemeral_store=self.store, relay_base_url=RELAY, cipher=self.cipher,
            digest_key=DIGEST_KEY, user_repo=self.users,
            passkeys=PasskeyService(self.kit.repo, MagicMock(), self.store, self.kit.notices, clock=self.kit.clock),
            language_service=SimpleNamespace(resolve_ui_language=AsyncMock(return_value=ui_language))))
        self.client = app.test_client()

    async def set_pair(self, mine, target) -> None:
        user = await self.users.get_user("usr-1")
        user.config.interpreter_my_language, user.config.interpreter_target_language = mine, target
        await self.users.update_user_fields(
            user, ("config.interpreter_my_language", "config.interpreter_target_language"))


async def test_an_interpreter_app_call_with_the_switch_on_gets_the_flag():
    w = InterpreterWorld(SessionClient.APP)
    await w.seed(True)
    body = await (await w.start(mode="interpreter")).get_json()
    assert body["send_location_at_start"] is True
    assert (await w.ticket_record(body["call_id"]))[LOCATION_AT_START_FIELD] is True


async def test_the_ticket_carries_the_cabinet_pair():
    w = InterpreterWorld(SessionClient.WEB)
    await w.seed(False)
    await w.set_pair("en", "de")
    body = await (await w.start(mode="interpreter")).get_json()
    assert (await w.ticket_record(body["call_id"]))[INTERPRETER_LANGUAGES_FIELD] == {"mine": "en", "target": "de"}


async def test_an_unset_cabinet_language_falls_back_to_the_conversation_language():
    w = InterpreterWorld(SessionClient.WEB, ui_language="en")
    await w.seed(False)
    body = await (await w.start(mode="interpreter")).get_json()
    assert (await w.ticket_record(body["call_id"]))[INTERPRETER_LANGUAGES_FIELD] == {"mine": "en", "target": None}


@pytest.mark.parametrize("mode", ["lelik", "tutor"])
async def test_only_an_interpreter_call_carries_the_pair(mode):
    w = InterpreterWorld(SessionClient.APP)
    await w.seed(True)
    await w.set_pair("en", "de")
    body = await (await w.start(mode=mode)).get_json()
    assert INTERPRETER_LANGUAGES_FIELD not in await w.ticket_record(body["call_id"])
