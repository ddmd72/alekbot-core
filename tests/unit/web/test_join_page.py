"""The team invite's confirm page `join.html` (served by `GET /join` to a signed-in user; the route is tested in
`test_user_cabinet_routes_account.py`): opening it redeems nothing, Join posts the code from its own URL to
`POST /api/user/join-team` through the session script's `authFetch`, and only a 200 leaves for the Cabinet. The page's
own script runs under node with a fake DOM (skipped when node is not installed)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

HTML = (Path(__file__).resolve().parents[3] / "src" / "web" / "static" / "join.html").read_text(encoding="utf-8")
SCRIPT = re.search(r"<script>(.*?)</script>", HTML, re.S).group(1)
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

_HARNESS = r"""
const log = [];
const els = {};
["title", "lead", "join", "cancel", "error"].forEach((id) => {
  els[id] = { id, textContent: "", disabled: false, listeners: {}, addEventListener(t, f) { this.listeners[t] = f; } };
});
global.document = { documentElement: { lang: "en" }, title: "", getElementById: (id) => els[id] };
global.location = { search: %(search)s, replace: (u) => log.push("replace:" + u) };
Object.defineProperty(globalThis, "navigator", { configurable: true, value: { language: "en-US", languages: ["en-US"] } });
let body = null;
global.window = { alekSession: { authFetch: async (url, init) => {
  log.push(init.method + " " + url);
  body = JSON.parse(init.body);
  return { status: %(status)s };
} } };
%(page)s
const done = () => console.log(JSON.stringify({ log, body, error: els.error.textContent, disabled: els.join.disabled }));
if (%(click)s) { els.join.listeners.click(); setTimeout(done, 50); } else done();
"""


def _run(search="?code=AB%26CD", status=200, click=True):
    script = _HARNESS % {"search": json.dumps(search), "status": json.dumps(status), "page": SCRIPT,
                         "click": json.dumps(click)}
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30, check=True)
    return json.loads(out.stdout)


def test_the_page_loads_the_session_script_and_no_other():
    assert re.findall(r'<script src="([^"]+)"', HTML) == ["/auth/session.js"]


@needs_node
def test_opening_the_page_sends_nothing():
    out = _run(click=False)
    assert out["log"] == [] and out["body"] is None


@needs_node
def test_join_posts_the_code_of_the_url_and_goes_to_the_cabinet():
    out = _run()
    assert out["log"] == ["POST /api/user/join-team", "replace:/cabinet?joined=true"]
    assert out["body"] == {"code": "AB&CD"}


@needs_node
def test_a_refused_join_stays_on_the_page_with_an_error():
    out = _run(status=400)
    assert out["log"] == ["POST /api/user/join-team"]
    assert out["error"] and out["disabled"] is False


_HARNESS_OTHER = r"""
const log = [];
const els = {};
["title", "lead", "join", "cancel", "error", "switch"].forEach((id) => {
  els[id] = { id, textContent: "", disabled: false, hidden: true, listeners: {}, addEventListener(t, f) { this.listeners[t] = f; } };
});
global.document = { documentElement: { lang: "en" }, title: "", getElementById: (id) => els[id] };
global.location = { search: "?code=AB%%26CD", replace: (u) => log.push("replace:" + u) };
Object.defineProperty(globalThis, "navigator", { configurable: true, value: { language: "en-US", languages: ["en-US"] } });
global.fetch = async (url, init) => { log.push(init.method + " " + url); return { status: 200 }; };
global.window = { alekSession: { authFetch: async () => ({ status: 400, json: async () => ({ error: %(error)s }) }) } };
%(page)s
els.join.listeners.click();
setTimeout(() => {
  if (%(switch)s) els.switch.listeners.click();
  setTimeout(() => console.log(JSON.stringify({ log, error: els.error.textContent, hidden: els.switch.hidden,
                                                label: els.switch.textContent })), 50);
}, 50);
"""


def _run_other(error, switch=False):
    script = _HARNESS_OTHER % {"error": json.dumps(error), "page": SCRIPT, "switch": json.dumps(switch)}
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30, check=True)
    return json.loads(out.stdout)


@needs_node
def test_an_invite_for_another_email_names_it_and_offers_another_account():
    out = _run_other("invite_other_email")
    assert "another email address" in out["error"] and out["hidden"] is False
    assert out["label"] == "Use another account"


@needs_node
def test_any_other_refusal_keeps_the_generic_error_and_no_switch_button():
    out = _run_other("This invite cannot be used")
    assert out["error"] == "This invite cannot be used." and out["hidden"] is True


@needs_node
def test_use_another_account_signs_out_and_reopens_the_same_invite():
    out = _run_other("invite_other_email", switch=True)
    assert out["log"] == ["POST /auth/logout", "replace:/join?code=AB%26CD"]
