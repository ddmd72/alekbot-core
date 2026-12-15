"""The Inbox tab's Connections block (`cabinet-inbox-connections.js`), its page logic run under node on the same stand-in
as the Inbox tab's test. One row per connection (the app's name, which inbox in words, when connected, when last active,
a Revoke button); an empty state; Revoke asks first and reads the list again; nothing while the tab is locked; every
`inbox.conn.*` key exists in four languages. The connection is the invented client "Claude"."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.unit.web.cabinet_source import STATIC, cabinet_source
from tests.unit.web.test_cabinet_owner_inbox_ui import LANGS, _INBOX_JS, _MEMORY_JS, _PRELUDE, _STRINGS_JS, _dicts

_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
_JS = (STATIC / "cabinet-inbox-connections.js").read_text(encoding="utf-8")
ROW = {"grant_id": "g1", "client_name": "Claude", "box": "money_transaction", "box_name": "Money transactions",
       "granted_at": "2026-12-01T10:00:00+00:00", "last_active": "2026-12-10T10:00:00+00:00"}


def _run(tmp_path: Path, body: str):
    script = "\n".join([_STRINGS_JS, _PRELUDE, _MEMORY_JS, _INBOX_JS, _JS,
                        f"const ROW = {json.dumps(ROW)};",
                        "const listing = (connections = [ROW]) => ({ status: 200, body: { connections } });",
                        "(async () => {\n" + body + "\n})().then((out) => process.stdout.write(JSON.stringify(out)));"])
    path = tmp_path / "connections_ui.js"
    path.write_text(script, encoding="utf-8")
    out = subprocess.run(["node", str(path)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@_node
def test_a_row_shows_the_app_the_inbox_in_words_and_both_dates_with_a_revoke_button(tmp_path):
    html = _run(tmp_path, """replies = [listing()]; await loadInboxConnections();
      return els["owner-inbox-connections"].innerHTML;""")
    assert "Connections" in html and "Claude" in html and "puts money transactions" in html
    assert "Connected" in html and "last active" in html
    assert 'data-grant="g1"' in html and "Revoke" in html


@_node
def test_a_connection_never_active_says_so(tmp_path):
    html = _run(tmp_path, """replies = [listing([{ ...ROW, last_active: null }])]; await loadInboxConnections();
      return els["owner-inbox-connections"].innerHTML;""")
    assert "not active yet" in html


@_node
def test_no_connection_shows_the_empty_text_and_a_failed_read_the_failure_text(tmp_path):
    out = _run(tmp_path, """replies = [listing([])]; await loadInboxConnections();
      const empty = els["owner-inbox-connections"].innerHTML;
      inboxConnectionsLoaded = false; replies = [{ status: 500, body: {} }]; await loadInboxConnections();
      return [empty, els["owner-inbox-connections"].innerHTML];""")
    assert "No app puts records into your inbox." in out[0]
    assert "Could not load the connections." in out[1]


@_node
def test_the_names_are_escaped(tmp_path):
    html = _run(tmp_path, """replies = [listing([{ ...ROW, client_name: "<b>x</b>" }])]; await loadInboxConnections();
      return els["owner-inbox-connections"].innerHTML;""")
    assert "<b>x</b>" not in html and "&#60;b&#62;" in html


@_node
def test_a_locked_tab_shows_nothing(tmp_path):
    out = _run(tmp_path, """factsPin = { has_pin: true, unlocked: false }; replies = [listing()];
      await enterInboxConnections(); return [els["owner-inbox-connections"].innerHTML, requests.length];""")
    assert out == ["", 0]


@_node
def test_revoke_asks_first_then_deletes_and_reads_the_list_again(tmp_path):
    out = _run(tmp_path, """replies = [listing()]; await loadInboxConnections();
      confirmAnswer = false; await revokeInboxConnection("g1"); const declined = requests.length;
      confirmAnswer = true; replies = [{ status: 200, body: { revoked: true } }, listing([])];
      await revokeInboxConnection("g1");
      return [declined, requests.slice(1).map((r) => [r.method, r.url]), toasts, els["owner-inbox-connections"].innerHTML];""")
    assert out[0] == 1
    assert out[1] == [["DELETE", "/api/user/inbox/connections/g1"], ["GET", "/api/user/inbox/connections"]]
    assert out[2] == [["Access revoked", "success"]]
    assert "No app puts records" in out[3]


@_node
def test_a_failed_revoke_toasts_an_error(tmp_path):
    out = _run(tmp_path, """replies = [listing()]; await loadInboxConnections();
      replies = [{ status: 500, body: {} }, listing()]; await revokeInboxConnection("g1"); return toasts;""")
    assert out == [["Could not revoke. Try again.", "error"]]


def test_every_connections_key_is_in_all_four_languages_and_translated():
    dicts = _dicts()
    asked = sorted(set(re.findall(r't\("(inbox\.conn\.[\w.]+)"\)', _JS)))
    assert len(asked) == 12
    for lang in LANGS:
        assert [k for k in asked if not dicts[lang].get(k)] == [], lang
    assert [(lang, k) for lang in LANGS[1:] for k in asked if dicts[lang][k] == dicts["en"][k]] == []


def test_the_page_loads_the_script_and_holds_the_block_inside_the_inbox_section():
    page = cabinet_source()
    assert page.index('id="section-inbox"') < page.index('id="owner-inbox-connections"') < page.index('id="section-drives"')
    assert "function enterInboxConnections" in page
