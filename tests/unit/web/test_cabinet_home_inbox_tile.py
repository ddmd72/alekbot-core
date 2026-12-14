"""Home's Inbox tile (CABINET_REDESIGN_RFC §5.0): one tile per section, its status line closed with the PIN while the facts
PIN is locked and otherwise the number of notes still waiting: `new` (waiting for its run) or `failed` (waiting for Retry);
a handed note is done (VOICE_NOTES_RFC §9.8, the `{"notes": [...]}` list). The count is read only through the PIN-gated
route, after the PIN state says it is open, so Home never goes around the PIN. Run under node against the real strings
and `cabinet-home.js`."""
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from tests.unit.web.cabinet_source import STATIC, cabinet_source

_HOME_JS = (STATIC / "cabinet-home.js").read_text(encoding="utf-8")
_STRINGS_JS = (STATIC / "cabinet-strings.js").read_text(encoding="utf-8")
_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")

_PRELUDE = r"""
let _currentLang = "en";
const t = (key) => (LANG_DICT[_currentLang] || LANG_DICT.en)[key] || key;
const API = "";
const urls = [];
let pin = null, inbox = null;
const authFetch = async (url) => {
  urls.push(url);
  if (url !== "/api/user/inbox" || inbox === null) throw new Error("network");
  return { ok: true, status: 200, json: async () => inbox };
};
const pinRequest = async () => ({ ok: true, status: 200, data: pin });
const tiles = {};
const lineOf = (id) => (tiles[id] = tiles[id] || { textContent: "", classes: new Set(),
  classList: { toggle(c, on) { on ? tiles[id].classes.add(c) : tiles[id].classes.delete(c); } } });
const document = { getElementById: (id) => (id.startsWith("home-") ? lineOf(id) : null) };
"""


def _run(body: str):
    script = _STRINGS_JS + _PRELUDE + _HOME_JS + "\n(async () => {\n" + body + "\n})();\n"
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "script.js"
        path.write_text(script, encoding="utf-8")
        out = subprocess.run(["node", str(path)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_the_page_has_the_inbox_tile_between_memory_and_drives_with_a_status_line():
    page = cabinet_source()
    assert page.index('id="home-tile-memory"') < page.index('id="home-tile-inbox"') < page.index('id="home-tile-drives"')
    assert "onclick=\"navigate('inbox')\"" in page
    assert re.search(r'id="home-tile-inbox".*?<span class="c-tile-status" id="home-status-inbox" aria-live="polite"></span>',
                     page, re.S)


def _notes(*statuses):
    return {"notes": [{"status": s} for s in statuses]}


@_node
@pytest.mark.parametrize(("pin", "inbox", "expected", "read"), [
    ({"has_pin": True, "unlocked": False}, _notes("new"), ["Closed with PIN", False], False),    # locked: no count, no read
    ({"has_pin": True, "unlocked": True}, _notes("new", "handed", "failed", "new"), ["3 items waiting", True], True),
    ({"has_pin": True, "unlocked": True}, _notes("handed", "failed"), ["1 item waiting", True], True),
    ({"has_pin": False, "unlocked": False}, _notes("handed", "handed"), ["Nothing waiting", False], True),  # handed: done
    ({"has_pin": True, "unlocked": True}, None, ["Status unavailable", False], True),            # a failed read is neutral
    (None, _notes("new"), ["Status unavailable", False], False),
])
def test_the_inbox_line_is_closed_while_locked_otherwise_the_waiting_count(pin, inbox, expected, read):
    out = _run(f"""pin = {json.dumps(pin)}; inbox = {json.dumps(inbox)}; await loadHome();
      process.stdout.write(JSON.stringify([[lineOf("home-status-inbox").textContent,
        lineOf("home-tile-inbox").classes.has("c-tile-warn")], urls.includes("/api/user/inbox")]));""")
    assert out == [expected, read]
