"""Linking a new chat account or phone number in the Cabinet (CABINET_DEVICE_SESSIONS_RFC §7.3, §7.7): the link needs a
fresh proof on the caller's own session (a passkey assertion, or a Google sign-in, under five minutes), and, for a user
with a facts PIN, open facts on that session; a refusal links nothing and sends nothing, a link sends one chat notice
with the time and no id.

The routes run behind the real Cabinet gate over `PinLockWorld` (the real device sessions, facts PIN and notification
service posting to recording channels in English) and the real user repository on the evaluating Firestore fake; the
facts PIN routes sit on the same app, so an unlock is the Cabinet's own. The Twilio Verify client is a recording
stand-in at its boundary. The cast is `PinLockWorld`'s: `user-alex` (`acct-alex`), PIN `0001`.
"""
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import List, Tuple

import pytest
from quart import Quart

from src.adapters.firestore_account_repo import FirestoreAccountRepository
from src.adapters.firestore_user_repo import FirestoreUserRepository
from src.composition.connector_registry import ConnectorRegistry
from src.domain.billing import AccountTier, BillingAccount
from src.domain.device_session import SessionAuthKind, SessionRevokeReason
from src.domain.ui_messages import UIMessage
from src.domain.user import UserProfile
from src.services.channel_link_service import ChannelLinkService
from src.services.session_service import SessionService
from src.web.cabinet_auth import CabinetSessionVerifier
from src.web.facts_pin_app import create_facts_pin_blueprint
from src.web.user_cabinet_app import create_user_cabinet_blueprint
from tests.support.firestore_eval import EvalDb, eval_transactions
from tests.support.pin_lock_world import PIN, SECRET, PinLockWorld, en

ALEX = UserProfile(user_id="user-alex", external_user_id="firebase|alex", email="alex@example.com",
                   display_name="Alex", account_id="acct-alex")
ACCOUNT = BillingAccount(account_id="acct-alex", tier=AccountTier.FAMILY, iam_policy={"user-alex": "owner"})
PHONE_NUMBER = "+15550112"
USERS, ACCOUNTS = "users", "accounts"

# (route, body, platform key, platform name in the notice): the two chat links of the Settings row.
CHAT_LINKS = [
    ("/api/user/link-telegram", {"telegram_user_id": "555"}, "telegram", "Telegram"),
    ("/api/user/link-platform", {"platform": "slack", "platform_user_id": "U0ALEX01"}, "slack", "Slack"),
]
CHAT_IDS = ["telegram", "slack"]


class RecordingVerify:
    """Twilio Verify at its boundary: every code check is recorded and approved."""

    def __init__(self) -> None:
        self.checks: List[Tuple[str, str]] = []
        self.verification_checks = SimpleNamespace(create=self._check)

    def _check(self, to: str, code: str):
        self.checks.append((to, code))
        return SimpleNamespace(status="approved")


class Site:
    def __init__(self) -> None:
        self.world = PinLockWorld()
        self.world.clock.now = datetime.now(timezone.utc)    # the gate verifies a JWT's `exp` against the real time
        self.db = EvalDb()
        env = SimpleNamespace(domain_users_collection=USERS, is_production=False)
        self.accounts = FirestoreAccountRepository(self.db, ACCOUNTS)
        self.users = FirestoreUserRepository(self.db, env, self.accounts)
        self.verify = RecordingVerify()
        verifier = CabinetSessionVerifier(SessionService(secret_key=SECRET), self.world.device_sessions)
        links = ChannelLinkService(self.world.devices, self.world.service, self.world.notifier, clock=self.world.clock)
        app = Quart("cabinet_channel_link")
        app.register_blueprint(create_facts_pin_blueprint(verifier, self.world.service, self.world.device_sessions))
        app.register_blueprint(create_user_cabinet_blueprint(
            invite_service=None, cabinet_sessions=verifier, user_repo=self.users, fact_repo=None,
            embedding_service=None, twilio_verify_client=self.verify, connectors=ConnectorRegistry(),
            channel_links=links))
        self.client = app.test_client()

    async def seed(self) -> None:
        await self.world.seed()
        await self.accounts.create_account(BillingAccount(account_id="acct-alex", iam_policy={"user-alex": "owner"}))
        await self.users.create_user(UserProfile(user_id="user-alex", account_id="acct-alex", email="alex@example.com"))

    async def sign_in(self, sid: str = "sid-1", auth_kind: SessionAuthKind = SessionAuthKind.GOOGLE) -> dict:
        session = await self.world.add_session(sid, auth_kind=auth_kind)
        return {"Authorization": f"Bearer {self.world.device_sessions.mint_access(session, ALEX, ACCOUNT)}"}

    async def link(self, auth: dict, route: str, body: dict):
        return await self.client.post(route, headers=auth, json=body)

    async def link_phone(self, auth: dict):
        return await self.client.post("/api/user/verify-phone-otp", headers=auth,
                                      json={"phone_number": PHONE_NUMBER, "code": "123456"})

    def identities(self) -> dict:
        return self.db.collection(USERS).docs["user-alex"].get("platform_identities", {})

    def link_notices(self) -> List[str]:
        return [text for _, _, text in self.world.sent if " linked, " in text]

    def notice_time(self) -> str:
        return self.world.clock.now.strftime("%Y-%m-%d %H:%M UTC")


@pytest.fixture(autouse=True)
def _transactions():
    with eval_transactions():
        yield


@pytest.fixture
async def site():
    s = Site()
    await s.seed()
    return s


def _chat(platform: str):
    return next(link for link in CHAT_LINKS if link[2] == platform)


# ---------------------------------------------------------------- the fresh proof

@pytest.mark.parametrize("platform", CHAT_IDS)
async def test_a_google_sign_in_just_now_links_and_sends_one_notice_with_the_time_and_no_id(site, platform):
    route, body, key, name = _chat(platform)
    alex = await site.sign_in()
    resp = await site.link(alex, route, body)
    assert resp.status_code == 200
    assert key in site.identities()
    assert site.link_notices() == [en(UIMessage.CHAT_ACCOUNT_LINKED_NOTICE, platform=name, time=site.notice_time())]
    assert all(value not in site.link_notices()[0] for value in body.values() if value != "slack")


@pytest.mark.parametrize("platform", CHAT_IDS)
async def test_a_google_sign_in_under_five_minutes_old_still_links(site, platform):
    route, body, key, _ = _chat(platform)
    alex = await site.sign_in()
    site.world.clock.advance(minutes=4)
    assert (await site.link(alex, route, body)).status_code == 200
    assert key in site.identities()


@pytest.mark.parametrize("platform", CHAT_IDS)
async def test_a_stale_google_sign_in_is_refused_with_the_passkey_answer_and_links_nothing(site, platform):
    route, body, _, _ = _chat(platform)
    alex = await site.sign_in()
    site.world.clock.advance(minutes=6)
    resp = await site.link(alex, route, body)
    assert resp.status_code == 400
    assert await resp.get_json() == {"error": "passkey_required"}
    assert site.identities() == {}
    assert site.link_notices() == []


@pytest.mark.parametrize("platform", CHAT_IDS)
async def test_a_fresh_passkey_assertion_on_a_stale_session_links(site, platform):
    route, body, key, _ = _chat(platform)
    alex = await site.sign_in()
    site.world.clock.advance(minutes=30)
    assert await site.world.devices.record_passkey_assertion("sid-1", "user-alex", site.world.clock.now)
    assert (await site.link(alex, route, body)).status_code == 200
    assert key in site.identities()


async def test_a_passkey_assertion_older_than_five_minutes_is_refused(site):
    route, body, _, _ = _chat("telegram")
    alex = await site.sign_in(auth_kind=SessionAuthKind.PASSKEY)
    assert await site.world.devices.record_passkey_assertion("sid-1", "user-alex", site.world.clock.now)
    site.world.clock.advance(minutes=6)
    resp = await site.link(alex, route, body)
    assert resp.status_code == 400 and (await resp.get_json())["error"] == "passkey_required"
    assert site.identities() == {}


async def test_the_proof_of_another_session_of_the_user_does_not_count(site):
    route, body, _, _ = _chat("telegram")
    alex = await site.sign_in("sid-1")
    site.world.clock.advance(minutes=6)
    await site.sign_in("sid-2")                                   # a fresh Google sign-in on another device
    resp = await site.link(alex, route, body)
    assert resp.status_code == 400
    assert site.identities() == {}


# ---------------------------------------------------------------- the facts PIN

@pytest.mark.parametrize("platform", CHAT_IDS)
async def test_with_a_pin_and_closed_facts_the_link_is_refused_with_the_guards_answer(site, platform):
    route, body, _, _ = _chat(platform)
    await site.world.set_pin()
    alex = await site.sign_in()
    resp = await site.link(alex, route, body)
    assert resp.status_code == 403
    assert await resp.get_json() == {"error": "facts_locked"}
    assert site.identities() == {}
    assert site.link_notices() == []


@pytest.mark.parametrize("platform", CHAT_IDS)
async def test_after_the_cabinet_unlock_the_link_goes_through(site, platform):
    route, body, key, name = _chat(platform)
    await site.world.set_pin()
    alex = await site.sign_in()
    assert (await site.link(alex, route, body)).status_code == 403
    assert (await site.client.post("/api/user/facts-pin/unlock", headers=alex, json={"pin": PIN})).status_code == 200
    assert (await site.link(alex, route, body)).status_code == 200
    assert key in site.identities()
    assert site.link_notices() == [en(UIMessage.CHAT_ACCOUNT_LINKED_NOTICE, platform=name, time=site.notice_time())]


async def test_the_proof_is_asked_before_the_pin(site):
    route, body, _, _ = _chat("telegram")
    await site.world.set_pin()
    alex = await site.sign_in()
    site.world.clock.advance(minutes=6)
    resp = await site.link(alex, route, body)
    assert resp.status_code == 400 and (await resp.get_json())["error"] == "passkey_required"


async def test_an_unlock_does_not_stand_in_for_the_fresh_proof(site):
    route, body, _, _ = _chat("telegram")
    await site.world.set_pin()
    alex = await site.sign_in()
    assert (await site.client.post("/api/user/facts-pin/unlock", headers=alex, json={"pin": PIN})).status_code == 200
    site.world.clock.advance(minutes=6)                            # the unlock lasts 15 minutes, the proof five
    resp = await site.link(alex, route, body)
    assert resp.status_code == 400 and (await resp.get_json())["error"] == "passkey_required"
    assert site.identities() == {}


# ---------------------------------------------------------------- the phone code check

async def test_a_phone_link_with_a_fresh_proof_checks_the_code_links_and_sends_the_phone_notice(site):
    alex = await site.sign_in()
    resp = await site.link_phone(alex)
    assert resp.status_code == 200
    assert site.verify.checks == [(PHONE_NUMBER, "123456")]
    assert site.identities() == {"phone": PHONE_NUMBER}
    assert site.link_notices() == [en(UIMessage.PHONE_NUMBER_LINKED_NOTICE, time=site.notice_time())]
    assert PHONE_NUMBER not in site.link_notices()[0]


async def test_a_phone_link_without_a_fresh_proof_is_refused_before_the_code_is_spent(site):
    alex = await site.sign_in()
    site.world.clock.advance(minutes=6)
    resp = await site.link_phone(alex)
    assert resp.status_code == 400 and (await resp.get_json())["error"] == "passkey_required"
    assert site.verify.checks == []
    assert site.identities() == {} and site.link_notices() == []


async def test_a_phone_link_with_closed_facts_is_refused_before_the_code_is_spent(site):
    await site.world.set_pin()
    alex = await site.sign_in()
    resp = await site.link_phone(alex)
    assert resp.status_code == 403 and (await resp.get_json())["error"] == "facts_locked"
    assert site.verify.checks == []
    assert site.identities() == {} and site.link_notices() == []


# ---------------------------------------------------------------- the service's edges

class _RaisingFactsPin:
    async def facts_open(self, user_id: str, account_id: str, sid: str) -> bool:
        raise RuntimeError("store down")


class _RaisingNotices:
    async def notify_ui_notice(self, *args, **kwargs) -> bool:
        raise RuntimeError("channel down")


async def test_a_failed_pin_read_counts_as_closed():
    world = PinLockWorld()
    await world.add_session("sid-1")
    links = ChannelLinkService(world.devices, _RaisingFactsPin(), world.notifier, clock=world.clock)
    refusal = await links.refusal("user-alex", "acct-alex", "sid-1")
    assert refusal is not None and refusal.value == "facts_locked"


async def test_an_unknown_or_foreign_or_revoked_session_has_no_proof():
    world = PinLockWorld()
    await world.add_session("sid-1")
    await world.add_session("sid-other", user_id="user-other")
    links = ChannelLinkService(world.devices, world.service, world.notifier, clock=world.clock)
    assert (await links.refusal("user-alex", "acct-alex", "sid-1")) is None                # the positive control
    assert (await links.refusal("user-alex", "acct-alex", "sid-none")).value == "passkey_required"
    assert (await links.refusal("user-alex", "acct-alex", "sid-other")).value == "passkey_required"
    await world.device_sessions.revoke("user-alex", "sid-1", SessionRevokeReason.LOGOUT)
    assert (await links.refusal("user-alex", "acct-alex", "sid-1")).value == "passkey_required"


async def test_a_failed_notice_never_fails_the_link():
    world = PinLockWorld()
    links = ChannelLinkService(world.devices, world.service, _RaisingNotices(), clock=world.clock)
    await links.announce("user-alex", "acct-alex", "telegram")          # logged, not raised
