"""DeviceLine — what a person recognises about one signed-in Cabinet session: which device, which app on it, where and
when it signed in, and how long ago it was last active (not how it signed in: that is noise on the line). Two devices
of one model differ by place and sign-in date. Pure; both surfaces (the Cabinet's devices
list and the chat's `$devices`) read it, and each puts its own language's words on it.

The source is the session's stored `label` (`device_label`: a device word and a browser word chosen from a fixed
vocabulary, never User-Agent text). Reading it back is table-driven: a part that is not in the vocabulary (a record
from an older build, a hand-edited one) degrades to "unknown device" / "a browser", so nothing that was stored as free
text can reach a screen. No id, hash or raw User-Agent is carried. The place is the session's stored `geo_city` and
`geo_country` (`sign_in_place`); a city without a country is dropped, so a line has a country, both, or neither.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Optional

from .device_label import CALL_SUFFIX, HOME_SCREEN, KNOWN_BROWSERS, KNOWN_DEVICES, LELIK_APP, SEPARATOR
from .device_session import DeviceSession, SessionClient
from .screen_model import is_model_hint


class DeviceClient(str, Enum):
    """The kind of program on the device. `BROWSER` is a browser by name (`DeviceLine.browser`) or, with no name, an
    unknown one."""
    BROWSER = "browser"
    HOME_SCREEN = "home_screen"
    APP = "app"


class ActivityUnit(str, Enum):
    NOW = "now"
    MINUTES = "minutes"
    HOURS = "hours"
    YESTERDAY = "yesterday"
    DAYS = "days"


@dataclass(frozen=True)
class DeviceLine:
    """`device` and `browser` are None when unknown; `calls` marks the entry point of the call pages; `age_n` is the
    count of `age_unit` (0 for `NOW` and `YESTERDAY`); `city` and `country` are the sign-in place, None when unknown
    (`city` is None whenever `country` is); `signed_in_at` is when the session started (its `created_at`);
    `model_hint` is the model its screen suggests (`screen_model`; None when unknown or not a value that module
    writes), shown in place of `device`."""
    device: Optional[str]
    client: DeviceClient
    browser: Optional[str]
    calls: bool
    age_unit: ActivityUnit
    age_n: int
    city: Optional[str] = None
    country: Optional[str] = None
    signed_in_at: Optional[datetime] = None
    model_hint: Optional[str] = None


def activity_age(last_seen_at: datetime, now: datetime) -> tuple[ActivityUnit, int]:
    """How long ago `last_seen_at` was, in the coarsest unit a person says: just now, minutes, hours, yesterday, days.
    A moment in the future (clock skew) is "just now"."""
    elapsed = now - last_seen_at
    if elapsed < timedelta(minutes=1):
        return ActivityUnit.NOW, 0
    if elapsed < timedelta(hours=1):
        return ActivityUnit.MINUTES, int(elapsed.total_seconds() // 60)
    if elapsed < timedelta(days=1):
        return ActivityUnit.HOURS, int(elapsed.total_seconds() // 3600)
    if elapsed < timedelta(days=2):
        return ActivityUnit.YESTERDAY, 0
    return ActivityUnit.DAYS, elapsed.days


def describe_session(session: DeviceSession, now: datetime) -> DeviceLine:
    """The line of `session` as of `now`. An app session (`client` app) is the Lelik app whatever its label says."""
    calls = session.label.endswith(CALL_SUFFIX)
    base = session.label[: -len(CALL_SUFFIX)] if calls else session.label
    device_word, _, tail = base.partition(SEPARATOR)
    device = device_word if device_word in KNOWN_DEVICES else None
    browser: Optional[str] = None
    if session.client is SessionClient.APP or tail == LELIK_APP:
        client = DeviceClient.APP
        calls = False
    elif tail == HOME_SCREEN:
        client = DeviceClient.HOME_SCREEN
    else:
        client = DeviceClient.BROWSER
        browser = tail if tail in KNOWN_BROWSERS else None
    unit, n = activity_age(session.last_seen_at, now)
    country = session.geo_country or None
    city = (session.geo_city or None) if country else None
    hint = session.model_hint if is_model_hint(session.model_hint) else None
    return DeviceLine(device, client, browser, calls, unit, n, city=city, country=country,
                      signed_in_at=session.created_at, model_hint=hint)
