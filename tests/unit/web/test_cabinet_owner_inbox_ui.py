"""The Cabinet's Inbox tab (VOICE_NOTES_RFC §9.8), its page logic run under node: `cabinet-strings.js` + a DOM stand-in +
`cabinet-memory.js` (the shared facts-PIN gate, `forgetFacts`, `factsFetch`) + `cabinet-inbox.js`. The tab is a plain,
type-agnostic list: each note shows the type's `lines` as given, in order, as escaped text (the page reads no field out of
them), then its status (new, being processed, handed to the bot, failed); Retry only on a failed note; one "Process now" while any note is new; nothing while
locked or after `forgetFacts`; and every `inbox.*` key exists in the four languages. Notes are the invented universe's:
"call dad" (a voice note), "Dry garden shed" (a project); ids `n1`.."""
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

def _note(item_id, status, **over):
    base = {"item_id": item_id, "type_id": "voice_note", "status": status, "occurred_at": "2026-12-10T08:30:00+00:00",
            "received_at": "2026-12-10T08:31:00+00:00", "status_at": "2026-12-10T09:00:00+00:00",
            "lines": ["2026-12-10 03:30", "12 s", "call dad", "workspace:inbox/voice/2026-12-10-0330.m4a"],
            "schedule": None, "next_run_at": None, "failed_step": None}
    base.update(over)
    return base


NOTES = [
    _note("n1", "new", schedule="daily", next_run_at="2026-12-11T13:30:00+00:00"),
    _note("n2", "processing", lines=["2026-12-10 03:00", "40 s", "(cut short)", "Dry garden shed: order the door",
                                     "workspace:inbox/voice/2026-12-10-0300.m4a"]),
    _note("n3", "handed", status_at="2026-12-10T14:00:00+00:00"),
    _note("n4", "failed", failed_step="prepare"),
]


def _run(tmp_path: Path, body: str):
    script = "\n".join([_STRINGS_JS, _PRELUDE, _MEMORY_JS, _INBOX_JS,
                        f"process.env.TZ = 'America/New_York'; const NOTES = {json.dumps(NOTES)};",
                        "const listing = (notes = NOTES) => ({ status: 200, body: { notes } });",
                        "(async () => {\n" + body + "\n})().then((out) => process.stdout.write(JSON.stringify(out)));"])
    path = tmp_path / "inbox_ui.js"
    path.write_text(script, encoding="utf-8")
    out = subprocess.run(["node", str(path)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def _card(html: str, item_id: str) -> str:
    start = html.index(f'<div class="c-oi-item c-oi-')
    cards = re.split(r'(?=<div class="c-oi-item )', html[start:])
    return next(c for c in cards if f'data-item="{item_id}"' in c.split("\n")[0])


@_node
def test_each_note_shows_its_lines_as_given_in_order_then_its_status(tmp_path):
    out = _run(tmp_path, """replies = [listing()]; await loadOwnerInbox();
      return { html: els["owner-inbox-body"].innerHTML, requests };""")
    assert out["requests"] == [{"url": "/api/user/inbox", "method": "GET", "body": None}]
    html = out["html"]
    n1, n2, n3, n4 = (_card(html, i) for i in ("n1", "n2", "n3", "n4"))
    for card, note in zip((n1, n2, n3, n4), NOTES):
        shown = re.findall(r"<p>(.*?)</p>", card[:card.index('<div class="c-hint c-oi-status">')])
        assert shown == [line for line in note["lines"]]               # every line, as given, in order, nothing dropped
    assert "workspace:inbox/voice/2026-12-10-0330.m4a" in n1          # the server's own text, not reshaped by the page
    assert "(cut short)" in n2 and "<blockquote" not in html and "File:" not in html
    assert "New · processed at 08:30" in n1                          # 13:30 UTC in the America/New_York zone the test sets
    assert "Being processed" in n2
    assert "Handed to the bot · " in n3 and "Dec 10, 2026" in n3
    assert "Could not be processed" in n4


@_node
def test_the_page_reads_no_field_out_of_the_lines_whatever_the_type_wrote(tmp_path):
    out = _run(tmp_path, """const odd = { ...NOTES[0], type_id: "bank_event", lines: ["12 s", "Payment of 40 EUR", "(cut short)", "workspace:x"] };
      replies = [listing([odd])]; await loadOwnerInbox(); return els["owner-inbox-body"].innerHTML;""")
    assert re.findall(r"<p>(.*?)</p>", out) == ["12 s", "Payment of 40 EUR", "(cut short)", "workspace:x"]


@_node
def test_a_new_note_on_no_clock_says_when_you_ask(tmp_path):
    out = _run(tmp_path, """replies = [listing([{ ...NOTES[0], schedule: "on_demand", next_run_at: null }])]; await loadOwnerInbox();
      return els["owner-inbox-body"].innerHTML;""")
    assert "New · processed when you ask" in out and "processed at" not in out


@_node
def test_retry_shows_on_a_failed_note_only_and_nothing_else_decides(tmp_path):
    out = _run(tmp_path, """replies = [listing()]; await loadOwnerInbox(); return els["owner-inbox-body"].innerHTML;""")
    assert re.findall(r'<button[^>]*data-item="(\w+)"[^>]*>([^<]*)<', out) == [("n4", "Retry")]
    for gone in ("Accept", "Discard", "To Cabinet", "Edit", "data-option", "data-revision", "<select"):
        assert gone not in out


@_node
def test_only_the_notes_the_server_sent_are_listed_no_discarded_one(tmp_path):
    out = _run(tmp_path, """replies = [listing([NOTES[0], NOTES[2]])]; await loadOwnerInbox();
      return els["owner-inbox-body"].innerHTML;""")
    assert out.count('class="c-oi-item') == 2 and "Discarded" not in out and "Being processed" not in out


@_node
def test_a_transcript_with_markup_is_shown_as_text(tmp_path):
    out = _run(tmp_path, """const bad = _n('n1"><img', ['2026-12-10 03:30', '<b>call dad</b><script>alert(1)</script>', 'workspace:<i>']);
      function _n(id, lines) { return { ...NOTES[3], item_id: id, lines }; }
      replies = [listing([bad])]; await loadOwnerInbox(); return els["owner-inbox-body"].innerHTML;""")
    assert "<script" not in out and "<b>" not in out and "<img" not in out and "<i>" not in out
    assert "&#60;b&#62;call dad&#60;/b&#62;&#60;script&#62;" in out


@_node
def test_an_empty_list_and_a_failed_first_read_say_so(tmp_path):
    out = _run(tmp_path, """replies = [listing([])]; await loadOwnerInbox(); const empty = els["owner-inbox-body"].innerHTML;
      ownerInboxLoaded = false; replies = [{ status: 500, body: {} }]; await loadOwnerInbox();
      return [empty, els["owner-inbox-body"].innerHTML];""")
    assert "No voice notes yet." in out[0] and "Process now" not in out[0]
    assert "Could not load the inbox." in out[1]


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


# ---------------------------------------------------------------------------------------------- retry

@_node
def test_retry_posts_no_body_to_the_retry_route_then_reads_the_list_again(tmp_path):
    out = _run(tmp_path, """replies = [listing()]; await loadOwnerInbox();
      replies = [{ status: 200, body: { status: "retried" } }, listing(NOTES.slice(0, 3))];
      await ownerInboxRetry("n4");
      return { requests: requests.slice(1), toasts, html: els["owner-inbox-body"].innerHTML };""")
    assert out["requests"] == [{"url": "/api/user/inbox/n4/retry", "method": "POST", "body": None},
                               {"url": "/api/user/inbox", "method": "GET", "body": None}]
    assert out["toasts"] == [] and "Retry" not in out["html"]


@_node
def test_a_409_toasts_that_the_note_changed_and_reloads_the_list(tmp_path):
    out = _run(tmp_path, """replies = [listing()]; await loadOwnerInbox();
      replies = [{ status: 409, body: { error: "stale" } }, listing(NOTES.slice(0, 3))];
      await ownerInboxRetry("n4");
      return [toasts, requests.slice(1).map((r) => r.url)];""")
    assert out == [[["This note has changed since you opened the page. The list is refreshed.", "error"]],
                   ["/api/user/inbox/n4/retry", "/api/user/inbox"]]


@_node
def test_a_refused_or_failed_retry_toasts_the_error_and_reloads(tmp_path):
    out = _run(tmp_path, """replies = [listing()]; await loadOwnerInbox();
      replies = [{ status: 404, body: { error: "not_found" } }, listing()]; await ownerInboxRetry("n4");
      replies = [{ status: 500, body: { error: "Internal server error" } }, listing()]; await ownerInboxRetry("n4");
      return [toasts, requests.length];""")
    assert out == [[["Could not retry. Try again.", "error"]] * 2, 5]


@_node
def test_a_locked_answer_relocks_the_tab_and_forgets_what_it_showed(tmp_path):
    out = _run(tmp_path, """factsPin = { has_pin: true, unlocked: true }; replies = [listing()]; await loadOwnerInbox();
      replies = [{ status: 403, body: { error: "facts_locked" } }]; await ownerInboxRetry("n4");
      return [els["section-inbox"].has("pin-locked"), factsPin.unlocked, els["owner-inbox-body"].innerHTML, toasts, requests.length];""")
    assert out == [True, False, "", [["Enter your PIN: the action was not done.", "error"]], 2]


# ---------------------------------------------------------------------------------------------- process now

@_node
def test_process_now_shows_while_a_note_is_new_and_only_then(tmp_path):
    out = _run(tmp_path, """replies = [listing()]; await loadOwnerInbox(); const withNew = els["owner-inbox-body"].innerHTML;
      replies = [listing(NOTES.slice(1))]; await loadOwnerInbox(); return [withNew, els["owner-inbox-body"].innerHTML];""")
    assert out[0].count("Process now") == 1 and "Process now" not in out[1]


@_node
def test_process_now_posts_the_type_shows_processing_and_reads_the_list_again(tmp_path):
    out = _run(tmp_path, """replies = [listing()]; await loadOwnerInbox(); ownerInboxReloadMs = 0;
      replies = [{ status: 200, body: { status: "started" } }, listing(NOTES.slice(1))];
      const pressing = ownerInboxProcessAll();
      const during = els["owner-inbox-body"].innerHTML;
      await pressing;
      return { during, after: els["owner-inbox-body"].innerHTML, requests: requests.slice(1), toasts };""")
    assert re.search(r"<button[^>]* disabled[^>]*>Processing…<", out["during"])
    assert out["requests"] == [{"url": "/api/user/inbox/process", "method": "POST", "body": {"type": "voice_note"}},
                               {"url": "/api/user/inbox", "method": "GET", "body": None}]
    assert "Process" not in out["after"] and out["toasts"] == []


@_node
def test_process_now_with_nothing_ready_or_a_failure_toasts_and_reloads(tmp_path):
    out = _run(tmp_path, """replies = [listing()]; await loadOwnerInbox(); ownerInboxReloadMs = 0;
      replies = [{ status: 200, body: { status: "nothing" } }, listing()]; await ownerInboxProcessAll();
      replies = [{ status: 503, body: { error: "not_started" } }, listing()]; await ownerInboxProcessAll();
      return [toasts, requests.slice(1).map((r) => r.url), els["owner-inbox-body"].innerHTML.includes("Processing")];""")
    assert out[0] == [["Nothing is ready to process yet.", "success"],
                      ["Could not start processing. Try again.", "error"]]
    assert out[1] == ["/api/user/inbox/process", "/api/user/inbox"] * 2 and out[2] is False


@_node
def test_a_locked_answer_to_process_now_relocks_the_tab_and_reads_nothing(tmp_path):
    out = _run(tmp_path, """factsPin = { has_pin: true, unlocked: true }; replies = [listing()]; await loadOwnerInbox();
      replies = [{ status: 403, body: { error: "facts_locked" } }]; await ownerInboxProcessAll();
      return [els["section-inbox"].has("pin-locked"), els["owner-inbox-body"].innerHTML, toasts, requests.length];""")
    assert out == [True, "", [["Enter your PIN: the action was not done.", "error"]], 2]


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
    assert len(keys) >= 16
    for lang in LANGS:
        assert [k for k in keys if not dicts[lang].get(k)] == [], lang
    same = [(lang, k) for lang in LANGS[1:] for k in keys if dicts[lang][k] == dicts["en"][k]]
    assert same == []
    slots = lambda s: sorted(re.findall(r"\{\w+\}", s))  # noqa: E731
    assert [(lang, k) for lang in LANGS[1:] for k in keys if slots(dicts[lang][k]) != slots(dicts["en"][k])] == []


def test_every_key_the_script_asks_for_exists_and_the_deleted_controls_have_no_strings():
    dicts = _dicts()
    literal = set(re.findall(r't\("(inbox\.[\w.]+)"\)', _INBOX_JS))
    asked = literal | {f"inbox.status.{s}" for s in ("new", "processing", "handed", "failed")}
    for lang in LANGS:
        assert [k for k in sorted(asked) if k not in dicts[lang]] == [], lang
        dead = [k for k in dicts[lang] if k.startswith(("inbox.option.", "inbox.outcome.", "inbox.state.", "inbox.by.",
                "admin.inbox_to_cabinet_days.", "admin.inbox_digest_max_items."))]
        assert dead == [], lang


def test_the_tab_is_in_the_menu_behind_the_shared_gate():
    page = cabinet_source()
    assert 'id="section-inbox"' in page and "navigate('inbox')" in page
    assert page.count('id="facts-pin-gate"') == 1
    assert page.index('id="facts-pin-gate"') > page.index('id="section-reminders"')
    assert "if (name === \"inbox\") enterInbox();" in page
    assert ".section.active.pin-locked ~ #facts-pin-gate" in page


# ---------------------------------------------------------------------------------------------- the unlock's clock

@_node
def test_a_page_whose_unlock_ends_locks_itself_and_shows_the_gate(tmp_path):
    out = _run(tmp_path, """const soon = new Date(Date.now() + 40).toISOString();
      factsPin = { has_pin: true, unlocked: true, unlocked_until: soon }; replies = [listing()]; await loadOwnerInbox();
      armFactsExpiry();
      const before = [els["section-inbox"].has("pin-locked"), els["owner-inbox-body"].innerHTML !== ""];
      await new Promise((r) => setTimeout(r, 150));
      return [before, els["section-inbox"].has("pin-locked"), factsPin.unlocked, els["owner-inbox-body"].innerHTML,
        toasts, requests.length];""")
    assert out == [[False, True], True, False, "", [], 1]


@_node
def test_an_unlock_end_already_past_locks_at_once_and_an_open_ended_one_never_arms(tmp_path):
    out = _run(tmp_path, """factsPin = { has_pin: true, unlocked: true, unlocked_until: "2020-01-01T00:00:00+00:00" };
      armFactsExpiry(); await new Promise((r) => setTimeout(r, 30));
      const past = [els["section-inbox"].has("pin-locked"), factsPin.unlocked];
      els["section-inbox"].classList.remove("pin-locked");
      factsPin = { has_pin: false, unlocked: false, unlocked_until: null }; armFactsExpiry();
      await new Promise((r) => setTimeout(r, 30));
      return [past, els["section-inbox"].has("pin-locked")];""")
    assert out == [[True, False], False]


@_node
def test_a_change_refused_as_locked_toasts_once_for_every_caller_and_a_read_does_not(tmp_path):
    out = _run(tmp_path, """factsPin = { has_pin: true, unlocked: true };
      replies = [{ status: 403, body: { error: "facts_locked" } }];
      await factsFetch("/api/user/anything", { method: "POST" });
      const afterPost = toasts.slice();
      factsPin = { has_pin: true, unlocked: true };
      await factsFetch("/api/user/anything");
      await factsFetch("/api/user/anything", { method: "get" });
      return [afterPost, toasts.length, requests.map((r) => r.method)];""")
    assert out == [[["Enter your PIN: the action was not done.", "error"]], 1, ["POST", "GET", "get"]]


@_node
def test_another_403_on_a_change_shows_no_pin_toast(tmp_path):
    out = _run(tmp_path, """replies = [{ status: 403, body: { error: "Not authorized" } }];
      await factsFetch("/api/user/anything", { method: "POST" }); return toasts;""")
    assert out == []


def test_the_not_done_toast_exists_in_all_four_languages():
    for lang in LANGS:
        block = re.search(rf"\n        {lang}: \{{(.*?)\n        \}},", _STRINGS_JS, re.S).group(1)
        assert '"pin.action_not_done"' in block, lang
