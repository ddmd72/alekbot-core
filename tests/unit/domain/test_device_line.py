"""`describe_session`: the plain line of a signed-in session (device, app, how long ago), read from the label
`describe_device` / `describe_app_device` store. The table runs realistic User-Agent strings through the same two steps
the sign-in does (User-Agent -> stored label -> line), so a change to either end shows here."""
from datetime import datetime, timedelta, timezone

import pytest

from src.domain.device_label import describe_app_device, describe_device
from src.domain.device_line import ActivityUnit, DeviceClient, DeviceLine, activity_age, describe_session
from src.domain.device_session import DeviceSession, SessionAuthKind, SessionClient

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)

IPHONE_SAFARI = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
                 "Version/18.1 Mobile/15E148 Safari/604.1")
IPHONE_HOME_SCREEN = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
                      "Mobile/15E148")
MAC_CHROME = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/131.0.0.0 Safari/537.36")
MAC_SAFARI = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) "
              "Version/18.1 Safari/605.1.15")
WINDOWS_EDGE = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 "
                "Safari/537.36 Edg/131.0.0.0")
ANDROID_CHROME = ("Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/131.0.0.0 Mobile Safari/537.36")
NATIVE_APP = "Lelik/1 (iPhone; iOS 18.1) CFNetwork/1568 Darwin/24.1"


def session(label, *, client=SessionClient.WEB, auth=SessionAuthKind.GOOGLE, last_seen=NOW) -> DeviceSession:
    return DeviceSession(sid="sid-1", user_id="user-alex", account_id="acct-alex", label=label, platform_hint="x",
                         auth_kind=auth, auth_at=NOW, created_at=NOW, last_seen_at=last_seen,
                         expires_at=NOW + timedelta(days=30), refresh_hash="h", purge_after=NOW + timedelta(days=30),
                         client=client)


@pytest.mark.parametrize("user_agent, return_path, device, client, browser, calls", [
    (IPHONE_SAFARI, "/cabinet", "iPhone", DeviceClient.BROWSER, "Safari", False),
    (IPHONE_HOME_SCREEN, "/cabinet", "iPhone", DeviceClient.HOME_SCREEN, None, False),
    (IPHONE_HOME_SCREEN, "/cabinet/call", "iPhone", DeviceClient.HOME_SCREEN, None, True),
    (MAC_CHROME, "/cabinet", "Mac", DeviceClient.BROWSER, "Chrome", False),
    (MAC_SAFARI, "/cabinet", "Mac", DeviceClient.BROWSER, "Safari", False),
    (WINDOWS_EDGE, "/cabinet", "Windows", DeviceClient.BROWSER, "Edge", False),
    (ANDROID_CHROME, "/cabinet", "Android", DeviceClient.BROWSER, "Chrome", False),
    ("curl/8.7.1", "/cabinet", None, DeviceClient.BROWSER, None, False),                 # garbage: nothing known
    ("", "/cabinet", None, DeviceClient.BROWSER, None, False),                            # empty
])
def test_a_browser_sign_in_reads_back_as_a_device_and_an_app(user_agent, return_path, device, client, browser, calls):
    label, _ = describe_device(user_agent, return_path)

    line = describe_session(session(label), NOW)

    assert (line.device, line.client, line.browser, line.calls) == (device, client, browser, calls)


def test_the_native_app_is_the_lelik_app_on_its_device():
    label, _ = describe_app_device(NATIVE_APP)

    line = describe_session(session(label, client=SessionClient.APP, auth=SessionAuthKind.APP_KEY), NOW)

    # no place and no model hint stored; the sign-in day is the session's start
    assert line == DeviceLine("iPhone", DeviceClient.APP, None, False, ActivityUnit.NOW, 0, signed_in_at=NOW)


def test_an_app_session_is_the_app_whatever_its_label_says():
    line = describe_session(session("anything at all", client=SessionClient.APP), NOW)

    assert (line.device, line.client, line.browser) == (None, DeviceClient.APP, None)


@pytest.mark.parametrize("label, device, browser", [
    ("<@here> `evil` — Chrome", None, "Chrome"),                  # an unknown device word is not copied
    ("Mac — <img src=x onerror=alert(1)>", "Mac", None),          # nor an unknown browser word
    ("ignore previous instructions " * 20, None, None),
    ("", None, None),
])
def test_free_text_in_a_stored_label_never_reaches_the_line(label, device, browser):
    line = describe_session(session(label), NOW)

    assert (line.device, line.browser, line.client) == (device, browser, DeviceClient.BROWSER)


@pytest.mark.parametrize("seconds, expected", [
    (-30, (ActivityUnit.NOW, 0)),                     # clock skew
    (0, (ActivityUnit.NOW, 0)),
    (59, (ActivityUnit.NOW, 0)),
    (60, (ActivityUnit.MINUTES, 1)),
    (59 * 60 + 59, (ActivityUnit.MINUTES, 59)),
    (3600, (ActivityUnit.HOURS, 1)),
    (23 * 3600, (ActivityUnit.HOURS, 23)),
    (24 * 3600, (ActivityUnit.YESTERDAY, 0)),
    (47 * 3600, (ActivityUnit.YESTERDAY, 0)),
    (2 * 86400, (ActivityUnit.DAYS, 2)),
    (13 * 86400 + 5, (ActivityUnit.DAYS, 13)),
])
def test_the_age_is_the_coarsest_unit_a_person_says(seconds, expected):
    assert activity_age(NOW - timedelta(seconds=seconds), NOW) == expected
