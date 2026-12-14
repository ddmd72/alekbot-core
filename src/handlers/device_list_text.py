"""The chat text of `$devices`: one plain line per signed-in Cabinet session, newest activity first, and the closing
line that says where a session is ended (CABINET_DEVICE_SESSIONS_RFC §7.5). The line itself is `device_line`'s; this
module only puts the user's language on it, through `ui` (the handler's localized UI-string lookup)."""
from datetime import datetime
from typing import Callable, Dict, List, Sequence

from ..domain.device_line import ActivityUnit, DeviceClient, DeviceLine, describe_session
from ..domain.device_session import DeviceSession, SessionAuthKind
from ..domain.ui_messages import UIMessage

Ui = Callable[..., str]

_APP: Dict[DeviceClient, UIMessage] = {
    DeviceClient.BROWSER: UIMessage.DEVICES_APP_BROWSER,
    DeviceClient.HOME_SCREEN: UIMessage.DEVICES_APP_HOME_SCREEN,
    DeviceClient.APP: UIMessage.DEVICES_APP_LELIK,
}
_SIGN_IN: Dict[SessionAuthKind, UIMessage] = {
    SessionAuthKind.GOOGLE: UIMessage.DEVICES_SIGN_IN_GOOGLE,
    SessionAuthKind.PASSKEY: UIMessage.DEVICES_SIGN_IN_PASSKEY,
    SessionAuthKind.APP_KEY: UIMessage.DEVICES_SIGN_IN_APP_KEY,
}
_AGE: Dict[ActivityUnit, UIMessage] = {
    ActivityUnit.NOW: UIMessage.DEVICES_AGE_NOW,
    ActivityUnit.MINUTES: UIMessage.DEVICES_AGE_MINUTES,
    ActivityUnit.HOURS: UIMessage.DEVICES_AGE_HOURS,
    ActivityUnit.YESTERDAY: UIMessage.DEVICES_AGE_YESTERDAY,
    ActivityUnit.DAYS: UIMessage.DEVICES_AGE_DAYS,
}


def device_line_text(line: DeviceLine, ui: Ui) -> str:
    device = line.device or ui(UIMessage.DEVICES_UNKNOWN)
    app = line.browser or ui(_APP[line.client])
    if line.calls:
        app = ui(UIMessage.DEVICES_CALLS, app=app)
    return ui(UIMessage.DEVICES_LIST_LINE, device=device, app=app, sign_in=ui(_SIGN_IN[line.sign_in]),
              active=ui(_AGE[line.age_unit], n=line.age_n))


def devices_list_text(sessions: Sequence[DeviceSession], now: datetime, ui: Ui) -> str:
    """The header, a line per session (the most recently active first) and the footer; the empty line when none."""
    if not sessions:
        return ui(UIMessage.DEVICES_LIST_EMPTY)
    newest_first = sorted(sessions, key=lambda s: s.last_seen_at, reverse=True)
    lines: List[str] = [device_line_text(describe_session(s, now), ui) for s in newest_first]
    return "\n".join([ui(UIMessage.DEVICES_LIST_HEADER, count=len(sessions)), *lines, ui(UIMessage.DEVICES_LIST_FOOTER)])
