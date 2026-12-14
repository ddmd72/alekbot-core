"""A new sign-in replaces the session it makes redundant, and the list retires duplicates that already exist
(CABINET_DEVICE_SESSIONS_RFC §7.5, amended 2026-12-14). Identity is the stored label and the client; Alex's phone and
Mac are the cast."""
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

from src.domain.billing import AccountTier, BillingAccount
from src.domain.device_session import SessionAuthKind, SessionClient, SessionRevokeReason
from src.domain.device_session_policy import RefreshOutcome
from src.domain.user import UserProfile
from src.services.device_session_service import DeviceSessionService
from src.services.session_service import SessionService
from tests.support.device_session_repo import FakeDeviceSessionRepository

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
ALEX = UserProfile(user_id="user-alex", external_user_id="firebase|alex", email="alex@example.com",
                   display_name="Alex", account_id="acct-alex")
ACCOUNT = BillingAccount(account_id="acct-alex", tier=AccountTier.FAMILY, iam_policy={"user-alex": "owner"})
OTHER = UserProfile(user_id="user-other", external_user_id="firebase|other", email="other@example.com",
                    display_name="Other", account_id="acct-other")
IPHONE, MAC = "iPhone — Safari", "Mac — Chrome"


class World:
    def __init__(self) -> None:
        self.now = T0
        self.repo = FakeDeviceSessionRepository()
        self.notifications = AsyncMock()
        self.notifications.notify_ui_notice.return_value = True
        counter = iter(range(1, 1000))
        self.service = DeviceSessionService(
            self.repo, SessionService(secret_key="test-secret-key-must-be-32-characters-minimum"), self.notifications,
            clock=lambda: self.now, new_sid=lambda: f"sid-{next(counter)}", new_secret=lambda: f"secret-{next(counter)}")

    async def sign_in(self, label=IPHONE, *, kind=SessionAuthKind.PASSKEY, client=SessionClient.WEB, user=ALEX):
        session, _, secret = await self.service.start(user, ACCOUNT, label=label, platform_hint="x", auth_kind=kind,
                                                      client=client)
        return session, secret

    def seen(self, sid: str, age: timedelta) -> None:
        self.repo.sessions[sid] = self.repo.sessions[sid].model_copy(update={"last_seen_at": T0 - age})

    def live(self, user_id: str = "user-alex") -> set:
        return {s.sid for s in self.repo.sessions.values() if s.user_id == user_id and s.revoked_at is None}


async def test_a_second_passkey_sign_in_of_the_same_device_revokes_the_first():
    w = World()
    first, secret = await w.sign_in()
    w.now += timedelta(days=3)
    second, _ = await w.sign_in()

    assert w.live() == {second.sid}
    old = w.repo.sessions[first.sid]
    assert old.revoke_reason is SessionRevokeReason.SUPERSEDED
    w.notifications.notify_ui_notice.assert_not_called()           # no notice for a superseded session or a passkey
    assert not await w.service.is_live(first.sid)
    result = await w.service.refresh(first.sid, secret, ALEX, ACCOUNT)
    assert result.outcome is RefreshOutcome.DEAD and result.access_token is None


async def test_a_different_label_is_kept():
    w = World()
    phone, _ = await w.sign_in(IPHONE)
    mac, _ = await w.sign_in(MAC)
    assert w.live() == {phone.sid, mac.sid}


async def test_a_different_client_is_kept():
    w = World()
    web, _ = await w.sign_in(IPHONE)
    app, _ = await w.sign_in(IPHONE, kind=SessionAuthKind.APP_KEY, client=SessionClient.APP)
    assert w.live() == {web.sid, app.sid}


async def test_another_users_session_with_the_same_label_is_kept():
    w = World()
    theirs, _ = await w.sign_in(IPHONE, user=OTHER)
    mine, _ = await w.sign_in(IPHONE)
    assert w.live("user-other") == {theirs.sid} and w.live() == {mine.sid}


async def test_the_list_keeps_the_most_recently_active_of_each_identity():
    w = World()
    # Duplicates that predate the rule: stored directly, as the old sign-in path left them.
    sessions = [await w.sign_in(IPHONE) for _ in range(3)]
    mac, _ = await w.sign_in(MAC)
    for s, _secret in sessions:                      # `start` retired the earlier ones; bring them back live
        w.repo.sessions[s.sid] = w.repo.sessions[s.sid].model_copy(update={"revoked_at": None, "revoke_reason": None})
    ids = [s.sid for s, _ in sessions]
    w.seen(ids[0], timedelta(days=9))
    w.seen(ids[1], timedelta(days=3))                # the most recent of the three
    w.seen(ids[2], timedelta(days=13))

    listed = await w.service.list_for_user("user-alex")

    assert {s.sid for s in listed} == {ids[1], mac.sid}
    assert w.live() == {ids[1], mac.sid}
    assert w.repo.sessions[ids[0]].revoke_reason is SessionRevokeReason.SUPERSEDED
    assert await w.service.list_for_user("user-alex") == listed    # idempotent


async def test_the_list_never_retires_the_callers_own_session():
    w = World()
    a, _ = await w.sign_in(IPHONE)
    b, _ = await w.sign_in(IPHONE)
    for s in (a, b):
        w.repo.sessions[s.sid] = w.repo.sessions[s.sid].model_copy(update={"revoked_at": None, "revoke_reason": None})
    w.seen(a.sid, timedelta(days=5))                 # the caller's session is the stale one

    listed = await w.service.list_for_user("user-alex", keep_sid=a.sid)

    assert [s.sid for s in listed] == [a.sid]


class FlakyRepo(FakeDeviceSessionRepository):
    """The twin, which raises on demand: `fail_revoke` (sids whose revoke raises) and `fail_list`."""

    def __init__(self) -> None:
        super().__init__()
        self.fail_revoke: set = set()
        self.fail_list = False

    async def revoke(self, sid, reason, now):
        if sid in self.fail_revoke:
            raise RuntimeError("revoke unavailable")
        return await super().revoke(sid, reason, now)

    async def list_for_user(self, user_id):
        if self.fail_list:
            raise RuntimeError("list unavailable")
        return await super().list_for_user(user_id)


def _flaky_world() -> World:
    w = World()
    w.repo = FlakyRepo()
    w.service._repo = w.repo
    return w


async def test_a_failed_revoke_at_sign_in_leaves_the_duplicate_live_and_the_sign_in_succeeds(caplog):
    w = _flaky_world()
    first, _ = await w.sign_in()
    w.repo.fail_revoke.add(first.sid)

    second, _ = await w.sign_in()

    assert w.live() == {first.sid, second.sid}
    assert "Superseded device session not revoked" in caplog.text


async def test_a_failed_list_at_sign_in_still_starts_the_session_and_revokes_nothing(caplog):
    w = _flaky_world()
    first, _ = await w.sign_in()
    w.repo.fail_list = True

    second, _ = await w.sign_in()

    assert w.live() == {first.sid, second.sid}
    assert "Superseded sessions not listed" in caplog.text


async def test_a_failed_revoke_in_the_list_cleanup_keeps_that_session_and_cleans_the_rest():
    w = _flaky_world()
    sessions = [(await w.sign_in(IPHONE))[0] for _ in range(3)]
    for s in sessions:
        w.repo.sessions[s.sid] = w.repo.sessions[s.sid].model_copy(update={"revoked_at": None, "revoke_reason": None})
    a, b, c = (s.sid for s in sessions)
    w.seen(a, timedelta(days=1))                     # the keeper
    w.seen(b, timedelta(days=5))
    w.seen(c, timedelta(days=7))
    w.repo.fail_revoke.add(b)

    listed = await w.service.list_for_user("user-alex")

    assert {s.sid for s in listed} == {a, b}
    assert w.live() == {a, b}
