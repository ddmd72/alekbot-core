"""The Cabinet's devices list as plain lines: the API row of a session carries the line's parts and the page draws them
with its own words, with no User-Agent or label text and no id on screen (Alex's three sessions)."""
import json
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone

import pytest

from src.domain.device_session import DeviceSession, SessionAuthKind, SessionClient
from src.web.device_auth_app import _row
from tests.unit.web.cabinet_source import cabinet_source

_HTML = cabinet_source()
_NODE = shutil.which("node") is None
NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)    # pinned: the row takes `now` explicitly
_KEYS = ["devices.unknown", "devices.app_browser", "devices.app_home_screen", "devices.app_lelik", "devices.calls",
         "devices.age_now", "devices.age_minutes", "devices.age_hours", "devices.age_yesterday", "devices.age_days"]


def _session(sid, label, *, idle, auth=SessionAuthKind.GOOGLE, client=SessionClient.WEB) -> DeviceSession:
    return DeviceSession(sid=sid, user_id="user-alex", account_id="acct-alex", label=label, platform_hint="x",
                         auth_kind=auth, auth_at=NOW, created_at=NOW - timedelta(days=9),
                         last_seen_at=NOW - idle, expires_at=NOW + timedelta(days=20), refresh_hash="secret-hash",
                         purge_after=NOW + timedelta(days=20), client=client)


def _function(name: str) -> str:
    match = re.search(r"\n(\s*(?:async )?function " + name + r"\(.*?\n      \})\n", _HTML, re.S)
    assert match, name
    return match.group(1)


@pytest.mark.parametrize("key", _KEYS)
def test_the_new_words_are_in_all_four_languages(key):
    assert len(re.findall(r'"' + re.escape(key) + r'": "[^"]+"', _HTML)) == 4


def test_the_row_carries_the_parts_of_the_line_and_only_vocabulary_words():
    row = _row(_session("s1", "Mac — Chrome", idle=timedelta(minutes=7)), "s1", NOW)

    assert (row["device"], row["client"], row["browser"], row["calls"]) == ("Mac", "browser", "Chrome", False)
    assert (row["age_unit"], row["age_n"], row["auth_kind"], row["is_current"]) == ("minutes", 7, "google", True)


def test_a_hostile_label_gives_an_unknown_device_and_an_unknown_browser_in_the_row():
    row = _row(_session("s1", "<img src=x onerror=alert(1)> — <b>x</b>", idle=timedelta(0)), None, NOW)

    assert (row["device"], row["browser"], row["client"]) == (None, None, "browser")
    assert "<" not in json.dumps({k: row[k] for k in ("device", "client", "browser", "age_unit")})


@pytest.mark.skipif(_NODE, reason="node not installed")
def test_the_page_draws_three_plain_lines_with_this_device_and_no_ids_or_user_agent():
    sessions = [_session("s-mac", "Mac — Chrome", idle=timedelta(days=3)),
                _session("s-phone", "iPhone — Lelik app", idle=timedelta(minutes=5), auth=SessionAuthKind.APP_KEY,
                         client=SessionClient.APP),
                _session("s-win", "Windows — <script>alert(1)</script>", idle=timedelta(hours=26),
                         auth=SessionAuthKind.PASSKEY)]
    rows = [_row(s, "s-phone", NOW) for s in sessions]
    strings = {"devices.unknown": "Unknown device", "devices.app_browser": "Browser", "devices.app_lelik": "Lelik app",
               "devices.app_home_screen": "Home Screen app", "devices.calls": "{app} (calls)",
               "devices.current": "This device", "devices.last_used": "Last active", "devices.kind_google": "Google",
               "devices.kind_passkey": "Passkey", "devices.kind_app_key": "App key", "devices.logout": "Log out",
               "devices.age_now": "just now", "devices.age_minutes": "{n} min ago", "devices.age_hours": "{n} h ago",
               "devices.age_yesterday": "yesterday", "devices.age_days": "{n} d ago", "devices.empty": "None"}
    script = f"""
      const els = {{"devices-list": {{innerHTML: ""}}}};
      const document = {{getElementById: (id) => els[id]}};
      const S = {json.dumps(strings)};
      const t = (k) => S[k] || k;
      {_function("escapeHtml")}
      {_function("renderDevices")}
      renderDevices({json.dumps(rows)});
      process.stdout.write(els["devices-list"].innerHTML);
    """
    html = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30, check=True).stdout

    text = re.sub(r"<[^>]+>", "|", html)
    assert "Mac · Chrome" in text and "iPhone · Lelik app" in text and "Windows · Browser" in text
    # line 2 is the age only: the sign-in method (Google, app key, passkey) is not drawn even though `t` knows its words
    assert re.findall(r'<div class="c-mini-s">(.*?)</div>', html) == [
        "Last active: 3 d ago", "Last active: 5 min ago", "Last active: yesterday"]
    assert "Google" not in html and "App key" not in html and "Passkey" not in html
    assert html.count("This device") == 1 and html.index("This device") < html.index("Windows")
    assert "script" not in html and "alert" not in html
    assert "secret-hash" not in html and "Mozilla" not in html
    assert not re.search(r"\bs-(mac|phone|win)\b", re.sub(r'data-sid="[^"]*"', "", html))   # the sid wires a button only
