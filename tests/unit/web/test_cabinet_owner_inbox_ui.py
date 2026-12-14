"""The Cabinet's Inbox tab (VOICE_NOTES_RFC §9.8), its page logic run under node: `cabinet-strings.js` + a DOM stand-in +
`cabinet-memory.js` (the shared facts-PIN gate, `forgetFacts`, `factsFetch`) + `cabinet-inbox.js`. The tab shows nothing
while locked or after `forgetFacts`, renders the open items with their controls in the server's order, shows a transcript
as text (never markup), filters by type, posts `{revision, option}` to the decide route, reads the list again after a 409,
and every `inbox.*` key exists in the four languages. Items are the invented universe's: "call dad", "Lukas Weber owns the
Q3 budget"; ids `i1`, `i2`."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.unit.web.cabinet_source import STATIC, cabinet_source

_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
_MEMORY_JS = (STATIC / "cabinet-memory.js").read_text(encoding="utf-8")
_INBOX_JS = (STATIC / "cabinet-inbox.js").read_text(encoding="utf-8")
_STRINGS_JS = (STATIC / "cabinet-strings.js").read_text(encoding="utf-8")
LANGS = ("en", "uk", "fr", "es")

_PRELUDE = r"""
const _els = {};
const els = new Proxy({}, { get: (_, id) => el(id) });
function el(id) {
  if (_els[id]) return _els[id];
  const classes = new Set(), attrs = {};
  const e = _els[id] = {
    id, value: "", textContent: "", innerHTML: "", disabled: false, dataset: {}, style: {}, attrs,
    classList: { add: (c) => classes.add(c), remove: (c) => classes.delete(c), contains: (c) => classes.has(c),
      toggle: (c, on) => { (on === undefined ? !classes.has(c) : on) ? classes.add(c) : classes.delete(c); } },
    has: (c) => classes.has(c), setAttribute: (k, v) => { attrs[k] = String(v); }, getAttribute: (k) => attrs[k],
    querySelector: () => null, querySelectorAll: () => [], addEventListener: () => {}, focus: () => {},
  };
  return e;
}
globalThis.document = { getElementById: el, addEventListener: () => {}, querySelector: () => null, querySelectorAll: () => [] };
globalThis.window = { addEventListener: () => {}, matchMedia: () => ({ matches: false }) };
Object.defineProperty(globalThis, "navigator", { configurable: true, value: { sendBeacon: () => true } });
let _currentLang = "en", _activeSection = "inbox", factsPin = { has_pin: false, unlocked: false };
const API = "";
function t(key) { return (LANG_DICT[_currentLang] || LANG_DICT["en"])[key] || key; }
function escapeHtml(str) { return String(str ?? "").replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";"); }
const toasts = [], confirms = [];
let confirmAnswer = true;
function showToast(msg, type) { toasts.push([msg, type]); }
function confirm(text) { confirms.push(text); return confirmAnswer; }
async function loadFactsPin() { return factsPin; }
function renderPinReset() {}
function pinValue(id) { return document.getElementById(id).value; }
function clearPinFields() {}
const requests = [];
let replies = [];          // answers in order; each {status, body}; the last one repeats
async function authFetch(url, init) {
  requests.push({ url, method: (init && init.method) || "GET", body: init && init.body ? JSON.parse(init.body) : null });
  const r = replies.length > 1 ? replies.shift() : replies[0] || { status: 200, body: {} };
  return { ok: r.status < 400, status: r.status, json: async () => r.body, clone() { return this; } };
}
const settle = () => new Promise((r) => setTimeout(r, 0));
"""

OPEN = [
    {"item_id": "i1", "type_id": "voice_note", "state": "proposed", "revision": 1, "received_at": "2026-12-10T08:30:00+00:00",
     "occurred_at": "2026-12-10T08:30:00+00:00", "state_at": "2026-12-10T08:30:00+00:00",
     "lines": ["call dad", "Keep this note"], "controls": ["accept", "discard"], "decision_option": None,
     "decision_surface": None, "failed_step": None},
    {"item_id": "i2", "type_id": "memory_submission", "state": "failed", "revision": 2,
     "received_at": "2026-12-10T08:00:00+00:00", "occurred_at": "2026-12-10T08:00:00+00:00",
     "state_at": "2026-12-10T08:30:00+00:00", "lines": ["Lukas Weber owns the Q3 budget"],
     "controls": ["retry", "discard"], "decision_option": None, "decision_surface": None, "failed_step": "process"},
]
DECIDED = [
    {"item_id": "i3", "type_id": "voice_note", "state": "done", "revision": 1, "received_at": "2026-12-09T08:00:00+00:00",
     "occurred_at": "2026-12-09T08:00:00+00:00", "state_at": "2026-12-09T09:00:00+00:00", "lines": ["call dad"],
     "controls": [], "decision_option": "accept", "decision_surface": "chat", "failed_step": None},
]


def _run(tmp_path: Path, body: str):
    script = "\n".join([_STRINGS_JS, _PRELUDE, _MEMORY_JS, _INBOX_JS,
                        f"const OPEN = {json.dumps(OPEN)}, DECIDED = {json.dumps(DECIDED)};",
                        "const listing = (open = OPEN, decided = DECIDED) => ({ status: 200, body: { open, decided } });",
                        "(async () => {\n" + body + "\n})().then((out) => process.stdout.write(JSON.stringify(out)));"])
    path = tmp_path / "inbox_ui.js"
    path.write_text(script, encoding="utf-8")
    out = subprocess.run(["node", str(path)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@_node
def test_the_tab_renders_the_open_items_with_their_controls_in_order_and_the_decided_ones(tmp_path):
    out = _run(tmp_path, """replies = [listing()]; await loadOwnerInbox();
      const html = els["owner-inbox-body"].innerHTML;
      return { html, buttons: [...html.matchAll(/data-item="(\\w+)" data-revision="(\\d+)" data-option="(\\w+)"[^>]*>([^<]*)</g)].map((m) => m.slice(1)),
        requests };""")
    assert out["requests"] == [{"url": "/api/user/inbox", "method": "GET", "body": None}]
    assert out["buttons"] == [["i1", "1", "accept", "Accept"], ["i1", "1", "discard", "Discard"],
                              ["i2", "2", "retry", "Retry"], ["i2", "2", "discard", "Discard"]]
    html = out["html"]
    assert "<blockquote>call dad</blockquote><p>Keep this note</p>" in html
    assert "Voice notes" in html and "From your assistants" in html and "Could not be processed" in html
    assert "Decided in the last 30 days" in html and "Accepted and done" in html and "in chat" in html


@_node
def test_a_transcript_with_markup_is_shown_as_text(tmp_path):
    out = _run(tmp_path, """const bad = { ...OPEN[0], lines: ['<b>call dad</b><script>alert(1)</script>'], item_id: 'i1"><img' };
      replies = [listing([bad], [])]; await loadOwnerInbox(); return els["owner-inbox-body"].innerHTML;""")
    assert "<script" not in out and "<b>" not in out and "<img" not in out
    assert "&#60;b&#62;call dad&#60;/b&#62;&#60;script&#62;" in out


@_node
def test_the_type_filter_offers_the_types_present_and_shows_only_that_type(tmp_path):
    out = _run(tmp_path, """replies = [listing()]; await loadOwnerInbox();
      const all = els["owner-inbox-body"].innerHTML;
      ownerInboxFilter("memory_submission"); const only = els["owner-inbox-body"].innerHTML;
      return { all, only };""")
    assert re.findall(r'<option value="([^"]+)"', out["all"]) == ["all", "voice_note", "memory_submission"]
    assert "All types" in out["all"] and "call dad" in out["all"] and "Lukas Weber" in out["all"]
    assert "Lukas Weber" in out["only"] and "call dad" not in out["only"]
    assert 'value="memory_submission" selected' in out["only"]


@_node
def test_one_type_shows_no_filter_and_an_empty_inbox_says_so(tmp_path):
    out = _run(tmp_path, """replies = [listing([OPEN[0]], [])]; await loadOwnerInbox(); const one = els["owner-inbox-body"].innerHTML;
      replies = [listing([], [])]; await loadOwnerInbox(); return [one, els["owner-inbox-body"].innerHTML];""")
    assert "<select" not in out[0]
    assert "Nothing is waiting for your decision." in out[1] and "Decided in" not in out[1]


@_node
def test_nothing_shows_while_the_tab_is_locked_and_forgetting_empties_it(tmp_path):
    out = _run(tmp_path, """replies = [listing()]; await loadOwnerInbox(); const shown = els["owner-inbox-body"].innerHTML.length > 0;
      forgetFacts(); const after = els["owner-inbox-body"].innerHTML;
      factsPin = { has_pin: true, unlocked: false }; renderOwnerInbox(); const locked = els["owner-inbox-body"].innerHTML;
      return [shown, after, locked];""")
    assert out == [True, "", ""]


@_node
def test_entering_a_locked_tab_raises_the_gate_on_the_inbox_section_and_reads_nothing(tmp_path):
    out = _run(tmp_path, """factsPin = { has_pin: true, unlocked: false }; await enterInbox();
      const locked = [els["section-inbox"].has("pin-locked"), els["section-memory"].has("pin-locked"), requests.length];
      factsPin = { has_pin: true, unlocked: true }; replies = [listing()]; await enterInbox(); await settle();
      return [locked, els["section-inbox"].has("pin-locked"), requests.length, els["owner-inbox-body"].innerHTML.length > 0];""")
    assert out == [[True, False, 0], False, 1, True]


@_node
def test_a_right_pin_on_the_inbox_tab_loads_the_inbox_not_the_facts(tmp_path):
    out = _run(tmp_path, """let browsed = 0; browseInit = () => { browsed += 1; };
      factsPin = { has_pin: true, unlocked: false }; els["section-inbox"].classList.add("pin-locked");
      els["facts-pin-input"].value = "0001";
      pinRequest = async () => ({ ok: true, status: 200, data: {} });
      replies = [listing()]; await unlockFacts(); await settle();
      return [browsed, els["section-inbox"].has("pin-locked"), requests.map((r) => r.url)];""")
    assert out == [0, False, ["/api/user/inbox"]]


@_node
def test_a_locked_answer_relocks_the_tab_and_forgets_what_it_showed(tmp_path):
    out = _run(tmp_path, """factsPin = { has_pin: true, unlocked: true }; replies = [listing()]; await loadOwnerInbox();
      replies = [{ status: 403, body: { error: "facts_locked" } }]; await ownerInboxDecide("i1", 1, "accept");
      return [els["section-inbox"].has("pin-locked"), factsPin.unlocked, els["owner-inbox-body"].innerHTML, toasts, requests.length];""")
    assert out == [True, False, "", [], 2]


@_node
def test_accept_posts_the_revision_and_the_option_then_reads_the_list_again(tmp_path):
    out = _run(tmp_path, """replies = [listing()]; await loadOwnerInbox();
      replies = [{ status: 200, body: { status: "applied", state: "done" } }, listing([OPEN[1]], DECIDED)];
      await ownerInboxDecide("i1", 1, "accept");
      return { requests: requests.slice(1), confirms, toasts, html: els["owner-inbox-body"].innerHTML };""")
    assert out["requests"] == [
        {"url": "/api/user/inbox/i1/decide", "method": "POST", "body": {"revision": 1, "option": "accept"}},
        {"url": "/api/user/inbox", "method": "GET", "body": None}]
    assert out["confirms"] == [] and out["toasts"] == []
    assert "call dad</blockquote><p>Keep" not in out["html"] and "Lukas Weber" in out["html"]


@_node
def test_discard_asks_first_and_a_no_sends_nothing(tmp_path):
    out = _run(tmp_path, """replies = [listing()]; await loadOwnerInbox(); confirmAnswer = false;
      await ownerInboxDecide("i1", 1, "discard"); const declined = requests.length;
      confirmAnswer = true; replies = [{ status: 200, body: {} }, listing([OPEN[1]], DECIDED)];
      await ownerInboxDecide("i1", 1, "discard");
      return [declined, confirms, requests.slice(1).map((r) => r.body)];""")
    assert out[0] == 1
    assert out[1] == ["Discard this item? It will not be kept."] * 2
    assert out[2] == [{"revision": 1, "option": "discard"}, None]


@_node
def test_a_409_toasts_that_the_item_changed_and_reloads_the_list(tmp_path):
    out = _run(tmp_path, """replies = [listing()]; await loadOwnerInbox();
      replies = [{ status: 409, body: { error: "stale" } }, listing([], DECIDED)];
      await ownerInboxDecide("i1", 1, "accept");
      return [toasts, requests.slice(1).map((r) => r.url), els["owner-inbox-body"].innerHTML.includes("call dad</blockquote><p>Keep")];""")
    assert out == [[["This item has changed since you opened the page. The list is refreshed.", "error"]],
                   ["/api/user/inbox/i1/decide", "/api/user/inbox"], False]


@_node
def test_a_refused_or_failed_decision_toasts_the_error_and_reloads(tmp_path):
    out = _run(tmp_path, """replies = [listing()]; await loadOwnerInbox();
      replies = [{ status: 400, body: { error: "option" } }, listing()]; await ownerInboxDecide("i1", 1, "accept");
      replies = [{ status: 500, body: { error: "Internal server error" } }, listing()]; await ownerInboxDecide("i1", 1, "accept");
      return [toasts, requests.length];""")
    assert out == [[["Could not save the decision. Try again.", "error"]] * 2, 5]


@_node
def test_a_failed_first_read_says_so(tmp_path):
    out = _run(tmp_path, """replies = [{ status: 500, body: {} }]; await loadOwnerInbox(); return els["owner-inbox-body"].innerHTML;""")
    assert "Could not load the inbox." in out


# ---------------------------------------------------------------------------------------------- strings and wiring

def _dicts():
    body = re.search(r"const LANG_DICT = \{(.*?)\n      \};", cabinet_source(), re.S).group(1)
    out = {}
    for lang in LANGS:
        block = re.search(rf"\n        {lang}: \{{(.*?)\n        \}},", body, re.S).group(1)
        out[lang] = dict(re.findall(r'^\s*"([\w.]+)": "((?:[^"\\]|\\.)*)",?$', block, re.M))
    return out


def test_every_inbox_key_is_in_all_four_languages_and_translated():
    dicts = _dicts()
    keys = sorted(k for k in dicts["en"] if k.startswith("inbox.") or k == "nav.inbox")
    assert len(keys) >= 25
    for lang in LANGS:
        assert [k for k in keys if not dicts[lang].get(k)] == [], lang
    same = [(lang, k) for lang in LANGS[1:] for k in keys if dicts[lang][k] == dicts["en"][k]]
    assert same == []
    slots = lambda s: sorted(re.findall(r"\{\w+\}", s))  # noqa: E731
    assert [(lang, k) for lang in LANGS[1:] for k in keys if slots(dicts[lang][k]) != slots(dicts["en"][k])] == []


def test_every_key_the_script_asks_for_exists():
    dicts = _dicts()
    literal = set(re.findall(r't\("(inbox\.[\w.]+)"\)', _INBOX_JS))
    prefixes = {"inbox.type.": ("voice_note", "memory_submission"), "inbox.option.": ("accept", "discard", "retry"),
                "inbox.state.": ("deferred", "failed"), "inbox.outcome.": ("accepted", "done", "discarded", "expired"),
                "inbox.by.": ("chat", "cabinet", "type")}
    asked = literal | {p + n for p, names in prefixes.items() for n in names}
    assert [k for k in sorted(asked) if k not in dicts["en"]] == []


def test_the_tab_is_in_the_menu_behind_the_shared_gate():
    page = cabinet_source()
    assert 'id="section-inbox"' in page and "navigate('inbox')" in page
    assert page.count('id="facts-pin-gate"') == 1
    assert page.index('id="facts-pin-gate"') > page.index('id="section-reminders"')
    assert "if (name === \"inbox\") enterInbox();" in page
    assert ".section.active.pin-locked ~ #facts-pin-gate" in page
