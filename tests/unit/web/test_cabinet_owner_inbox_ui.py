"""The Cabinet's Inbox tab (VOICE_NOTES_RFC §9.8), its page logic run under node: `cabinet-strings.js` + a DOM stand-in +
`cabinet-memory.js` (the shared facts-PIN gate, `forgetFacts`, `factsFetch`) + `cabinet-inbox.js`. The tab is
type-agnostic: an item is drawn from its structured `card` (the type's text lines as given, in order, as escaped text;
the page parses no text, so a voice note's length or cut mark comes only from its own fields), then its status (new,
being prepared, handed to the bot, failed); Retry only inside an opened failed item; "Process now" on a box's row while
that box has a new item; nothing while locked or after `forgetFacts`; and every `inbox.*` key exists in the four
languages. Notes are the invented universe's: "call dad" (a voice note), "Dry garden shed" (a project); ids `n1`.."""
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

def _voice_card(*text, **over):
    """A voice note's card as the server sends it (`_card_json`): its transcript's lines, the first as the title."""
    card = {"title": text[0] if text else "", "text": list(text), "files": [], "sender": None, "sender_kind": None,
            "duration_s": 12.0, "cut_short": False, "file": "references/voice-notes/2026-12/2026-12-10-0330-n1.md"}
    card.update(over)
    return card


def _note(item_id, status, **over):
    base = {"item_id": item_id, "type_id": "voice_note", "status": status, "occurred_at": "2026-12-10T08:30:00+00:00",
            "received_at": "2026-12-10T08:31:00+00:00", "status_at": "2026-12-10T09:00:00+00:00",
            "card": _voice_card("call dad"), "read_note": None,
            "schedule": None, "next_run_at": None, "failed_step": None}
    base.update(over)
    return base


NOTES = [
    _note("n1", "new", schedule="daily", next_run_at="2026-12-11T13:30:00+00:00"),
    _note("n2", "processing", card=_voice_card("Dry garden shed: order the door", "and ask about the felt",
                                               duration_s=40.0, cut_short=True)),
    _note("n3", "handed", status_at="2026-12-10T14:00:00+00:00"),
    _note("n4", "failed", failed_step="prepare"),
]
# The voice box, idle, as the list's `boxes` carries it: its row holds "Process now" and the failed items.
VOICE_BOX = {"box": "voice_note", "run": {"state": "idle", "requested_at": None, "started_at": None, "done": None,
                                          "total": None}, "last_result": None, "last_run_at": None}


def _run(tmp_path: Path, body: str):
    script = "\n".join([_STRINGS_JS, _PRELUDE, _MEMORY_JS, _INBOX_JS,
                        f"process.env.TZ = 'America/New_York'; const NOTES = {json.dumps(NOTES)};",
                        f"const VOICE_BOX = {json.dumps(VOICE_BOX)};",
                        "const listing = (notes = NOTES, boxes = [VOICE_BOX]) => ({ status: 200, body: { boxes, notes } });",
                        "const NO_SCHEDULES = { status: 200, body: { boxes: [] } };",
                        # the whole tab: the boxes and the records' head, then the records (a child the stand-in keeps apart)
                        'const tabHtml = () => els["owner-inbox-body"].innerHTML + els["oi-records"].innerHTML;',
                        # one item opened in place, its tab returned, and closed again
                        "const opened = (key) => { ownerInboxToggle(key); const html = tabHtml(); ownerInboxToggle(key); return html; };",
                        "(async () => {\n" + body + "\n})().then((out) => process.stdout.write(JSON.stringify(out)));"])
    path = tmp_path / "inbox_ui.js"
    path.write_text(script, encoding="utf-8")
    out = subprocess.run(["node", str(path)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def _body(html: str) -> str:
    """The one opened item's body: from its `c-row-body` to the next row (or the end)."""
    start = html.index('<div class="c-row-body">')
    rest = re.search(r'<button type="button" class="c-row|<div class="c-row">', html[start:])
    return html[start:start + rest.start()] if rest else html[start:]


# The page's clock for the tests that open notes: 10 Dec 2026, 09:00 in New York, so every note of NOTES is "today".
_TODAY = 'ownerInboxNow = () => new Date("2026-12-10T14:00:00Z");'


@_node
def test_each_note_shows_its_cards_text_as_given_in_order_then_its_status(tmp_path):
    out = _run(tmp_path, _TODAY + """replies = [listing()]; await loadOwnerInbox(); const reads = requests.slice();
      const bodies = NOTES.map((n) => opened("list:" + n.item_id));
      return { bodies, requests: reads, html: tabHtml() };""")
    assert out["requests"] == [{"url": "/api/user/inbox", "method": "GET", "body": None}]
    n1, n2, n3, n4 = (_body(b) for b in out["bodies"])
    for body, note in zip((n1, n2, n3, n4), NOTES):
        shown = re.findall(r"<p>(.*?)</p>", body)
        assert shown == note["card"]["text"]                            # every line, as given, in order, nothing dropped
    assert "<blockquote" not in out["html"] and "File:" not in out["html"]
    assert "40 sec · cut short" in n2 and "cut short" not in n1          # from the card's own fields
    assert "New · processed at 08:30" in n1                          # 13:30 UTC in the America/New_York zone the test sets
    assert "Being prepared…" in n2
    assert "Handed to the bot Dec 10, 2026" in n3
    assert "Could not be processed" in n4


@_node
def test_the_page_reads_no_field_out_of_the_cards_text_whatever_the_type_wrote(tmp_path):
    out = _run(tmp_path, _TODAY + """const odd = { ...NOTES[0], type_id: "bank_event", card: { title: "Invoice FA-0137", text: ["12 s",
        "Invoice FA-0137, 249,00 EUR", "(cut short)", "workspace:x"], files: [], sender: null, sender_kind: null,
        duration_s: null, cut_short: false, file: null } };
      replies = [listing([odd], [])]; await loadOwnerInbox(); return [tabHtml(), opened("list:n1")];""")
    closed, body = out[0], _body(out[1])
    assert re.findall(r"<p>(.*?)</p>", body) == ["12 s", "Invoice FA-0137, 249,00 EUR", "(cut short)", "workspace:x"]
    assert "Invoice FA-0137</span>" in closed and "12 s</span>" not in closed     # the title is the card's, not a line
    assert re.findall(r'<p class="c-hint">([^<]*)</p>', body) == [               # no length, no cut mark: its fields say none
        "Recorded by you · Dec 10, 2026, 3:30 AM", "New · processed at 08:30"]


@_node
def test_a_new_note_on_no_clock_says_when_you_ask(tmp_path):
    out = _run(tmp_path, _TODAY + """replies = [listing([{ ...NOTES[0], schedule: "on_demand", next_run_at: null }])];
      await loadOwnerInbox(); return [tabHtml(), opened("list:n1")];""")
    assert "1 new · processed when you ask" in out[0]                       # the box's row
    assert "New · processed when you ask" in _body(out[1]) and "processed at" not in out[0] + out[1]


@_node
def test_retry_shows_inside_an_opened_failed_note_only_and_nothing_else_decides(tmp_path):
    out = _run(tmp_path, _TODAY + """replies = [listing()]; await loadOwnerInbox(); const closed = tabHtml();
      const each = {}; for (const n of NOTES) { each[n.item_id] = opened("list:" + n.item_id); }
      return { closed, each, top: opened("top:n4") };""")
    buttons = lambda html: re.findall(r'<button[^>]*data-item="(\w+)"[^>]*>([^<]*)<', html)  # noqa: E731
    assert buttons(out["closed"]) == []                                        # Retry lives in the opened body only
    assert {k: buttons(v) for k, v in out["each"].items()} == {"n1": [], "n2": [], "n3": [], "n4": [("n4", "Retry")]}
    assert buttons(_body(out["each"]["n4"])) == [("n4", "Retry")] and buttons(out["top"]) == [("n4", "Retry")]
    for gone in ("Accept", "Discard", "To Cabinet", "Edit", "data-option", "data-revision", "<select"):
        assert gone not in out["closed"] + "".join(out["each"].values())


@_node
def test_only_the_notes_the_server_sent_are_listed_no_discarded_one(tmp_path):
    out = _run(tmp_path, _TODAY + """replies = [listing([NOTES[0], NOTES[2]])]; await loadOwnerInbox(); return tabHtml();""")
    assert re.findall(r'data-open="(\w+:\w+)"', out) == ["list:n1", "list:n3"]
    assert "Discarded" not in out and "Preparing" not in out and "Failed" not in out


@_node
def test_a_transcript_with_markup_is_shown_as_text(tmp_path):
    out = _run(tmp_path, _TODAY + """const evil = '<b>call dad</b><script>alert(1)</script>';
      const bad = { ...NOTES[3], item_id: 'n1"><img', card: { title: evil, text: ["2026-12-10 03:30", evil],
        files: [{ name: "<i>a.m4a", kind: "<i>", size: 9 }], sender: "<u>app", sender_kind: "app", duration_s: null,
        cut_short: false, file: "workspace:<i>" } };
      replies = [listing([bad])]; await loadOwnerInbox(); return [tabHtml(), opened('list:n1"><img')];""")
    whole = out[0] + out[1]
    assert "<script" not in whole and "<b>" not in whole and "<img" not in whole and "<i>" not in whole
    assert "<u>" not in whole
    escaped = "&#60;b&#62;call dad&#60;/b&#62;&#60;script&#62;"
    assert escaped in out[0] and _body(out[1]).count(escaped) == 1        # the title in its row, the line in the body
    assert 'data-item="n1&#34;&#62;&#60;img"' in out[1] and "&#60;i&#62;a.m4a" in out[1] and "&#60;u&#62;app" in out[1]


@_node
def test_an_empty_list_and_a_failed_first_read_say_so(tmp_path):
    out = _run(tmp_path, """replies = [listing([])]; await loadOwnerInbox(); const empty = tabHtml();
      ownerInboxLoaded = false; replies = [{ status: 500, body: {} }]; await loadOwnerInbox();
      return [empty, els["owner-inbox-body"].innerHTML];""")
    assert "Nothing in the inbox yet." in out[0] and "Process now" not in out[0]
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
      factsPin = { has_pin: true, unlocked: true }; replies = [listing(), NO_SCHEDULES]; await enterInbox(); await settle();
      return [locked, els["section-inbox"].has("pin-locked"), requests.map((r) => r.url),
              els["owner-inbox-body"].innerHTML.length > 0];""")
    assert out == [[True, False, 0], False, ["/api/user/inbox", "/api/user/inbox/schedules"], True]


@_node
def test_a_right_pin_on_the_inbox_tab_loads_the_inbox_not_the_facts(tmp_path):
    out = _run(tmp_path, """let browsed = 0; browseInit = () => { browsed += 1; };
      factsPin = { has_pin: true, unlocked: false }; els["section-inbox"].classList.add("pin-locked");
      els["facts-pin-input"].value = "0001";
      pinRequest = async () => ({ ok: true, status: 200, data: {} });
      replies = [listing(), NO_SCHEDULES]; await unlockFacts(); await settle();
      return [browsed, els["section-inbox"].has("pin-locked"), requests.map((r) => r.url)];""")
    assert out == [0, False, ["/api/user/inbox", "/api/user/inbox/schedules"]]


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
def test_process_now_shows_on_a_boxs_row_while_that_box_has_a_new_note_and_only_then(tmp_path):
    out = _run(tmp_path, """const money = { ...VOICE_BOX, box: "money_transaction" };
      const handedMoney = { ...NOTES[2], item_id: "m1", type_id: "money_transaction" };
      replies = [listing([...NOTES, handedMoney], [VOICE_BOX, money])]; await loadOwnerInbox(); const withNew = tabHtml();
      replies = [listing([...NOTES.slice(1), handedMoney], [VOICE_BOX, money])]; await loadOwnerInbox();
      return [withNew, tabHtml()];""")
    assert re.findall(r'data-box="(\w+)" onclick="ownerInboxProcessNow\(this\.dataset\.box\)">Process now<', out[0]) == [
        "voice_note"]                                                   # the voice box has n1 new; the money box none
    assert out[0].count("Process now") == 1 and "Process now" not in out[1]


@_node
def test_process_now_posts_the_type_shows_processing_and_reads_the_list_again(tmp_path):
    out = _run(tmp_path, """replies = [listing()]; await loadOwnerInbox(); ownerInboxReloadMs = 0;
      replies = [{ status: 200, body: { status: "started" } }, listing(NOTES.slice(1))];
      const pressing = ownerInboxProcessNow("voice_note");
      const during = els["owner-inbox-body"].innerHTML;
      await pressing;
      return { during, after: els["owner-inbox-body"].innerHTML, requests: requests.slice(1), toasts };""")
    assert re.search(r"<button[^>]* disabled[^>]*>Starting…<", out["during"])
    assert out["requests"] == [{"url": "/api/user/inbox/process", "method": "POST", "body": {"type": "voice_note"}},
                               {"url": "/api/user/inbox", "method": "GET", "body": None}]
    assert "Process" not in out["after"] and out["toasts"] == []


@_node
def test_process_now_with_nothing_ready_or_a_failure_toasts_and_reloads(tmp_path):
    out = _run(tmp_path, """replies = [listing()]; await loadOwnerInbox(); ownerInboxReloadMs = 0;
      replies = [{ status: 200, body: { status: "nothing" } }, listing()]; await ownerInboxProcessNow("voice_note");
      replies = [{ status: 503, body: { error: "not_started" } }, listing()]; await ownerInboxProcessNow("voice_note");
      return [toasts, requests.slice(1).map((r) => r.url), els["owner-inbox-body"].innerHTML.includes("Starting…")];""")
    assert out[0] == [["Nothing is ready to process yet.", "success"],
                      ["Could not start processing. Try again.", "error"]]
    assert out[1] == ["/api/user/inbox/process", "/api/user/inbox"] * 2 and out[2] is False


@_node
def test_a_locked_answer_to_process_now_relocks_the_tab_and_reads_nothing(tmp_path):
    out = _run(tmp_path, """factsPin = { has_pin: true, unlocked: true }; replies = [listing()]; await loadOwnerInbox();
      replies = [{ status: 403, body: { error: "facts_locked" } }]; await ownerInboxProcessNow("voice_note");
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


# ---------------------------------------------------------------------------------------------- a box's run

_BOXES = r"""
const RESULT = { finished_at: "2026-12-16T08:34:00+00:00", handed: 20, not_read: 1, left: 0 };
function box(state, over = {}) {
  const run = { state, requested_at: null, started_at: null, done: null, total: null, ...(over.run || {}) };
  return { box: "voice_note", last_result: null, last_run_at: null, ...over, run };
}
const money = { box: "money_transaction", run: { state: "idle", requested_at: null, started_at: null, done: null, total: null },
                last_result: null, last_run_at: null };
const withBoxes = (boxes, notes = NOTES) => ({ status: 200, body: { boxes: [...boxes, money], notes } });
const QUEUED = box("queued", { run: { requested_at: "2026-12-16T08:30:00+00:00" } });
const RUNNING = box("running", { run: { started_at: "2026-12-16T08:30:05+00:00", done: 3, total: 12 } });
const DONE = box("idle", { last_result: RESULT, last_run_at: RESULT.finished_at });
"""


def _runs(tmp_path: Path, body: str):
    return _run(tmp_path, _BOXES + body)


@_node
def test_a_run_shows_queued_then_running_n_of_m_with_a_native_bar_then_its_result_and_toasts_it_once(tmp_path):
    out = _runs(tmp_path, """replies = [withBoxes([QUEUED])]; await loadOwnerInbox(); const queued = els["owner-inbox-body"].innerHTML;
      replies = [withBoxes([RUNNING])]; await loadOwnerInbox(true); const running = els["owner-inbox-body"].innerHTML;
      const during = toasts.length;
      replies = [withBoxes([DONE])]; await loadOwnerInbox(true); const done = els["owner-inbox-body"].innerHTML;
      replies = [withBoxes([DONE])]; await loadOwnerInbox(true);
      return { queued, running, done, during, toasts };""")
    queued, running, done = out["queued"], out["running"], out["done"]
    assert "Run queued · you can close the page" in queued and '<span class="c-chip c-chip-run"><span class="c-dot"></span>Queued' in queued
    assert "Voice notes" in queued and "Money transactions" not in queued        # a box with nothing to say is not shown
    assert "Process now" not in queued and "Process now" not in running         # no second press while it is on
    assert "Processing: 3 of 12" in running and '<progress class="c-progress" max="12" value="3"></progress>' in running
    assert "Running" in running and "Last run" not in running
    assert "Last run " in done and ": handed 20, not read 1" in done and "<progress" not in done and "c-chip-run" not in done
    assert "Process now" in done                                                  # a new note and no run: it can start
    assert out["during"] == 0 and out["toasts"] == [["Voice notes: handed 20, not read 1", "success"]]
    assert "style=" not in queued + running + done


@_node
def test_a_reload_mid_run_shows_the_run_from_the_server_and_toasts_nothing_it_already_had(tmp_path):
    out = _runs(tmp_path, """const mid = box("running", { run: { started_at: "2026-12-16T08:30:05+00:00", done: 7, total: 45 },
                                                last_result: RESULT, last_run_at: RESULT.finished_at });
      replies = [withBoxes([mid])]; await enterInbox(); await settle();
      return { html: els["owner-inbox-body"].innerHTML, toasts };""")
    assert "Processing: 7 of 45" in out["html"] and 'max="45" value="7"' in out["html"]
    assert out["toasts"] == []


@_node
def test_a_run_its_type_does_not_count_shows_running_without_a_bar_and_an_interrupted_one_says_so(tmp_path):
    out = _runs(tmp_path, """const uncounted = box("running", { run: { started_at: "2026-12-16T08:30:05+00:00" } });
      replies = [withBoxes([uncounted])]; await loadOwnerInbox(); const running = els["owner-inbox-body"].innerHTML;
      const cut = box("interrupted", { run: { started_at: "2026-12-16T08:30:05+00:00", done: 7, total: 45 },
                                       last_run_at: "2026-12-15T08:30:00+00:00" });
      replies = [withBoxes([cut])]; await loadOwnerInbox(); const interrupted = els["owner-inbox-body"].innerHTML;
      return [running, interrupted];""")
    running, interrupted = out
    assert "Processing · " not in running and "<span class=\"c-row-sub\">Processing</span>" in running
    assert "<progress" not in running and "started at " in running
    assert "The last run stopped before it finished." in interrupted and "c-chip-warn" in interrupted
    assert "Last run " in interrupted and "Process now" in interrupted and "<progress" not in interrupted


@_node
def test_the_list_is_polled_only_while_a_run_is_queued_or_going_and_stops_when_it_ends(tmp_path):
    out = _runs(tmp_path, """document.visibilityState = "visible"; ownerInboxReloadMs = 5;
      replies = [withBoxes([QUEUED]), withBoxes([RUNNING]), withBoxes([DONE])];
      await loadOwnerInbox(); await new Promise((r) => setTimeout(r, 120));
      return { reads: requests.length, timer: _inboxPollTimer, toasts };""")
    assert out == {"reads": 3, "timer": None, "toasts": [["Voice notes: handed 20, not read 1", "success"]]}


@_node
def test_no_poll_while_the_page_is_hidden_the_section_is_another_or_the_gate_shows(tmp_path):
    out = _runs(tmp_path, """ownerInboxReloadMs = 5;
      document.visibilityState = "hidden"; replies = [withBoxes([QUEUED])]; await loadOwnerInbox();
      const hidden = _inboxPollTimer;
      document.visibilityState = "visible"; _activeSection = "memory"; await loadOwnerInbox();
      const elsewhere = _inboxPollTimer;
      _activeSection = "inbox"; await loadOwnerInbox(); const armed = _inboxPollTimer !== null;
      showFactsGate(); const gated = _inboxPollTimer;
      await new Promise((r) => setTimeout(r, 40));
      return [hidden, elsewhere, armed, gated, requests.length];""")
    assert out == [None, None, True, None, 3]


def test_navigate_stops_the_inbox_poll_and_the_page_sets_no_inline_style():
    shell = (STATIC / "cabinet-shell.js").read_text(encoding="utf-8")
    navigate = shell[shell.index("function navigate(name)"):shell.index('if (name === "inbox") enterInbox();')]
    assert "stopInboxPoll()" in navigate
    assert "style=" not in _INBOX_JS and "_inboxPollTimer = setTimeout(" in _INBOX_JS
    assert _INBOX_JS.count("setTimeout(") == 1                                   # one timer, the poll
    css = (STATIC / "cabinet.css").read_text(encoding="utf-8")
    assert ".c-progress {" in css and ".c-chip-run .c-dot {" in css


# ---------------------------------------------------------------------------------------------- the tab, variant Б

# Items drawn from their structured card; the page's clock is 16 Dec 2026, 09:00 in New York (the zone `_run` sets).
_CARDS = r"""
ownerInboxNow = () => new Date("2026-12-16T14:00:00Z");
const DAY = 86400000, NOW = Date.parse("2026-12-16T14:00:00Z");
const ago = (ms) => new Date(NOW - ms).toISOString();
const IDLE = { state: "idle", requested_at: null, started_at: null, done: null, total: null };
const BOXES = [{ box: "money_transaction", run: IDLE, last_result: null, last_run_at: null },
               { box: "voice_note", run: IDLE, last_result: null, last_run_at: null }];
function card(title, over = {}) {
  return { title, text: [title], files: [], sender: "Claude", sender_kind: "app", duration_s: null, cut_short: false,
           file: null, ...over };
}
function item(id, status, at, over = {}) {
  return { item_id: id, type_id: "money_transaction", status, occurred_at: at, received_at: at, status_at: at,
           card: card("Invoice FA-0137, Ferretería El Tornillo Feliz"), read_note: null, schedule: null,
           next_run_at: null, failed_step: null, ...over };
}
const CAFE = item("m1", "handed", ago(2 * 3600e3), { card: card("Café Andorinha, receipt No. 0412",
  { files: [{ name: "receipt-andorinha.jpg", kind: "jpeg", size: 421888 }], sender: "bank-sync", sender_kind: "key" }) });
const INVOICE = item("m2", "handed", ago(DAY), { read_note: "encrypted",
  card: card("Invoice FA-0137, Ferretería El Tornillo Feliz", { files: [{ name: "FA-0137.pdf", kind: "pdf", size: 188416 }] }) });
const SHED = item("v1", "new", ago(3 * 3600e3), { type_id: "voice_note", schedule: "daily",
  next_run_at: "2026-12-17T12:00:00Z", card: card("Dry garden shed: order the door", { sender: null, sender_kind: null,
  duration_s: 12, cut_short: true, file: "references/voice-notes/2026-12-16-0600.md" }) });
const BROKEN = item("v2", "failed", ago(40 * DAY), { type_id: "voice_note", failed_step: "prepare", card: null });
const ITEMS = [CAFE, INVOICE, SHED, BROKEN];
const inbox = (notes = ITEMS, boxes = BOXES) => ({ status: 200, body: { boxes, notes } });
const top = () => els["owner-inbox-body"].innerHTML, records = () => els["oi-records"].innerHTML;
"""


def _tab(tmp_path: Path, body: str):
    return _run(tmp_path, _CARDS + body)


def _rows(html: str):
    """The item rows' titles, in order."""
    return re.findall(r'data-open="(?:top|list):[^"]*"[^>]*>\s*<span class="c-row-head"><span class="c-set-title">([^<]*)<',
                      html)


@_node
def test_items_are_drawn_from_their_card_by_period_with_the_first_period_open_and_the_page_parses_no_text(tmp_path):
    out = _tab(tmp_path, """replies = [inbox()]; await loadOwnerInbox();
      return { top: top(), records: records(), body: els["owner-inbox-body"].innerHTML };""")
    records = out["records"]
    periods = re.findall(r'data-period="([\w-]+)"[^>]*>\s*<span class="c-row-title">([^<]*)</span>'
                         r'<span class="c-row-value">([^<]*)<', records)
    assert [(p[1], p[2]) for p in periods] == [("Today", "2 · 1 new"), ("Yesterday", "1"), ("November", "1")]
    assert _rows(records) == ["Café Andorinha, receipt No. 0412", "Dry garden shed: order the door"]   # today only
    assert 'aria-expanded="true" data-period="today"' in records and records.count('aria-expanded="true"') == 1
    assert "receipt-andorinha.jpg" not in records                 # a closed item shows its row, not its body
    assert "files: 1" in records and "Money transactions" in records and "Voice notes" in records
    assert 'id="oi-q" type="search"' in out["body"] and "Records" in out["body"]
    assert "style=" not in out["top"] + records + out["body"]


@_node
def test_an_opened_item_shows_its_text_files_sender_and_status_and_a_voice_notes_length_and_cut_mark(tmp_path):
    out = _tab(tmp_path, """replies = [inbox()]; await loadOwnerInbox();
      ownerInboxToggle("list:m1"); const cafe = records();
      ownerInboxToggle("list:v1"); const shed = records();
      return { cafe, shed };""")
    cafe, shed = out["cafe"], out["shed"]
    assert '<div class="c-oi-lines"><p>Café Andorinha, receipt No. 0412</p></div>' in cafe
    assert '<div class="c-mini-t">receipt-andorinha.jpg</div><div class="c-mini-s">JPEG · 412' in cafe
    assert "Sent with the key “bank-sync” · " in cafe and "Handed to the bot " in cafe
    assert "receipt-andorinha.jpg" not in shed or "list:m1" not in shed.split('aria-expanded="true"')[0]
    assert "12 sec · cut short" in shed and "Recorded by you · " in shed
    assert "New · processed at 07:00" in shed                     # 12:00 UTC in New York


@_node
def test_a_read_note_shows_the_not_read_chip_and_its_reason_and_none_shows_no_chip(tmp_path):
    out = _tab(tmp_path, """const unknown = item("m3", "handed", ago(DAY + 60e3), { read_note: "a_new_code" });
      replies = [inbox([CAFE, INVOICE, unknown])]; await loadOwnerInbox();
      ownerInboxTogglePeriod("yesterday"); const listed = records();
      ownerInboxToggle("list:m2"); const opened = records();
      ownerInboxToggle("list:m3"); const other = records();
      return { listed, opened, other };""")
    listed = out["listed"]
    cafe_row = listed[listed.index("Café Andorinha"):listed.index("</button>", listed.index("Café Andorinha"))]
    invoice_row = listed[listed.index("Invoice FA-0137"):listed.index("</button>", listed.index("Invoice FA-0137"))]
    assert "Handed" in cafe_row and "Not read" not in cafe_row and "c-chip-warn" not in cafe_row
    assert '<span class="c-chip c-chip-warn">Not read</span>' in invoice_row
    assert "The secretary could not read all of it" in out["opened"]
    assert "An attachment is password-protected." in out["opened"]
    assert "Part of it could not be read." in out["other"]


@_node
def test_retry_sits_in_the_opened_failed_items_body_and_posts_then_reads_the_list(tmp_path):
    out = _tab(tmp_path, """replies = [inbox()]; await loadOwnerInbox();
      const closed = top();
      ownerInboxToggle("top:v2"); const opened = top();
      replies = [{ status: 200, body: { status: "retried" } }, inbox([CAFE, INVOICE, SHED])];
      const pressing = ownerInboxRetry("v2"); const during = top(); await pressing;
      return { closed, opened, during, after: top(), urls: requests.map((r) => [r.method, r.url]), toasts };""")
    closed, opened = out["closed"], out["opened"]
    assert "Voice notes" in closed and "stopped at “prepare”" in closed and "Retry" not in closed
    assert '<span class="c-chip c-chip-bad">Failed</span>' in closed
    body = opened[opened.index('<div class="c-row-body">'):]
    assert re.search(r'<button[^>]*data-item="v2"[^>]*onclick="ownerInboxRetry\(this\.dataset\.item\)">Retry<', body)
    assert "It stopped at the step “prepare”. Retry starts that step again." in body
    assert re.search(r"<button[^>]* disabled>Retrying…<", out["during"])
    assert out["urls"] == [["GET", "/api/user/inbox"], ["POST", "/api/user/inbox/v2/retry"], ["GET", "/api/user/inbox"]]
    assert "Retry" not in out["after"] and out["toasts"] == []


@_node
def test_the_search_folds_accents_needs_every_word_and_finds_a_month_a_file_or_the_sender(tmp_path):
    out = _tab(tmp_path, """replies = [inbox()]; await loadOwnerInbox();
      const found = {};
      for (const q of ["cafe", "CAFÉ receipt", "ferreteria", "andorinha.jpg", "bank-sync", "november", "december shed",
                       "cafe door", "nothing-like-this"]) { ownerInboxSearch(q); found[q] = _rows(records()); }
      _currentLang = "uk"; ownerInboxSearch("грудня кафе"); const uk = _rows(records());
      ownerInboxSearch("листопад"); const ukMonth = _rows(records()); _currentLang = "en";
      ownerInboxSearch("andorinha.jpg"); const note = records();
      ownerInboxSearch("nothing-like-this"); const none = records();
      return { found, uk, ukMonth, note, none };
      function _rows(html) { return [...html.matchAll(/data-open="list:(\\w+)"/g)].map((m) => m[1]); }""")
    found = out["found"]
    assert found["cafe"] == ["m1"] and found["CAFÉ receipt"] == ["m1"] and found["ferreteria"] == ["m2"]
    assert found["andorinha.jpg"] == ["m1"] and found["bank-sync"] == ["m1"]
    assert found["november"] == ["v2"] and found["december shed"] == ["v1"]
    assert found["cafe door"] == [] and found["nothing-like-this"] == []
    assert out["uk"] == [] and out["ukMonth"] == ["v2"]          # "кафе" is not "Café": every word must match
    assert "in attachment: receipt-andorinha.jpg" in out["note"]
    assert "Nothing found." in out["none"]


@_node
def test_the_segmented_control_filters_by_box_and_marks_the_chosen_one(tmp_path):
    out = _tab(tmp_path, """replies = [inbox()]; await loadOwnerInbox(); const all = records();
      ownerInboxFilter("voice_note"); const voice = records();
      return { all, voice, rows: [...voice.matchAll(/data-open="list:(\\w+)"/g)].map((m) => m[1]) };""")
    seg = re.findall(r'<button type="button"( class="on")? aria-pressed="(\w+)" data-box="(\w+)"[^>]*>([^<]*)<', out["all"])
    assert [(s[1], s[2], s[3]) for s in seg] == [("true", "all", "All"), ("false", "money_transaction", "Money transactions"),
                                                  ("false", "voice_note", "Voice notes")]
    assert seg[0][0] == ' class="on"' and 'class="c-seg" role="group" aria-label="Box"' in out["all"]
    assert 'class="on" aria-pressed="true" data-box="voice_note"' in out["voice"]
    assert out["rows"] == ["v1"] and "Money transactions" not in out["voice"].split("</div></div>", 1)[1]


@_node
def test_a_period_shows_ten_rows_then_ten_more_at_a_time(tmp_path):
    out = _tab(tmp_path, """const many = Array.from({ length: 23 }, (_, k) => item("t" + k, "handed", ago((k + 1) * 60e3)));
      replies = [inbox(many)]; await loadOwnerInbox(); const first = records();
      ownerInboxMore("today"); const second = records();
      ownerInboxMore("today"); const third = records();
      const count = (html) => (html.match(/data-open="list:/g) || []).length;
      return [count(first), first.includes("Show 10 more of 13"), count(second), second.includes("Show 3 more of 3"),
              count(third), third.includes("Show ")];""")
    assert out == [10, True, 20, True, 23, False]


@_node
def test_each_box_row_has_its_own_process_now_which_posts_its_type(tmp_path):
    out = _tab(tmp_path, """replies = [inbox()]; await loadOwnerInbox(); const before = top();
      replies = [{ status: 200, body: { status: "started" } }, inbox()];
      const pressing = ownerInboxProcessNow("voice_note"); const during = top(); await pressing;
      return { before, during, posted: requests.filter((r) => r.method === "POST") };""")
    before = out["before"]
    money = before[before.index('data-box="money_transaction"'):before.index('data-box="voice_note"')]
    voice = before[before.index('data-box="voice_note"'):]
    assert "All processed" in money and "Process now" not in money
    assert "1 new · processed at 07:00" in voice
    assert re.search(r'data-box="voice_note" onclick="ownerInboxProcessNow\(this\.dataset\.box\)">Process now<', voice)
    assert re.search(r"<button[^>]* disabled>Starting…<", out["during"])
    assert out["posted"] == [{"url": "/api/user/inbox/process", "method": "POST", "body": {"type": "voice_note"}}]


@_node
def test_a_cards_text_with_markup_is_escaped(tmp_path):
    out = _tab(tmp_path, """const bad = item('m"><img', "new", ago(60e3), { card: card("<b>FA-0137</b><script>x()</script>",
      { files: [{ name: "<i>a.pdf", kind: "pdf", size: 9 }], sender: "<u>app" }) });
      replies = [inbox([bad])]; await loadOwnerInbox(); ownerInboxToggle('list:m"><img'); return records();""")
    assert "<script" not in out and "<b>" not in out and "<i>" not in out and "<u>" not in out and "<img" not in out


def test_every_read_note_code_the_secretary_writes_has_its_text_in_the_four_languages():
    from src.domain.document_read import ReadStatus
    from src.domain.inbox_secretary import (
        CONVERSION_CODE, GONE_CODE, LETTER_REFUSED, NOT_OWNED_CODE, NOTHING_READABLE, unread_code)
    codes = {LETTER_REFUSED, NOTHING_READABLE, GONE_CODE, NOT_OWNED_CODE, CONVERSION_CODE,
             *(unread_code(status) for status in ReadStatus)}
    keys = {f"inbox.read_note.{code}" for code in codes} | {"inbox.read_note.other", "inbox.read_note.title"}
    keys |= {f"inbox.chip.{chip}" for chip in ("new", "processing", "handed", "not_read", "failed")}
    keys |= {f"inbox.period.{p}" for p in ("today", "yesterday", "week", "last_week", "month")}
    dicts = _dicts()
    for lang in LANGS:
        assert sorted(k for k in keys if not dicts[lang].get(k)) == [], lang


@_node
def test_entering_the_tab_reads_the_schedules_once_and_each_box_row_says_its_schedule_in_its_settings_words(tmp_path):
    out = _tab(tmp_path, """globalThis.boxScheduleShort = (b) => `${b.schedule} at ${b.run_times[0]}`;  // Settings' wording
      const schedules = { status: 200, body: { boxes: [
        { box: "money_transaction", name: "Money transactions", schedule: "daily", run_times: ["07:00"] },
        { box: "voice_note", name: "Voice notes", schedule: "interval", run_times: ["08:30"], interval_days: 3 }] } };
      replies = [inbox(), schedules, inbox()]; await enterInbox(); await settle(); await settle();
      const html = top();
      const urls = requests.map((r) => r.url);
      ownerInboxSchedules = {}; replies = [inbox()]; await loadOwnerInbox();
      return { html, urls, fallback: top() };""")
    html = out["html"]
    money = html[html.index('data-box="money_transaction"'):html.index('data-box="voice_note"')]
    voice = html[html.index('data-box="voice_note"'):]
    assert out["urls"] == ["/api/user/inbox", "/api/user/inbox/schedules"]
    assert "All processed · daily at 07:00" in money and "1 new · interval at 08:30" in voice
    assert "1 new · processed at 07:00" in out["fallback"] and "All processed</span>" in out["fallback"]


@_node
def test_an_unlock_on_the_inbox_tab_reads_the_schedules_too_and_each_box_row_says_its_schedule(tmp_path):
    out = _tab(tmp_path, """globalThis.boxScheduleShort = (b) => `${b.schedule} at ${b.run_times[0]}`;  // Settings' wording
      const schedules = { status: 200, body: { boxes: [
        { box: "money_transaction", name: "Money transactions", schedule: "daily", run_times: ["07:00"] },
        { box: "voice_note", name: "Voice notes", schedule: "interval", run_times: ["08:30"], interval_days: 3 }] } };
      factsPin = { has_pin: true, unlocked: false }; els["section-inbox"].classList.add("pin-locked");
      els["facts-pin-input"].value = "0001";
      pinRequest = async () => ({ ok: true, status: 200, data: {} });
      replies = [inbox(), schedules, inbox()]; await unlockFacts(); await settle(); await settle();
      return { html: top(), urls: requests.map((r) => r.url) };""")
    html = out["html"]
    assert out["urls"] == ["/api/user/inbox", "/api/user/inbox/schedules"]
    assert "All processed · daily at 07:00" in html[:html.index('data-box="voice_note"')]
    assert "1 new · interval at 08:30" in html[html.index('data-box="voice_note"'):]


@_node
def test_an_opened_voice_note_shows_its_workspace_file_as_one_escaped_hint_line(tmp_path):
    out = _tab(tmp_path, """const odd = item("v3", "new", ago(60e3), { type_id: "voice_note",
      card: card("Dry garden shed: order the door", { sender: null, sender_kind: null,
      file: "references/voice-notes/<b>2026-12-16-0601.md" }) });
      replies = [inbox([CAFE, SHED, odd])]; await loadOwnerInbox();
      ownerInboxToggle("list:v1"); const shed = records();
      ownerInboxToggle("list:v3"); const markup = records();
      ownerInboxToggle("list:m1"); const cafe = records();
      return { shed, markup, cafe };""")
    shed = out["shed"][out["shed"].index('<div class="c-row-body">'):]
    assert '<p class="c-hint c-mono">references/voice-notes/2026-12-16-0600.md</p>' in shed
    assert shed.count("references/voice-notes/2026-12-16-0600.md") == 1 and "style=" not in shed
    assert "references/voice-notes/&#60;b&#62;2026-12-16-0601.md" in out["markup"] and "<b>2026" not in out["markup"]
    assert "c-mono" not in out["cafe"][out["cafe"].index('<div class="c-row-body">'):]   # no file, no line


@_node
def test_a_nameless_attachment_is_named_attachment_in_the_page_language(tmp_path):
    out = _tab(tmp_path, """const nameless = item("m3", "handed", ago(60e3), { card: card("Invoice FA-0137, Ferretería El Tornillo Feliz",
      { files: [{ name: "", kind: "pdf", size: 188416 }, { name: "FA-0137.pdf", kind: "pdf", size: 188416 }] }) });
      replies = [inbox([nameless])]; await loadOwnerInbox(); ownerInboxToggle("list:m3");
      const en = records();
      _currentLang = "uk"; renderOwnerInbox(); const uk = records(); _currentLang = "en";
      return { en, uk };""")
    titles = lambda html: re.findall(r'<div class="c-mini-t">([^<]*)</div>', html)
    assert titles(out["en"]) == ["attachment", "FA-0137.pdf"]
    assert titles(out["uk"]) == ["вкладення", "FA-0137.pdf"]
    assert '<div class="c-mini-t"></div>' not in out["en"] + out["uk"]


def test_the_word_for_a_nameless_attachment_is_in_the_four_languages():
    dicts = _dicts()
    assert dicts["uk"]["inbox.attachment"] == "вкладення"
    for lang in LANGS:
        assert dicts[lang].get("inbox.attachment"), lang


# ---------------------------------------------------------------------------------------------- the lesson calls (press-only)
# decisions/lesson_calls_in_owner_inbox.md: the box goes on only on the owner's press, one call at a time. The calls are
# generic language samples ("Guten Morgen" and Lelik's replies).

_CALLS = """
const CALL_BOX = { box: "lesson_call", press_only: true, run: IDLE, last_result: null, last_run_at: null };
function lines(said) {
  return [{ who: "lelik", text: "Hallo Alex!" }, { who: "owner", text: said }, { who: "lelik", text: "Sehr gut." }];
}
function call(id, status, at, title, over = {}) {
  return item(id, status, at, { type_id: "lesson_call", card: card(title, { text: [], sender: null, sender_kind: null,
    duration_s: 361, lines: lines("Guten Morgen") }), ...over });
}
const UNTITLED = call("c1", "new", "2026-12-16T13:32:00Z", "");
const TITLED = call("c2", "processing", ago(3 * 3600e3), "Greetings in the morning");
const SENT = call("c3", "handed", ago(5 * 3600e3), "Numbers at the market");
const CALLS = [UNTITLED, TITLED, SENT];
const calls = (notes = CALLS) => inbox(notes, [...BOXES, CALL_BOX]);
"""


def _calls(tmp_path: Path, body: str):
    return _tab(tmp_path, _CALLS + body)


@_node
def test_the_lesson_call_box_says_its_new_calls_and_only_on_your_press_with_nothing_to_start_or_set(tmp_path):
    out = _calls(tmp_path, """replies = [calls()]; await loadOwnerInbox(); return top();""")
    box = out[out.index('data-box="lesson_call"'):]
    box = box[:box.index("</div></div>") + len("</div></div>")]
    assert "Lesson calls" in box and "2 new · only on your press" in box
    assert "Process now" not in box and "Settings" not in box and "onclick" not in box


@_node
def test_a_call_with_no_title_yet_shows_the_pages_own_line_and_a_titled_one_its_title(tmp_path):
    out = _calls(tmp_path, """replies = [calls()]; await loadOwnerInbox(); return records();""")
    assert _rows(out) == ["Lesson call · 08:32 · 6 min", "Greetings in the morning", "Numbers at the market"]


@_node
def test_an_opened_new_call_shows_who_said_what_in_order_and_send_to_project_and_a_sent_one_no_button(tmp_path):
    out = _calls(tmp_path, """replies = [calls()]; await loadOwnerInbox();
      ownerInboxToggle("list:c2"); const titled = records();
      ownerInboxToggle("list:c3"); const sent = records();
      _currentLang = "uk"; renderOwnerInbox(); ownerInboxToggle("list:c2"); const uk = records(); _currentLang = "en";
      return { titled, sent, uk };""")
    body = _body(out["titled"])
    assert ('<div class="c-oi-lines"><p><strong>Lelik:</strong> Hallo Alex!</p><p><strong>You:</strong> Guten Morgen</p>'
            '<p><strong>Lelik:</strong> Sehr gut.</p></div>') in body
    assert re.search(r'<button type="button" class="c-btn c-pri" data-item="c2" '
                     r'onclick="ownerInboxSend\(this\.dataset\.item\)">Send to project<', body)
    assert "New · only on your press" in body and "6 min · " in body and "Recorded by" not in body
    assert '<span class="c-chip c-chip-off">New</span>' in out["titled"]          # a call being titled is still new
    sent = _body(out["sent"])
    assert "Send to project" not in sent and "Sent to the project " in sent
    assert '<span class="c-chip c-chip-ok">Sent</span>' in out["sent"]
    assert "<strong>Лелик:</strong>" in out["uk"] and "<strong>Ти:</strong>" in out["uk"]
    assert "style=" not in out["titled"] + out["sent"]


@_node
def test_send_posts_no_body_shows_sending_then_toasts_sent_and_reads_the_list_again_with_the_row_kept(tmp_path):
    out = _calls(tmp_path, """replies = [calls()]; await loadOwnerInbox(); ownerInboxToggle("list:c2");
      replies = [{ status: 200, body: { status: "sent" } }, calls([UNTITLED, { ...TITLED, status: "handed" }, SENT])];
      const pressing = ownerInboxSend("c2"); const during = records(); const twice = ownerInboxSend("c2");
      await pressing; await twice;
      return { during, after: records(), toasts,
               posted: requests.filter((r) => r.method === "POST").map((r) => [r.url, r.body]) };""")
    assert re.search(r'<button type="button" class="c-btn c-pri" disabled>Sending…<', out["during"])
    assert out["posted"] == [["/api/user/inbox/c2/send", None]]                    # a second press while on: no POST
    assert out["toasts"] == [["Sent to the project", "success"]]
    assert "Greetings in the morning" in out["after"] and "Send to project" not in _body(out["after"])


@_node
def test_an_already_sent_call_toasts_so_and_a_gone_one_toasts_that_it_is_gone_and_both_read_the_list(tmp_path):
    out = _calls(tmp_path, """replies = [calls()]; await loadOwnerInbox(); ownerInboxToggle("list:c2");
      replies = [{ status: 200, body: { status: "already_sent" } }, calls()]; await ownerInboxSend("c2");
      replies = [{ status: 404, body: { error: "not_found" } }, calls()]; await ownerInboxSend("c2");
      return { toasts, gets: requests.filter((r) => r.method === "GET").length };""")
    assert out["toasts"] == [["Already sent to the project", "success"], ["This call is no longer in the inbox.", "error"]]
    assert out["gets"] == 3


@_node
@pytest.mark.parametrize("status,error,line", [
    (409, "busy", "Another call is being sent. Try again in a moment."),
    (409, "no_project", "Its Learning project is closed or has no channel."),
    (502, "failed", "Not sent. Try again."),
    (403, "locked", "Not sent. Try again."),             # the account's lock, not the PIN's: the tab stays open
    (500, None, "Not sent. Try again."),
])
def test_a_send_that_did_not_get_through_brings_the_button_back_with_one_line_and_reads_nothing(tmp_path, status,
                                                                                                error, line):
    reply = json.dumps({"status": status, "body": {"error": error} if error else {}})
    out = _calls(tmp_path, f"""replies = [calls()]; await loadOwnerInbox(); ownerInboxToggle("list:c2");
      replies = [{reply}]; await ownerInboxSend("c2");
      return {{ body: records(), toasts, gets: requests.filter((r) => r.method === "GET").length }};""")
    body = _body(out["body"])
    assert re.search(r'data-item="c2" onclick="ownerInboxSend\(this\.dataset\.item\)">Send to project<', body)
    assert f'<p class="c-msg c-msg-err" role="alert">{line}</p>' in body
    assert out["toasts"] == [] and out["gets"] == 1


@_node
def test_a_send_cut_by_the_network_brings_the_button_back_and_a_locked_answer_relocks_the_tab(tmp_path):
    out = _calls(tmp_path, """factsPin = { has_pin: true, unlocked: true }; replies = [calls()]; await loadOwnerInbox();
      ownerInboxToggle("list:c2");
      const realFetch = authFetch; authFetch = async () => { throw new TypeError("network"); };
      await ownerInboxSend("c2"); const cut = records(); authFetch = realFetch;
      replies = [{ status: 403, body: { error: "facts_locked" } }]; await ownerInboxSend("c2");
      return { cut, locked: [els["section-inbox"].has("pin-locked"), els["owner-inbox-body"].innerHTML, toasts,
                             requests.length] };""")
    assert '<p class="c-msg c-msg-err" role="alert">Not sent. Try again.</p>' in _body(out["cut"])
    assert out["locked"] == [True, "", [["Enter your PIN: the action was not done.", "error"]], 2]   # the list, the locked press


@_node
def test_the_search_finds_a_call_by_what_was_said_or_by_its_pages_own_line(tmp_path):
    out = _calls(tmp_path, """replies = [calls()]; await loadOwnerInbox();
      const found = {};
      for (const q of ["guten morgen", "lesson call", "market", "nothing-like-this"]) {
        ownerInboxSearch(q); found[q] = [...records().matchAll(/data-open="list:(\\w+)"/g)].map((m) => m[1]); }
      return found;""")
    assert out["guten morgen"] == ["c1", "c2", "c3"] and out["lesson call"] == ["c1"]
    assert out["market"] == ["c3"] and out["nothing-like-this"] == []


@_node
def test_a_calls_row_names_its_course_as_text(tmp_path):
    out = _run(tmp_path, _TODAY + """const call = { ...NOTES[2], card: { ...NOTES[2].card, course: "German <b>" } };
      replies = [listing([call, { ...NOTES[2], item_id: "n9" }])]; await loadOwnerInbox();
      return { html: tabHtml() };""")
    assert out["html"].count("German") == 1 and "German <b>" not in out["html"]
