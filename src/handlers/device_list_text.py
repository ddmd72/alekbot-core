"""The chat text of `$devices`: one entry per signed-in Cabinet session, newest activity first, and the closing line
that says where a session is ended (CABINET_DEVICE_SESSIONS_RFC §7.5). The entry's parts are `device_line`'s; this
module only puts the user's language on them, through `ui` (the handler's localized UI-string lookup).

An entry is two lines (§7.5, amended 2026-12-14). The first names the device (its screen's model hint when known)
and the app on it ("• MacBook Pro 14″ · Chrome");
the second tells two devices of one model apart: where it signed in ("City, Country" or "Country", stored in the user's
UI language at sign-in), the day it signed in (UTC) and how long ago it was active ("Springfield, Portugal · signed in
Dec 3 · active 2 h ago"). A part that is unknown is left out.
"""
from datetime import datetime, timezone
from typing import Callable, Dict, List, Sequence

from ..domain.device_line import ActivityUnit, DeviceClient, DeviceLine, describe_session
from ..domain.device_session import DeviceSession
from ..domain.sign_in_place import place_text
from ..domain.ui_messages import UIMessage

Ui = Callable[..., str]
DETAILS_INDENT = "   "
_PART_SEPARATOR = " · "

_APP: Dict[DeviceClient, UIMessage] = {
    DeviceClient.BROWSER: UIMessage.DEVICES_APP_BROWSER,
    DeviceClient.HOME_SCREEN: UIMessage.DEVICES_APP_HOME_SCREEN,
    DeviceClient.APP: UIMessage.DEVICES_APP_LELIK,
}
_AGE: Dict[ActivityUnit, UIMessage] = {
    ActivityUnit.NOW: UIMessage.DEVICES_AGE_NOW,
    ActivityUnit.MINUTES: UIMessage.DEVICES_AGE_MINUTES,
    ActivityUnit.HOURS: UIMessage.DEVICES_AGE_HOURS,
    ActivityUnit.YESTERDAY: UIMessage.DEVICES_AGE_YESTERDAY,
    ActivityUnit.DAYS: UIMessage.DEVICES_AGE_DAYS,
}


def _short_date(moment: datetime, ui: Ui) -> str:
    day = moment.astimezone(timezone.utc)
    month = ui(UIMessage.DEVICES_MONTHS).split()[day.month - 1]
    return ui(UIMessage.DEVICES_DATE, month=month, day=day.day)


def device_line_text(line: DeviceLine, ui: Ui) -> str:
    """The two lines of one session's entry."""
    device = line.model_hint or line.device or ui(UIMessage.DEVICES_UNKNOWN)
    app = line.browser or ui(_APP[line.client])
    if line.calls:
        app = ui(UIMessage.DEVICES_CALLS, app=app)
    title = ui(UIMessage.DEVICES_LIST_LINE, device=device, app=app)
    details = [place_text(line.city, line.country),
               ui(UIMessage.DEVICES_SIGNED_IN, date=_short_date(line.signed_in_at, ui)) if line.signed_in_at else None,
               ui(UIMessage.DEVICES_ACTIVE, age=ui(_AGE[line.age_unit], n=line.age_n))]
    return (title + "\n" + DETAILS_INDENT + _PART_SEPARATOR.join(p for p in details if p))


def devices_list_text(sessions: Sequence[DeviceSession], now: datetime, ui: Ui) -> str:
    """The header, an entry per session (the most recently active first) and the footer; the empty line when none."""
    if not sessions:
        return ui(UIMessage.DEVICES_LIST_EMPTY)
    newest_first = sorted(sessions, key=lambda s: s.last_seen_at, reverse=True)
    entries: List[str] = [device_line_text(describe_session(s, now), ui) for s in newest_first]
    return "\n".join([ui(UIMessage.DEVICES_LIST_HEADER, count=len(sessions)), *entries, ui(UIMessage.DEVICES_LIST_FOOTER)])
