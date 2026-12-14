"""The device cookie and the screen route over HTTP (CABINET_DEVICE_SESSIONS_RFC, delta 2026-12-14): every web sign-in
gives the browser one long-lived random `__Host-device` cookie, reused by its later sign-ins, whose digest is the
session's `device_key`; the sign-in's place is named from the rightmost X-Forwarded-For entry and the address is kept
nowhere; the page's screen metrics give the caller's own session a model hint once. The harness is the passkey one
(`test_device_auth_passkeys.World`: the deployed oauth and devices blueprints over the real services)."""
from typing import List, Optional, Tuple

import pytest

from src.domain.device_session import SessionAuthKind, SessionRevokeReason
from src.domain.device_session_policy import device_key_of
from src.domain.sign_in_place import SignInPlace
from src.ports.geo_locator_port import GeoLocatorPort
from src.web.cabinet_auth import ACCESS_COOKIE, DEVICE_COOKIE, DEVICE_COOKIE_MAX_AGE
from src.web.device_auth_app import SCREEN_BODY_CAP_BYTES
from tests.unit.web.test_device_auth_passkeys import ALEX, MAC_CHROME, World, _enrolled, _set_cookies, _values

SCREEN = "/api/user/devices/current/screen"
MBP14 = {"width": 1512, "height": 982, "dpr": 2, "touch": 0}


@pytest.fixture(autouse=True)
def _transactions():
    from tests.support.firestore_eval import eval_transactions
    with eval_transactions():
        yield


@pytest.fixture
async def world():
    w = World()
    await w.allow(ALEX)
    return w


class RecordingLocator(GeoLocatorPort):
    def __init__(self) -> None:
        self.calls: List[Tuple[str, str]] = []

    async def locate(self, address: str, language: str) -> Optional[SignInPlace]:
        self.calls.append((address, language))
        return SignInPlace("Springfield", "Portugal")


def _live(world) -> list:
    return [s for s in world.kit.repo.sessions.values() if s.revoked_at is None]


async def _google_callback(world, **headers):
    world.client.set_cookie("localhost", "oauth_state", "s1")
    world.client.set_cookie("localhost", "auth_next", "/cabinet")
    resp = await world.client.get("/auth/callback?code=c1&state=s1", headers={"User-Agent": MAC_CHROME, **headers})
    assert resp.status_code == 302
    world.keep(resp)
    return resp


class TestDeviceCookie:

    async def test_a_google_sign_in_sets_a_long_lived_host_only_device_cookie_and_stores_its_digest_only(self, world):
        resp = await world.google_sign_in()
        header, value = _set_cookies(resp)[DEVICE_COOKIE], _values(resp)[DEVICE_COOKIE]
        for flag in ("Secure", "HttpOnly", "SameSite=Lax", "Path=/", f"Max-Age={DEVICE_COOKIE_MAX_AGE}"):
            assert flag in header
        assert "Domain=" not in header and DEVICE_COOKIE_MAX_AGE == 400 * 24 * 3600
        (session,) = _live(world)
        assert session.device_key == device_key_of(value)
        assert all(value not in repr(s.model_dump()) for s in world.kit.repo.sessions.values())

    async def test_the_cookie_is_set_once_and_reused_by_the_next_sign_in_which_supersedes_the_first(self, world):
        first = await world.google_sign_in()
        cookie = _values(first)[DEVICE_COOKIE]
        old_sid = world.sid()
        second = await world.google_sign_in()

        assert _values(second)[DEVICE_COOKIE] == cookie
        (live,) = _live(world)
        assert live.sid == world.sid() != old_sid
        assert world.kit.repo.sessions[old_sid].revoke_reason is SessionRevokeReason.SUPERSEDED
        assert len(world.kit.notices.sent) == 1                    # the browser was announced once, when it was new

    async def test_two_browsers_get_two_cookies_and_both_stay_signed_in_with_one_notice_each(self, world):
        await world.google_sign_in()
        office = world.jar[DEVICE_COOKIE]
        world.browser()
        await world.google_sign_in()

        assert world.jar[DEVICE_COOKIE] != office
        assert len(_live(world)) == 2 and len(world.kit.notices.sent) == 2

    async def test_a_malformed_device_cookie_is_replaced_by_a_fresh_one(self, world):
        world.client.set_cookie("localhost", DEVICE_COOKIE, "<script>")
        resp = await world.google_sign_in()
        value = _values(resp)[DEVICE_COOKIE]
        assert value != "<script>" and len(value) >= 43

    async def test_a_passkey_sign_in_in_a_known_browser_reuses_its_cookie_supersedes_and_sends_no_notice(self, world):
        await world.google_sign_in()
        assert (await world.enrol()).status_code == 201
        cookie, old_sid = world.jar[DEVICE_COOKIE], world.sid()
        world.kit.notices.sent.clear()

        resp = await world.passkey_sign_in(next_path="/cabinet")

        assert resp.status_code == 200 and _values(resp)[DEVICE_COOKIE] == cookie
        assert world.kit.repo.sessions[old_sid].revoke_reason is SessionRevokeReason.SUPERSEDED
        (live,) = _live(world)
        assert live.auth_kind is SessionAuthKind.PASSKEY and live.device_key == device_key_of(cookie)
        assert world.kit.notices.sent == []

    async def test_a_passkey_sign_in_in_a_new_browser_is_announced_once(self, world):
        await _enrolled(world)
        world.kit.notices.sent.clear()
        await world.passkey_sign_in()
        assert len(world.kit.notices.sent) == 1


class TestSignInPlaceFromTheAddress:

    async def test_the_rightmost_forwarded_address_is_located_and_kept_nowhere(self, world, monkeypatch, caplog):
        locator = RecordingLocator()
        monkeypatch.setattr(world.kit.device_sessions, "_geo", locator)
        await _google_callback(world, **{"X-Forwarded-For": "11.9.9.9, 11.1.1.7"})

        assert locator.calls == [("11.1.1.7", "en")]
        (session,) = _live(world)
        assert (session.geo_city, session.geo_country) == ("Springfield", "Portugal")
        assert "11.1.1.7" not in repr(session.model_dump()) and "11.1.1.7" not in caplog.text

    async def test_no_forwarded_header_asks_nothing_and_the_sign_in_succeeds(self, world, monkeypatch):
        locator = RecordingLocator()
        monkeypatch.setattr(world.kit.device_sessions, "_geo", locator)
        await _google_callback(world)
        assert locator.calls == [] and len(_live(world)) == 1


class TestScreenRoute:

    async def test_the_hint_is_written_once_on_the_callers_own_session(self, world):
        await world.google_sign_in()
        first = await world.client.post(SCREEN, json=MBP14)
        again = await world.client.post(SCREEN, json={"width": 1728, "height": 1117, "dpr": 2, "touch": 0})

        assert (first.status_code, await first.get_json()) == (200, {"hint": True})
        assert (again.status_code, await again.get_json()) == (200, {"hint": False})
        assert world.kit.repo.sessions[world.sid()].model_hint == "MacBook Pro 14″"

    async def test_another_browsers_session_is_not_touched(self, world):
        await world.google_sign_in()
        other_sid = world.sid()
        world.browser()
        await world.google_sign_in()
        await world.client.post(SCREEN, json=MBP14)
        assert world.kit.repo.sessions[other_sid].model_hint is None

    async def test_hostile_values_write_nothing(self, world):
        await world.google_sign_in()
        resp = await world.client.post(SCREEN, json={"width": "<b>1512</b>", "height": 1e300, "dpr": -1,
                                                     "touch": {"x": 1}})
        assert (resp.status_code, await resp.get_json()) == (200, {"hint": False})
        assert world.kit.repo.sessions[world.sid()].model_hint is None

    async def test_an_anonymous_call_is_refused(self, world):
        resp = await world.client.post(SCREEN, json=MBP14)
        assert resp.status_code == 401

    @pytest.mark.parametrize("send", [
        dict(data="width=1512&height=982", headers={"Content-Type": "application/x-www-form-urlencoded"}),
        dict(data="[1512, 982]", headers={"Content-Type": "application/json"}),
        dict(data="not json", headers={"Content-Type": "text/plain"}),
    ], ids=["form", "list", "text"])
    async def test_only_a_json_object_is_accepted(self, world, send):
        await world.google_sign_in()
        resp = await world.client.post(SCREEN, **send)
        assert resp.status_code == 400
        assert world.kit.repo.sessions[world.sid()].model_hint is None

    async def test_a_body_over_the_cap_is_refused(self, world):
        await world.google_sign_in()
        resp = await world.client.post(SCREEN, json={**MBP14, "pad": "x" * SCREEN_BODY_CAP_BYTES})
        assert resp.status_code == 413
        assert world.kit.repo.sessions[world.sid()].model_hint is None

    async def test_a_revoked_session_gets_no_hint(self, world):
        await world.google_sign_in()
        sid = world.sid()
        token = world.jar[ACCESS_COOKIE]
        await world.kit.device_sessions.revoke(world.user_id(), sid, SessionRevokeReason.LOGOUT)
        world.client.set_cookie("localhost", ACCESS_COOKIE, token)
        resp = await world.client.post(SCREEN, json=MBP14)
        assert resp.status_code == 401
        assert world.kit.repo.sessions[sid].model_hint is None
