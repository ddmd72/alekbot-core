"""Line 2 of a device is the last-active age only: neither the Cabinet page nor `$devices` names how the session signed
in (Alex's iPhone with a passkey, Alex's Mac with Google, the Lelik app with the app key)."""
import json
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone

import pytest

from src.domain.device_session import DeviceSession, SessionAuthKind, SessionClient
from src.handlers.device_list_text import devices_list_text
from src.locales import en
from src.web.device_auth_app import _row
from tests.unit.web.cabinet_source import cabinet_source

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
_HTML = cabinet_source()


def _session(sid, label, auth, idle, client=SessionClient.WEB) -> DeviceSession:
    return DeviceSession(sid=sid, user_id="user-alex", account_id="acct-alex", label=label, platform_hint="x",
                         auth_kind=auth, auth_at=NOW, created_at=NOW - timedelta(days=9), last_seen_at=NOW - idle,
                         expires_at=NOW + timedelta(days=20), refresh_hash="h", purge_after=NOW + timedelta(days=20),
                         client=client)


SESSIONS = [_session("s1", "iPhone — Safari", SessionAuthKind.PASSKEY, timedelta(days=3)),
            _session("s2", "Mac — Chrome", SessionAuthKind.GOOGLE, timedelta(minutes=5)),
            _session("s3", "iPhone — Lelik app", SessionAuthKind.APP_KEY, timedelta(hours=2), SessionClient.APP)]


def test_the_chat_list_names_no_sign_in_method():
    def ui(message, **fmt):
        text = en.UI_STRINGS[message.value]
        return text.format(**fmt) if fmt else text

    lines = devices_list_text(SESSIONS, NOW, ui).split("\n")
    assert lines[1:4] == ["• Mac · Chrome — last active 5 min ago", "• iPhone · Lelik app — last active 2 h ago",
                          "• iPhone · Safari — last active 3 d ago"]
    assert not re.search(r"passkey|google|app key|signed in", "\n".join(lines[1:4]), re.I)


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_cabinet_line_two_is_the_age_only():
    match = re.search(r"\n(\s*function renderDevices\(.*?\n      \})\n", _HTML, re.S)
    escape = re.search(r"\n(\s*function escapeHtml\(.*?\n      \})\n", _HTML, re.S)
    strings = {"devices.last_used": "Last active", "devices.age_days": "{n} d ago", "devices.age_minutes": "{n} min ago",
               "devices.age_hours": "{n} h ago", "devices.app_lelik": "Lelik app", "devices.kind_google": "Google",
               "devices.kind_passkey": "Passkey", "devices.kind_app_key": "App key", "devices.current": "This device"}
    script = f"""
      const els = {{"devices-list": {{innerHTML: ""}}}};
      const document = {{getElementById: (id) => els[id]}};
      const S = {json.dumps(strings)};
      const t = (k) => S[k] || k;
      {escape.group(1)}
      {match.group(1)}
      renderDevices({json.dumps([_row(s, "s1", NOW) for s in SESSIONS])});
      process.stdout.write(els["devices-list"].innerHTML);
    """
    html = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30, check=True).stdout
    subs = re.findall(r'<div class="c-mini-s">(.*?)</div>', html)
    assert subs == ["Last active: 3 d ago", "Last active: 5 min ago", "Last active: 2 h ago"]
    assert "Google" not in html and "Passkey" not in html and "App key" not in html
    assert html.count("This device") == 1
