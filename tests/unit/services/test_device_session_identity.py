"""A device is its device cookie (or its app key), never its label: a new sign-in retires only the sessions of the same
`device_key`, a session left unused for `IDLE_TTL` ends, only a device the user never had before is announced, the
sign-in's city and country are named in the user's language without the address being kept, and the screen gives the
session a model hint once (CABINET_DEVICE_SESSIONS_RFC, delta 2026-12-14). The user's Macs are the cast."""
import asyncio
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple

import pytest

from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.domain.billing import AccountTier, BillingAccount
from src.domain.device_session import SessionAuthKind, SessionClient, SessionRevokeReason
from src.domain.device_session_policy import (
    DISTRUST_END_REASONS, TRUSTED_END_REASONS, DeviceSessionPolicy, RefreshOutcome, app_device_key_of, device_key_of,
)
from src.domain.language import LanguageCode
from src.domain.sign_in_place import SignInPlace
from src.domain.ui_messages import UIMessage
from src.domain.user import UserBotConfig, UserProfile
from src.ports.geo_locator_port import GeoLocatorPort
from src.services import device_session_service as service_module
from src.services.device_session_service import DeviceSessionService
from src.services.session_service import SessionService
from tests.support.device_session_repo import FakeDeviceSessionRepository

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
ADDRESS = "11.1.1.7"


def _user(user_id: str = "user-1", language: Optional[LanguageCode] = None) -> UserProfile:
    return UserProfile(user_id=user_id, external_user_id=f"firebase|{user_id}", email=f"{user_id}@example.com",
                       display_name="User", account_id=f"acct-{user_id}",
                       config=UserBotConfig(preferred_language=language))


ALEX = _user()
OTHER = _user("user-kim")
ACCOUNT = BillingAccount(account_id="acct-user-1", tier=AccountTier.FAMILY, iam_policy={"user-1": "owner"})
MAC, IPHONE = "Mac — Chrome", "iPhone — Safari"
FIRST_MAC, SECOND_MAC = device_key_of("cookie-of-the-office-mac-aaaaaaaaaaaaaaaaaaaa"), device_key_of(
    "cookie-of-the-home-mac-bbbbbbbbbbbbbbbbbbbbbbb")


class RenderedNotices:
    """`UserNotificationService` as the sign-in notice uses it, rendering the real English strings: records each
    posted notice as its final text."""

    def __init__(self) -> None:
        self._strings = FileLocalizationAdapter()
        self.sent: List[Tuple[str, str]] = []

    def _render(self, message: UIMessage, fields: dict) -> str:
        return self._strings.get_ui_string(LanguageCode.EN, message).format(**fields)

    async def ui_text(self, user_id: str, message: UIMessage, **fields: str) -> str:
        return self._render(message, fields)

    async def notify_ui_notice(self, user_id: str, account_id: str, message: UIMessage, **fields: str) -> bool:
        self.sent.append((user_id, self._render(message, fields)))
        return True


class RecordingLocator(GeoLocatorPort):
    def __init__(self, answer: Optional[SignInPlace] = SignInPlace("Springfield", "Portugal"), *,
                 error: Optional[Exception] = None, delay: float = 0.0) -> None:
        self.answer, self.error, self.delay = answer, error, delay
        self.calls: List[Tuple[str, str]] = []

    async def locate(self, address: str, language: str) -> Optional[SignInPlace]:
        self.calls.append((address, language))
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return self.answer


class World:
    def __init__(self, geo: Optional[GeoLocatorPort] = None) -> None:
        self.now = T0
        self.repo = FakeDeviceSessionRepository()
        self.notices = RenderedNotices()
        counter = iter(range(1, 1000))
        self.service = DeviceSessionService(
            self.repo, SessionService(secret_key="test-secret-key-must-be-32-characters-minimum"), self.notices,
            clock=lambda: self.now, new_sid=lambda: f"sid-{next(counter)}", new_secret=lambda: f"secret-{next(counter)}",
            geo=geo)

    async def sign_in(self, device_key: Optional[str], label: str = MAC, *, kind=SessionAuthKind.PASSKEY,
                      client=SessionClient.WEB, user=ALEX, address: Optional[str] = None):
        session, _, secret = await self.service.start(user, ACCOUNT, label=label, platform_hint="x", auth_kind=kind,
                                                      client=client, address=address, device_key=device_key)
        return session, secret

    def idle_for(self, sid: str, age: timedelta) -> None:
        self.repo.sessions[sid] = self.repo.sessions[sid].model_copy(update={"last_seen_at": self.now - age})

    def live(self, user_id: str = "user-1") -> set:
        return {s.sid for s in self.repo.sessions.values() if s.user_id == user_id and s.revoked_at is None}


class TestDeviceIdentity:

    async def test_two_macs_with_the_same_label_and_different_cookies_both_stay_live(self):
        w = World()
        office, _ = await w.sign_in(FIRST_MAC)
        home, _ = await w.sign_in(SECOND_MAC)
        assert w.live() == {office.sid, home.sid}
        assert [s.sid for s in await w.service.list_for_user("user-1")] == [office.sid, home.sid]

    async def test_the_same_cookie_signing_in_again_supersedes_its_old_session(self):
        w = World()
        first, secret = await w.sign_in(FIRST_MAC)
        other, _ = await w.sign_in(SECOND_MAC)
        w.now += timedelta(days=3)
        second, _ = await w.sign_in(FIRST_MAC)

        assert w.live() == {other.sid, second.sid}
        assert w.repo.sessions[first.sid].revoke_reason is SessionRevokeReason.SUPERSEDED
        result = await w.service.refresh(first.sid, secret, ALEX, ACCOUNT)
        assert result.outcome is RefreshOutcome.DEAD and result.access_token is None

    async def test_another_users_session_of_the_same_cookie_is_kept(self):
        w = World()
        theirs, _ = await w.sign_in(FIRST_MAC, user=OTHER)
        mine, _ = await w.sign_in(FIRST_MAC)
        assert w.live("user-kim") == {theirs.sid} and w.live() == {mine.sid}

    async def test_a_sign_in_without_a_device_identity_supersedes_nothing(self):
        # the native exchange: an app session with no app key behind it
        w = World()
        first, _ = await w.sign_in(None, IPHONE, kind=SessionAuthKind.GOOGLE, client=SessionClient.APP)
        second, _ = await w.sign_in(None, IPHONE, kind=SessionAuthKind.GOOGLE, client=SessionClient.APP)
        assert w.live() == {first.sid, second.sid}

    async def test_the_same_app_install_supersedes_its_old_app_session_and_another_install_does_not(self):
        w = World()
        phone = app_device_key_of("install-of-the-iphone")
        old, _ = await w.sign_in(phone, IPHONE, kind=SessionAuthKind.APP_KEY, client=SessionClient.APP)
        tablet, _ = await w.sign_in(app_device_key_of("install-of-the-ipad"), IPHONE, kind=SessionAuthKind.APP_KEY,
                                    client=SessionClient.APP)
        new, _ = await w.sign_in(phone, IPHONE, kind=SessionAuthKind.APP_KEY, client=SessionClient.APP)
        assert w.live() == {tablet.sid, new.sid}
        assert w.repo.sessions[old.sid].revoke_reason is SessionRevokeReason.SUPERSEDED

    async def test_a_superseded_session_drops_out_of_the_gate_at_once(self):
        w = World()
        first, _ = await w.sign_in(FIRST_MAC)
        assert await w.service.is_live(first.sid)                 # the gate's cache now holds it live
        await w.sign_in(FIRST_MAC)
        assert not await w.service.is_live(first.sid)

    async def test_a_web_and_an_app_session_on_one_phone_are_both_kept(self):
        w = World()
        web, _ = await w.sign_in(device_key_of("cookie-of-the-iphone-browser-eeeeeeeeeeeee"), IPHONE)
        app, _ = await w.sign_in(app_device_key_of("install-of-the-iphone"), "iPhone — Lelik app",
                                 kind=SessionAuthKind.APP_KEY, client=SessionClient.APP)
        assert w.live() == {web.sid, app.sid}

    def test_a_cookie_and_an_app_install_with_the_same_text_are_different_devices(self):
        assert device_key_of("same-text") != app_device_key_of("same-text")

    async def test_the_raw_cookie_is_never_stored(self):
        raw = "the-raw-device-cookie-value-cccccccccccccccc"
        w = World()
        session, _ = await w.sign_in(device_key_of(raw))
        assert raw not in repr(w.repo.sessions[session.sid].model_dump())
        assert w.repo.sessions[session.sid].device_key == device_key_of(raw)


class TestIdleEnd:

    async def test_a_session_idle_15_days_is_revoked_as_idle_on_list_and_its_refresh_fails(self):
        w = World()
        idle, secret = await w.sign_in(FIRST_MAC)
        kept, _ = await w.sign_in(SECOND_MAC)
        w.now += timedelta(days=20)
        w.idle_for(idle.sid, timedelta(days=15))
        w.idle_for(kept.sid, timedelta(days=13))

        assert [s.sid for s in await w.service.list_for_user("user-1")] == [kept.sid]
        assert w.repo.sessions[idle.sid].revoke_reason is SessionRevokeReason.IDLE
        assert w.repo.sessions[kept.sid].revoked_at is None
        result = await w.service.refresh(idle.sid, secret, ALEX, ACCOUNT)
        assert result.outcome is RefreshOutcome.DEAD

    async def test_a_session_idle_13_days_still_refreshes(self):
        w = World()
        session, secret = await w.sign_in(FIRST_MAC)
        w.now += timedelta(days=13)
        result = await w.service.refresh(session.sid, secret, ALEX, ACCOUNT)
        assert result.outcome is not RefreshOutcome.DEAD and result.access_token

    def test_the_idle_end_is_fourteen_days(self):
        assert DeviceSessionPolicy.IDLE_TTL == timedelta(days=14)

    async def test_a_failed_idle_revoke_is_logged_skips_only_that_session_and_none_is_listed(self, monkeypatch, caplog):
        w = World()
        stuck, _ = await w.sign_in(FIRST_MAC)             # listed first (oldest): its failure comes before the other
        other, _ = await w.sign_in(SECOND_MAC)
        w.now += timedelta(days=15)
        revoke = w.repo.revoke

        async def refuse_one(sid, reason, now):
            if sid == stuck.sid:
                raise RuntimeError("store down")
            return await revoke(sid, reason, now)

        monkeypatch.setattr(w.repo, "revoke", refuse_one)
        assert await w.service.list_for_user("user-1") == []
        assert w.repo.sessions[stuck.sid].revoked_at is None
        assert w.repo.sessions[other.sid].revoke_reason is SessionRevokeReason.IDLE
        assert "Device session not revoked as idle" in caplog.text


class TestStoreFailuresNeverFailTheSignIn:

    async def test_a_failed_supersede_revoke_leaves_the_old_session_live_and_the_sign_in_succeeds(self, monkeypatch,
                                                                                                  caplog):
        w = World()
        first, _ = await w.sign_in(FIRST_MAC)

        async def refuse(*args, **kwargs):
            raise RuntimeError("store down")

        monkeypatch.setattr(w.repo, "revoke", refuse)
        second, _ = await w.sign_in(FIRST_MAC)
        assert w.live() == {first.sid, second.sid}
        assert "Device session not revoked as superseded" in caplog.text

    async def test_a_failed_list_at_sign_in_still_starts_the_session_and_revokes_nothing(self, monkeypatch, caplog):
        w = World()
        first, _ = await w.sign_in(FIRST_MAC)

        async def refuse(user_id):
            raise RuntimeError("store down")

        monkeypatch.setattr(w.repo, "list_for_user", refuse)
        second, _ = await w.sign_in(FIRST_MAC)
        assert w.live() == {first.sid, second.sid}
        assert "Stored sessions not listed at sign-in" in caplog.text


class TestNewDeviceNotice:

    async def test_a_new_cookie_is_announced_once_with_its_line_and_place(self):
        w = World(RecordingLocator())
        await w.sign_in(FIRST_MAC, address=ADDRESS)
        assert w.notices.sent == [("user-1", "New sign-in: Mac · Chrome, Springfield, Portugal, just now. "
                                                "Not you? `$devices off` signs out everywhere.")]

    async def test_a_notice_without_a_place_names_the_device_only(self):
        w = World()
        await w.sign_in(FIRST_MAC)
        assert w.notices.sent == [("user-1", "New sign-in: Mac · Chrome, just now. "
                                                "Not you? `$devices off` signs out everywhere.")]

    async def test_the_notice_carries_the_model_hint_once_the_session_has_one(self):
        w = World()
        first, _ = await w.sign_in(FIRST_MAC)
        await w.service.annotate_screen("user-1", first.sid, width=1512, height=982, pixel_ratio=2, touch_points=0)
        await w.sign_in(SECOND_MAC)          # a new session has no hint yet: the notice names the label's words
        assert "Mac · Chrome" in w.notices.sent[1][1]

    async def test_a_known_cookie_is_not_announced_live_or_revoked(self):
        w = World()
        first, _ = await w.sign_in(FIRST_MAC)
        await w.service.revoke("user-1", first.sid, SessionRevokeReason.LOGOUT)
        await w.sign_in(FIRST_MAC)        # the cookie's earlier session is revoked: still a known device
        await w.sign_in(FIRST_MAC)        # and this one supersedes a live session
        assert len(w.notices.sent) == 1

    async def test_a_supersede_sends_no_notice(self):
        w = World()
        await w.sign_in(FIRST_MAC)
        w.notices.sent.clear()
        await w.sign_in(FIRST_MAC)
        assert w.notices.sent == []

    async def test_the_native_exchange_is_announced_and_the_app_key_sign_ins_of_that_install_are_not(self):
        w = World()
        await w.sign_in(None, IPHONE, kind=SessionAuthKind.GOOGLE, client=SessionClient.APP)
        phone = app_device_key_of("install-of-the-iphone")
        await w.sign_in(phone, IPHONE, kind=SessionAuthKind.APP_KEY, client=SessionClient.APP)
        await w.sign_in(phone, IPHONE, kind=SessionAuthKind.APP_KEY, client=SessionClient.APP)
        assert len(w.notices.sent) == 1 and w.notices.sent[0][1].startswith("New sign-in: iPhone · Lelik")

    @pytest.mark.parametrize("kind", [SessionAuthKind.GOOGLE, SessionAuthKind.PASSKEY])
    async def test_a_known_browser_is_not_announced_whichever_way_it_signs_in(self, kind):
        w = World()
        await w.sign_in(FIRST_MAC, kind=SessionAuthKind.PASSKEY)
        await w.sign_in(FIRST_MAC, kind=kind)
        assert len(w.notices.sent) == 1

    async def test_a_google_sign_in_of_a_new_browser_sends_exactly_one_notice(self):
        w = World()
        await w.sign_in(FIRST_MAC, kind=SessionAuthKind.GOOGLE)
        assert len(w.notices.sent) == 1

    async def test_a_native_exchange_without_an_app_key_is_announced_as_a_google_sign_in(self):
        w = World()
        await w.sign_in(None, IPHONE, kind=SessionAuthKind.GOOGLE, client=SessionClient.APP)
        await w.sign_in(None, IPHONE, kind=SessionAuthKind.GOOGLE, client=SessionClient.APP)
        assert len(w.notices.sent) == 2

    async def test_another_users_cookie_history_does_not_make_mine_known(self):
        w = World()
        await w.sign_in(FIRST_MAC, user=OTHER)
        await w.sign_in(FIRST_MAC)
        assert [user for user, _ in w.notices.sent] == ["user-kim", "user-1"]

    async def test_a_failed_read_of_earlier_sessions_still_signs_in_and_announces(self, monkeypatch):
        w = World()
        await w.sign_in(FIRST_MAC)

        async def refuse(user_id):
            raise RuntimeError("store down")

        monkeypatch.setattr(w.repo, "list_for_user", refuse)
        session, _ = await w.sign_in(FIRST_MAC)
        assert session.sid in w.repo.sessions and len(w.notices.sent) == 2


class TestADeviceEndedOutOfDistrustIsNoLongerKnown:
    """A session ended out of distrust does not keep its device known, so that device's next sign-in is announced
    again; an end that says nothing about trust (logout, supersede, idle) keeps it known."""

    async def test_after_devices_off_the_same_browser_is_announced_again(self):
        w = World()
        await w.sign_in(FIRST_MAC)
        await w.service.revoke_all("user-1", SessionRevokeReason.KILL_SWITCH)
        await w.sign_in(FIRST_MAC)
        assert len(w.notices.sent) == 2

    async def test_after_a_devices_list_removal_the_same_browser_is_announced_again(self):
        w = World()
        first, _ = await w.sign_in(FIRST_MAC)
        await w.service.revoke("user-1", first.sid, SessionRevokeReason.DEVICE_LIST)
        await w.sign_in(FIRST_MAC)
        assert len(w.notices.sent) == 2

    async def test_after_a_logout_the_same_browser_is_not_announced(self):
        w = World()
        first, _ = await w.sign_in(FIRST_MAC)
        await w.service.revoke("user-1", first.sid, SessionRevokeReason.LOGOUT)
        await w.sign_in(FIRST_MAC)
        assert len(w.notices.sent) == 1

    async def test_after_a_supersede_the_same_browser_is_not_announced(self):
        w = World()
        first, _ = await w.sign_in(FIRST_MAC)
        await w.sign_in(FIRST_MAC)                         # supersedes the first, silently
        await w.sign_in(FIRST_MAC)                         # and supersedes the second
        assert w.repo.sessions[first.sid].revoke_reason is SessionRevokeReason.SUPERSEDED
        assert len(w.notices.sent) == 1

    @pytest.mark.parametrize("distrust", ["list", "devices off"])
    async def test_an_older_superseded_session_does_not_keep_a_distrusted_browser_known(self, distrust):
        w = World()
        await w.sign_in(FIRST_MAC)
        w.now += timedelta(minutes=5)
        second, _ = await w.sign_in(FIRST_MAC)             # the first is superseded, the second is the live row
        if distrust == "list":
            await w.service.revoke("user-1", second.sid, SessionRevokeReason.DEVICE_LIST)
        else:
            await w.service.revoke_all("user-1", SessionRevokeReason.KILL_SWITCH)
        w.now += timedelta(minutes=5)
        await w.sign_in(FIRST_MAC)
        assert len(w.notices.sent) == 2

    async def test_a_later_logout_makes_a_once_distrusted_browser_known_again(self):
        w = World()
        first, _ = await w.sign_in(FIRST_MAC)
        await w.service.revoke("user-1", first.sid, SessionRevokeReason.DEVICE_LIST)
        w.now += timedelta(minutes=5)
        second, _ = await w.sign_in(FIRST_MAC)             # announced again
        await w.service.revoke("user-1", second.sid, SessionRevokeReason.LOGOUT)
        w.now += timedelta(minutes=5)
        await w.sign_in(FIRST_MAC)
        assert len(w.notices.sent) == 2

    async def test_after_an_idle_end_the_same_browser_is_not_announced(self):
        w = World()
        first, _ = await w.sign_in(FIRST_MAC)
        w.now += timedelta(days=15)
        await w.service.list_for_user("user-1")          # the list ends it as idle
        assert w.repo.sessions[first.sid].revoke_reason is SessionRevokeReason.IDLE
        await w.sign_in(FIRST_MAC)
        assert len(w.notices.sent) == 1

    @pytest.mark.parametrize("reason, announced", [
        (SessionRevokeReason.LOGOUT, False), (SessionRevokeReason.SUPERSEDED, False), (SessionRevokeReason.IDLE, False),
        (SessionRevokeReason.DEVICE_LIST, True), (SessionRevokeReason.KILL_SWITCH, True),
        (SessionRevokeReason.REPLAY, True), (SessionRevokeReason.ACCOUNT_LOCK, True),
    ])
    async def test_each_end_reason_decides_whether_the_device_stays_known(self, reason, announced):
        w = World()
        first, _ = await w.sign_in(FIRST_MAC)
        await w.repo.revoke(first.sid, reason, w.now)
        await w.sign_in(FIRST_MAC)
        assert len(w.notices.sent) == (2 if announced else 1)

    async def test_a_browser_that_signed_itself_out_before_devices_off_is_announced_again(self):
        w = World()
        stranger, _ = await w.sign_in(SECOND_MAC)
        await w.sign_in(FIRST_MAC)
        w.now += timedelta(minutes=5)
        await w.service.revoke("user-1", stranger.sid, SessionRevokeReason.LOGOUT)    # it signs itself out first
        w.now += timedelta(minutes=5)
        await w.service.revoke_all("user-1", SessionRevokeReason.KILL_SWITCH)          # the user runs $devices off
        w.now += timedelta(minutes=5)
        await w.sign_in(SECOND_MAC)
        assert len(w.notices.sent) == 3 and w.notices.sent[2][0] == "user-1"

    async def test_a_browser_that_signed_itself_out_before_another_row_was_removed_is_announced_again(self):
        w = World()
        stranger, _ = await w.sign_in(SECOND_MAC)
        office, _ = await w.sign_in(FIRST_MAC)
        w.now += timedelta(minutes=5)
        await w.service.revoke("user-1", stranger.sid, SessionRevokeReason.LOGOUT)
        w.now += timedelta(minutes=5)
        await w.service.revoke("user-1", office.sid, SessionRevokeReason.DEVICE_LIST)  # another row removed
        w.now += timedelta(minutes=5)
        await w.sign_in(SECOND_MAC)
        assert len(w.notices.sent) == 3

    async def test_a_browser_that_signed_out_after_devices_off_stays_known(self):
        w = World()
        await w.sign_in(SECOND_MAC)
        w.now += timedelta(minutes=5)
        await w.service.revoke_all("user-1", SessionRevokeReason.KILL_SWITCH)
        w.now += timedelta(minutes=5)
        again, _ = await w.sign_in(SECOND_MAC)                                             # announced: distrusted
        w.now += timedelta(minutes=5)
        await w.service.revoke("user-1", again.sid, SessionRevokeReason.LOGOUT)
        w.now += timedelta(minutes=5)
        await w.sign_in(SECOND_MAC)
        assert len(w.notices.sent) == 2

    async def test_without_any_distrust_an_ended_browser_stays_known(self):
        w = World()
        home, _ = await w.sign_in(SECOND_MAC)
        office, _ = await w.sign_in(FIRST_MAC)
        w.now += timedelta(minutes=5)
        await w.service.revoke("user-1", home.sid, SessionRevokeReason.LOGOUT)
        await w.service.revoke("user-1", office.sid, SessionRevokeReason.LOGOUT)
        w.now += timedelta(days=20)
        await w.sign_in(SECOND_MAC)
        await w.sign_in(FIRST_MAC)
        assert len(w.notices.sent) == 2

    def test_every_end_reason_is_classified_once(self):
        assert TRUSTED_END_REASONS | DISTRUST_END_REASONS == set(SessionRevokeReason)
        assert not TRUSTED_END_REASONS & DISTRUST_END_REASONS


class TestSignInPlace:

    async def test_the_place_is_stored_in_the_users_language_and_the_address_is_not(self):
        locator = RecordingLocator(SignInPlace("Oporto", "Portugal"))
        w = World(locator)
        session, _ = await w.sign_in(FIRST_MAC, user=_user(language=LanguageCode.ES), address=ADDRESS)
        stored = w.repo.sessions[session.sid]
        assert locator.calls == [(ADDRESS, "es")]
        assert (stored.geo_city, stored.geo_country) == ("Oporto", "Portugal")
        assert ADDRESS not in repr(stored.model_dump())

    async def test_a_user_without_a_language_gets_the_accounts_language(self):
        locator = RecordingLocator()
        w = World(locator)
        await w.service.start(ALEX, ACCOUNT.model_copy(update={"default_language": LanguageCode.FR}), label=MAC,
                              platform_hint="x", auth_kind=SessionAuthKind.PASSKEY, address=ADDRESS,
                              device_key=FIRST_MAC)
        assert locator.calls == [(ADDRESS, "fr")]

    async def test_a_user_without_a_language_gets_english_names(self):
        locator = RecordingLocator()
        w = World(locator)
        await w.sign_in(FIRST_MAC, address=ADDRESS)
        assert locator.calls == [(ADDRESS, "en")]

    async def test_a_country_without_a_city_is_stored_as_the_country_only(self):
        w = World(RecordingLocator(SignInPlace(None, "Germany")))
        session, _ = await w.sign_in(FIRST_MAC, address=ADDRESS)
        assert (w.repo.sessions[session.sid].geo_city, w.repo.sessions[session.sid].geo_country) == (None, "Germany")

    @pytest.mark.parametrize("locator", [
        RecordingLocator(None),
        RecordingLocator(error=RuntimeError("reader broke")),
        RecordingLocator(delay=1.0),
    ], ids=["unknown", "error", "slow"])
    async def test_no_answer_never_fails_the_sign_in(self, locator, monkeypatch, caplog):
        monkeypatch.setattr(service_module, "GEO_LOOKUP_TIMEOUT_S", 0.05)
        w = World(locator)
        session, _ = await w.sign_in(FIRST_MAC, address=ADDRESS)
        stored = w.repo.sessions[session.sid]
        assert stored.geo_city is None and stored.geo_country is None and stored.revoked_at is None
        assert ADDRESS not in caplog.text

    async def test_no_address_asks_nothing(self):
        locator = RecordingLocator()
        w = World(locator)
        await w.sign_in(FIRST_MAC)
        assert locator.calls == []


class TestScreenHint:

    async def test_the_hint_is_set_once(self):
        w = World()
        session, _ = await w.sign_in(FIRST_MAC)
        assert await w.service.annotate_screen("user-1", session.sid, width=1512, height=982, pixel_ratio=2,
                                               touch_points=0)
        assert not await w.service.annotate_screen("user-1", session.sid, width=1728, height=1117, pixel_ratio=2,
                                                   touch_points=0)
        assert w.repo.sessions[session.sid].model_hint == "MacBook Pro 14″"

    async def test_only_the_callers_own_session_gets_a_hint(self):
        w = World()
        theirs, _ = await w.sign_in(FIRST_MAC, user=OTHER)
        assert not await w.service.annotate_screen("user-1", theirs.sid, width=1512, height=982, pixel_ratio=2,
                                                   touch_points=0)
        assert w.repo.sessions[theirs.sid].model_hint is None

    async def test_a_revoked_session_gets_no_hint(self):
        w = World()
        session, _ = await w.sign_in(FIRST_MAC)
        await w.service.revoke("user-1", session.sid, SessionRevokeReason.LOGOUT)
        assert not await w.service.annotate_screen("user-1", session.sid, width=1512, height=982, pixel_ratio=2,
                                                   touch_points=0)
        assert w.repo.sessions[session.sid].model_hint is None

    @pytest.mark.parametrize("values", [
        dict(width="<b>1512</b>", height=982, pixel_ratio=2, touch_points=0),
        dict(width=10**12, height=982, pixel_ratio=2, touch_points=0),
        dict(width=1512, height=982, pixel_ratio=-3, touch_points=0),
        dict(width=None, height=None, pixel_ratio=None, touch_points=None),
    ])
    async def test_hostile_values_store_nothing(self, values):
        w = World()
        session, _ = await w.sign_in(FIRST_MAC)
        assert not await w.service.annotate_screen("user-1", session.sid, **values)
        assert w.repo.sessions[session.sid].model_hint is None

    async def test_a_screen_of_no_listed_size_names_a_mac_by_its_size_and_nothing_else(self):
        w = World()
        mac, _ = await w.sign_in(FIRST_MAC)
        other, _ = await w.sign_in(SECOND_MAC, "Windows — Edge")
        for session in (mac, other):
            await w.service.annotate_screen("user-1", session.sid, width=1920, height=1080, pixel_ratio=1,
                                            touch_points=0)
        assert w.repo.sessions[mac.sid].model_hint == "Mac · 1920×1080"
        assert w.repo.sessions[other.sid].model_hint is None

    async def test_an_iphone_is_named_by_its_point_size(self):
        w = World()
        phone, _ = await w.sign_in(device_key_of("phone-cookie-dddddddddddddddddddddddddd"), IPHONE)
        await w.service.annotate_screen("user-1", phone.sid, width=393, height=852, pixel_ratio=3, touch_points=5)
        assert w.repo.sessions[phone.sid].model_hint == "iPhone 15 Pro"
