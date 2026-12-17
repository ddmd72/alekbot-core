"""Settings → Inbox (`cabinet-inbox-settings.js`; VOICE_NOTES_RFC §9.10; the approved mockup of 2026-12-17): one collapsed
row per box with its schedule and who puts records into it; opened, a four-option segmented control with only the
chosen option's own fields, saved at once and put back when refused; the box's connections with Revoke and, for a box
that takes keys, a new key shown once; a mint refused for the facts PIN points to the PIN; the voice-notes row moved
here with its iPhone key line; the link in each box row of the Inbox tab that opens the box's row here. The markup is read as text; the logic runs
under node on a stand-in DOM with the real `cabinet-memory.js` (`factsFetch`) and the Settings row helpers. The app
"Desk assistant" and the key labels are invented; times are invented (07:00, 08:30, 19:30)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from src.web.user_cabinet_app import CABINET_ASSETS
from tests.unit.web.cabinet_source import STATIC, cabinet_source

_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
_HTML = cabinet_source()
_SHELL = (STATIC / "cabinet.html").read_text(encoding="utf-8")
_JS = (STATIC / "cabinet-inbox-settings.js").read_text(encoding="utf-8")
_SETTINGS_JS = (STATIC / "cabinet-settings.js").read_text(encoding="utf-8")
_MEMORY_JS = (STATIC / "cabinet-memory.js").read_text(encoding="utf-8")
_INBOX_JS = (STATIC / "cabinet-inbox.js").read_text(encoding="utf-8")
_STRINGS_JS = (STATIC / "cabinet-strings.js").read_text(encoding="utf-8")
LANGS = ("en", "uk", "fr", "es")
VOICE, MONEY = "voice_note", "money_transaction"

SCHEDULES = {"boxes": [
    {"box": VOICE, "name": "Voice notes", "schedule": "daily", "run_times": ["08:30"], "interval_days": None,
     "quiet_hours": "23:00-08:00"},
    {"box": MONEY, "name": "Money transactions", "schedule": "on_demand", "run_times": ["07:00"],
     "interval_days": None, "quiet_hours": "23:00-08:00"}]}
APP = {"kind": "oauth", "grant_id": "g1", "client_name": "Desk assistant", "box": MONEY,
       "box_name": "Money transactions", "granted_at": "2026-12-01T10:00:00+00:00",
       "last_active": "2026-12-10T10:00:00+00:00"}
KEY = {"kind": "key", "grant_id": "k1", "label": "bank-sync", "box": MONEY, "box_name": "Money transactions",
       "granted_at": "2026-12-02T10:00:00+00:00", "last_active": None}
CONNECTIONS = {"connections": [APP, KEY], "key_boxes": [{"box": MONEY, "box_name": "Money transactions"}]}
PASSKEYS = {"passkeys": [{"id": "c1", "kind": "capture_key", "created_at": "2026-12-03T09:00:00+00:00"},
                         {"id": "w1", "kind": "webauthn", "created_at": "2026-12-05T09:00:00+00:00"}], "offer": False}
MINTED = {"key": "alekik_" + "x" * 43, "grant_id": "k2", "label": "sms-forward", "box": MONEY,
          "box_name": "Money transactions"}

_PRELUDE = r"""
const _els = {};
function el(id) {
  if (_els[id]) return _els[id];
  const classes = new Set(), attrs = {};
  return _els[id] = {
    id, value: "", textContent: "", innerHTML: "", disabled: false, attrs, scrolled: false,
    classList: { add: (c) => classes.add(c), remove: (c) => classes.delete(c), contains: (c) => classes.has(c),
      toggle: (c, on) => { (on === undefined ? !classes.has(c) : on) ? classes.add(c) : classes.delete(c); } },
    has: (c) => classes.has(c), setAttribute: (k, v) => { attrs[k] = String(v); }, getAttribute: (k) => attrs[k],
    scrollIntoView() { this.scrolled = true; }, focus() {},
  };
}
const els = new Proxy({}, { get: (_, id) => el(id) });
globalThis.document = { getElementById: el, addEventListener: () => {}, querySelector: () => null, querySelectorAll: () => [] };
globalThis.window = { addEventListener: () => {} };
Object.defineProperty(globalThis, "navigator", { configurable: true, value: { sendBeacon: () => true, clipboard: { writeText: async (v) => { copied.push(v); } } } });
let _currentLang = "en", _activeSection = "settings", factsPin = { has_pin: false, unlocked: false };
const API = "";
function t(key) { return (LANG_DICT[_currentLang] || LANG_DICT["en"])[key] || key; }
function escapeHtml(str) { return String(str ?? "").replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";"); }
const toasts = [], confirms = [], requests = [], navigated = [], copied = [];
let confirmAnswer = true, modal = null, unlockAnswer = { ok: true, status: 200, data: { unlocked_until: null } };
function showToast(msg, type) { toasts.push([msg, type]); }
function confirm(text) { confirms.push(text); return confirmAnswer; }
async function loadFactsPin() { return factsPin; }
function renderPinReset() {}
function showFactsGate() {}
function renderModal(id, title, body, footer) { modal = { id, title, body, footer }; }
function closeModal() { modal = null; }
function onAccountLocked() {}
function pinErrorText() { return "wrong"; }
async function pinRequest(method, path, body) { requests.push({ url: "/api/user/facts-pin" + path, method, body }); return unlockAnswer; }
function navigate(name) { navigated.push(name); _activeSection = name; if (name === "settings") return loadBoxSettings(); }
let routes = {};
async function authFetch(url, init) {
  const method = (init && init.method) || "GET";
  const body = init && init.body ? JSON.parse(init.body) : null;
  requests.push({ url, method, body });
  let r = routes[method + " " + url];
  if (typeof r === "function") r = r(body);
  if (r === "throw") throw new Error("offline");
  r = r || { status: 404, body: { error: "not_found" } };
  return { ok: r.status < 400, status: r.status, json: async () => r.body, clone() { return this; } };
}
async function fetchPasskeys() {
  const res = await authFetch(`${API}/api/user/passkeys`, { credentials: "include" });
  if (!res.ok) throw new Error();
  return res.json();
}
const sent = (method) => requests.filter((r) => r.method === method).map((r) => [r.url, r.body]);
const group = () => els["settings-boxes"].innerHTML;
const rowOpen = (box) => [els["srow-box-" + box].attrs["aria-expanded"], els["srow-box-" + box + "-body"].has("hidden")];
"""


def _settings_part(name: str) -> str:
    match = re.search(r"\n(      (?:async )?function " + name + r"\(.*?\n      \})\n", _SETTINGS_JS, re.S)
    assert match, name
    return match.group(1)


def _run(tmp_path: Path, body: str, lang_routes: dict | None = None):
    rows = re.search(r"\n(      const SETTINGS_ROWS = .*?;)\n", _SETTINGS_JS, re.S).group(1)
    parts = [_settings_part(n) for n in ("plural", "toggleSettingsRow", "openSettingsRow", "showSettingsRow")]
    routes = {"GET /api/user/inbox/schedules": {"status": 200, "body": SCHEDULES},
              "GET /api/user/inbox/connections": {"status": 200, "body": CONNECTIONS},
              "GET /api/user/passkeys": {"status": 200, "body": PASSKEYS}, **(lang_routes or {})}
    script = "\n".join([_STRINGS_JS, _PRELUDE, _MEMORY_JS, _INBOX_JS, rows, 'let _openSettingsRow = "";', *parts, _JS,
                        "process.env.TZ = 'UTC';",
                        f"routes = {json.dumps(routes)}; const MINTED = {json.dumps(MINTED)};",
                        "(async () => {\n" + body + "\n})().then((out) => process.stdout.write(JSON.stringify(out)),"
                        " (e) => { console.error(e); process.exit(1); });"])
    path = tmp_path / "inbox_settings_ui.js"
    path.write_text(script, encoding="utf-8")
    out = subprocess.run(["node", str(path)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def _dict(lang: str) -> dict:
    start = _STRINGS_JS.index(f"        {lang}: {{")
    block = _STRINGS_JS[start:_STRINGS_JS.index("        },", start)]
    return dict(re.findall(r'"([a-z_.0-9]+)": "((?:[^"\\]|\\.)*)"', block))


# ---------------------------------------------------------------------------------------------------- the markup

def test_the_inbox_group_follows_connections_starts_hidden_and_the_voice_notes_row_left_the_voice_group():
    settings = _SHELL[_SHELL.index('<section id="section-settings"'):]
    connections, boxes, security = (settings.index(f'id="settings-{g}-label"') for g in ("connections", "boxes", "security"))
    assert connections < boxes < security
    assert '<h2 class="c-glabel hidden" id="settings-boxes-label">Inbox</h2>' in settings
    assert '<div class="c-group hidden" id="settings-boxes"></div>' in settings
    assert settings.index('id="srow-drives"') < boxes
    assert "srow-notes" not in _HTML and "notes-how" not in _HTML and "/api/user/voice-notes/settings" not in _HTML
    assert '"notes"' not in re.search(r"const SETTINGS_ROWS = (\[.*?\]);", _SETTINGS_JS, re.S).group(1)


def test_the_script_is_an_asset_loaded_after_the_settings_and_inbox_scripts_and_the_old_block_is_gone():
    assert CABINET_ASSETS["cabinet-inbox-settings.js"] == "application/javascript"
    assert "cabinet-inbox-connections.js" not in CABINET_ASSETS and "cabinet-inbox-connections.js" not in _SHELL
    order = [_SHELL.index(f'<script src="/cabinet/assets/{n}"></script>')
             for n in ("cabinet-settings.js", "cabinet-inbox.js", "cabinet-inbox-settings.js")]
    assert order == sorted(order)
    assert 'id="owner-inbox-connections"' not in _SHELL and 'id="owner-inbox-boxes"' not in _SHELL


def test_the_script_carries_no_inline_style_and_uses_no_memory_inbox_string():
    assert "style=" not in _JS and ".style." not in _JS
    assert not re.search(r't\("settings\.inbox_', _JS)


def test_every_string_the_group_uses_is_in_all_four_languages():
    keys = set(re.findall(r'"(settings\.boxes_[a-z_]+)"', _JS))
    keys |= {f"settings.boxes_how_{how}" for how in ("daily", "interval", "immediate", "on_demand")}
    bases = ("settings.boxes_value_daily_times", "settings.boxes_value_conns")
    keys = (keys - set(bases)) | {f"{base}_{form}" for base in bases for form in ("one", "other")}
    assert len(keys) > 60
    dicts = {lang: _dict(lang) for lang in LANGS}
    for key in sorted(keys):
        for lang in LANGS:
            assert dicts[lang].get(key), (lang, key)
    same = [(lang, key) for lang in LANGS[1:] for key in sorted(keys) if dicts[lang][key] == dicts["en"][key]]
    assert same == []                                                      # translated, not copied from English
    for base in bases:
        for form in ("one", "few", "many", "other"):
            assert "{n}" in dicts["uk"][f"{base}_{form}"], (base, form)
    assert dicts["uk"]["settings.boxes_group"] == "Вхідні" and dicts["uk"]["settings.boxes_link"] == "Налаштування скриньки ›"


# ---------------------------------------------------------------------------------------------------- under node

@_node
def test_one_collapsed_row_per_box_with_its_schedule_and_who_puts_records_into_it(tmp_path):
    out = _run(tmp_path, """await loadBoxSettings();
      const en = group(); _currentLang = "uk"; renderBoxSettings();
      return [en, group(), els["settings-boxes"].has("hidden"), els["settings-boxes-label"].has("hidden"), boxSettingsRows()];""")
    en, uk, hidden, label_hidden, rows = out
    values = re.findall(r'<span class="c-row-value">([^<]*)</span>', en)
    assert re.findall(r'<span class="c-row-title">([^<]*)</span>', en) == ["Voice notes", "Money transactions"]
    assert values == ["daily at 08:30 · iPhone app", "on request · 2 connections"]
    assert re.findall(r'<span class="c-row-value">([^<]*)</span>', uk) == [
        "щодня о 08:30 · застосунок на iPhone", "за запитом · 2 підключення"]
    assert en.count('aria-expanded="false"') == 2 and en.count('class="c-row-body hidden"') == 2
    assert 'onclick="toggleSettingsRow(this.dataset.row)"' in en and 'data-row="box-money_transaction"' in en
    assert (hidden, label_hidden, rows) == (False, False, ["box-voice_note", "box-money_transaction"])


@_node
def test_without_an_inbox_the_group_stays_hidden_and_a_failed_read_says_so(tmp_path):
    out = _run(tmp_path, """
      routes["GET /api/user/inbox/schedules"] = { status: 501, body: {} }; await loadBoxSettings();
      const none = [els["settings-boxes"].has("hidden"), els["settings-boxes-label"].has("hidden"), group(), toasts.length];
      routes["GET /api/user/inbox/schedules"] = "throw"; _boxes = null; await loadBoxSettings();
      return [none, toasts];""")
    assert out[0] == [True, True, "", 0]
    assert out[1] == [["Could not load the inbox settings.", "error"]]


@_node
def test_a_row_opens_in_place_one_at_a_time_and_shows_the_four_options_with_only_the_chosen_ones_fields(tmp_path):
    out = _run(tmp_path, """await loadBoxSettings();
      toggleSettingsRow("box-money_transaction"); const money = rowOpen("money_transaction");
      toggleSettingsRow("box-voice_note");
      return [money, rowOpen("money_transaction"), rowOpen("voice_note"), _openSettingsRow, group()];""")
    money, money_after, voice, open_row, html = out
    assert money == ["true", False] and money_after == ["false", True] and voice == ["true", False]
    assert open_row == "box-voice_note"
    body = html[html.index('id="srow-box-money_transaction-body"'):]
    options = re.findall(r'<button type="button"( class="on")? aria-pressed="(\w+)" data-box="money_transaction" '
                         r'data-how="(\w+)" onclick="setBoxSchedule\(this.dataset.box, this.dataset.how\)">([^<]+)<', body)
    assert [(how, pressed, label) for _on, pressed, how, label in options] == [
        ("daily", "false", "Every day"), ("interval", "false", "Every N days"), ("immediate", "false", "At once"),
        ("on_demand", "true", "On request")]
    assert '<div class="c-seg" role="group" aria-labelledby="settings-box-money_transaction-schedule">' in body
    assert "<select" not in body.split('class="c-field-label">Connections')[0]                 # on request: no fields
    assert '<span class="c-mono">$inbox</span>' in body and "<b>Process now</b>" in body
    assert """onclick="navigate('inbox')">To the inbox ›</button>""" in body


@_node
def test_each_option_shows_only_its_own_fields(tmp_path):
    out = _run(tmp_path, """
      const seen = {};
      for (const [name, state] of [
          ["daily3", { schedule: "daily", run_times: ["07:00", "13:00", "19:30"], interval_days: null }],
          ["interval", { schedule: "interval", run_times: ["07:00"], interval_days: 3 }],
          ["immediate", { schedule: "immediate", run_times: ["07:00"], interval_days: null }]]) {
        _boxes = [{ box: "money_transaction", name: "Money transactions", quiet_hours: "23:00-08:00", ...state }];
        seen[name] = boxFields(_boxes[0]);
      }
      return seen;""")
    daily = out["daily3"]
    assert daily.count("<select ") == 3 and daily.count("removeBoxTime(") == 3 and "addBoxTime(" in daily
    assert daily.count('onchange="setBoxTime(this.dataset.box, this.dataset.index, this.value)"') == 3
    assert "In your timezone." in daily and "setBoxQuiet" not in daily
    assert 'type="number"' in out["interval"] and 'value="3"' in out["interval"] and out["interval"].count("<select ") == 1
    assert 'onchange="setBoxDays(this.dataset.box, this.value)"' in out["interval"]
    immediate = out["immediate"]
    assert immediate.count('onchange="setBoxQuiet(this.dataset.box, this.dataset.index, this.value)"') == 2
    assert "Each record is processed as soon as it arrives." in immediate
    assert "The hours are the same for every inbox." in immediate


@_node
def test_a_change_saves_at_once_to_its_box_and_a_refusal_puts_the_previous_state_back(tmp_path):
    out = _run(tmp_path, """await loadBoxSettings();
      routes["PUT /api/user/inbox/schedules/money_transaction"] = (b) => ({ status: 200, body: {
        schedule: b.schedule, run_times: b.run_times || ["07:00"], interval_days: b.interval_days ?? null, quiet_hours: "23:00-08:00" } });
      await setBoxSchedule("money_transaction", "daily");
      await addBoxTime("money_transaction");
      await setBoxTime("money_transaction", "1", "07:00");                    // already on the list: not sent
      await setBoxSchedule("money_transaction", "interval");
      await setBoxDays("money_transaction", "31");                           // outside 2-30: not sent
      const saved = boxOf("money_transaction");
      routes["PUT /api/user/inbox/schedules/money_transaction"] = { status: 400, body: { error: "schedule" } };
      await setBoxSchedule("money_transaction", "on_demand");
      const refused = { ...boxOf("money_transaction") };
      return [sent("PUT"), toasts, saved.schedule, refused, boxOf("voice_note").schedule];""")
    puts, toasts, saved, refused, voice = out
    url = "/api/user/inbox/schedules/money_transaction"
    assert puts == [[url, {"schedule": "daily"}], [url, {"schedule": "daily", "run_times": ["07:00", "08:00"]}],
                    [url, {"schedule": "interval", "interval_days": 3}], [url, {"schedule": "on_demand"}]]
    assert toasts == [["Saved", "success"], ["Saved", "success"], ["That time is already on the list.", "error"],
                      ["Saved", "success"], ["Choose from 2 to 30 days.", "error"], ["Could not save. Try again.", "error"]]
    assert saved == "interval" and refused["schedule"] == "interval" and refused["interval_days"] == 3
    assert voice == "daily"


@_node
def test_the_voice_row_shows_the_iphone_key_with_a_link_to_devices_and_offers_no_key(tmp_path):
    out = _run(tmp_path, """await loadBoxSettings();
      const html = group(); toggleSettingsRow("box-voice_note"); openNotesDevices();
      const opened = [_openSettingsRow, els["srow-passkeys"].scrolled];
      routes["GET /api/user/passkeys"] = { status: 200, body: { passkeys: [] } }; await loadBoxSettings();
      return [html, opened, group()];""")
    html, opened, without = out
    voice = html[html.index('id="srow-box-voice_note-body"'):html.index('id="srow-box-money_transaction"')]
    assert re.search(r"iPhone capture key added on Dec 3, 2026", voice)
    assert "No other app and no key writes here." in voice and 'onclick="openNotesDevices()">Devices</button>' in voice
    assert "openBoxKeyForm" not in voice and "revokeInboxConnection" not in voice
    assert opened == ["passkeys", True]
    assert "Record notes from the iPhone app" in without and "openNotesDevices" not in without.split("srow-box-money")[0]


@_node
def test_a_box_lists_its_apps_and_keys_and_a_revoke_asks_says_it_is_working_then_reads_them_again(tmp_path):
    out = _run(tmp_path, """await loadBoxSettings();
      const html = group();
      confirmAnswer = false; await revokeInboxConnection("g1", "oauth"); const declined = sent("DELETE").length;
      confirmAnswer = true; let during = "";
      routes["DELETE /api/user/inbox/connections/g1"] = () => { during = group(); return { status: 200, body: { revoked: true } }; };
      await revokeInboxConnection("g1", "oauth");
      return [html, declined, during, confirms, toasts, requests.slice(-2).map((r) => [r.method, r.url])];""")
    html, declined, during, confirms, toasts, last = out
    money = html[html.index('id="srow-box-money_transaction-body"'):]
    assert "Desk assistant" in money and "connected Dec 1, 2026 · last active Dec 10, 2026" in money
    assert "bank-sync" in money and "key · created Dec 2, 2026 · not used yet" in money
    assert 'data-grant="g1" data-kind="oauth" onclick="revokeInboxConnection(this.dataset.grant, this.dataset.kind)"' in money
    assert 'data-grant="k1" data-kind="key"' in money and money.count(">Revoke</button>") == 2
    assert declined == 0
    assert "Revoking…</button>" in during and 'data-grant="g1"' not in during
    assert confirms[0].startswith("Revoke this app’s access?")
    assert toasts == [["Access revoked", "success"]]
    assert last == [["DELETE", "/api/user/inbox/connections/g1"], ["GET", "/api/user/inbox/connections"]]


@_node
def test_a_new_key_is_minted_for_the_rows_box_and_shown_once_until_done(tmp_path):
    out = _run(tmp_path, """await loadBoxSettings(); toggleSettingsRow("box-money_transaction");
      openBoxKeyForm("money_transaction"); await mintInboxKey("money_transaction"); const empty = [group(), sent("POST").length];
      setBoxKeyLabel("  sms-forward ");
      routes["POST /api/user/inbox/connections"] = { status: 201, body: MINTED };
      await mintInboxKey("money_transaction"); const shown = group();
      confirmAnswer = false; clearMintedInboxKey(); const kept = group().includes(MINTED.key);
      await copyInboxKey(); const copiedHtml = group();
      clearMintedInboxKey();
      return [empty, sent("POST"), shown, kept, copied, copiedHtml, group().includes(MINTED.key), confirms.length];""")
    (empty_html, empty_posts), posts, shown, kept, copied, copied_html, still, asked = out
    assert "Give the key a name, up to 60 characters." in empty_html and empty_posts == 0
    assert posts == [["/api/user/inbox/connections", {"box": MONEY, "label": "sms-forward"}]]
    assert f'<div class="c-mono" id="box-key-value">{MINTED["key"]}</div>' in shown
    assert "Copy this key now. It is shown once and will not be shown again." in shown and "openBoxKeyForm" not in shown
    assert kept is True and copied == [MINTED["key"]] and "Copied ✓" in copied_html
    assert still is False and asked == 1


@_node
def test_leaving_the_row_with_a_key_not_copied_asks_and_a_no_keeps_the_row_open(tmp_path):
    out = _run(tmp_path, """await loadBoxSettings(); toggleSettingsRow("box-money_transaction");
      openBoxKeyForm("money_transaction"); setBoxKeyLabel("sms-forward");
      routes["POST /api/user/inbox/connections"] = { status: 201, body: MINTED };
      await mintInboxKey("money_transaction");
      confirmAnswer = false; toggleSettingsRow("box-voice_note"); const stayed = [_openSettingsRow, group().includes(MINTED.key)];
      confirmAnswer = true; toggleSettingsRow("box-voice_note");
      return [stayed, _openSettingsRow, group().includes(MINTED.key), confirms];""")
    stayed, open_row, shown, confirms = out
    assert stayed == ["box-money_transaction", True]
    assert open_row == "box-voice_note" and shown is False
    assert confirms == ["The key will not be shown again. Did you save it?"] * 2


@_node
def test_a_mint_refused_for_the_pin_says_so_offers_the_pin_and_runs_again_once_unlocked(tmp_path):
    out = _run(tmp_path, """factsPin = { has_pin: true, unlocked: true };
      await loadBoxSettings(); toggleSettingsRow("box-money_transaction");
      openBoxKeyForm("money_transaction"); setBoxKeyLabel("sms-forward");
      routes["POST /api/user/inbox/connections"] = { status: 403, body: { error: "facts_locked" } };
      await mintInboxKey("money_transaction"); const refused = [group(), toasts.slice(), factsPin.unlocked];
      askBoxKeyPin(); const dialog = modal;
      routes["POST /api/user/inbox/connections"] = { status: 201, body: MINTED };
      els["box-key-pin-input"].value = "0001"; await unlockForBoxKey();
      return [refused, dialog, sent("POST"), group().includes(MINTED.key), factsPin.unlocked, modal];""")
    (html, toasts, unlocked), dialog, posts, shown, unlocked_after, closed = out
    assert toasts == [["Enter your PIN: the action was not done.", "error"]] and unlocked is False
    assert "A key is created only after you enter your PIN." in html and 'onclick="askBoxKeyPin()">Enter PIN</button>' in html
    assert dialog["id"] == "box-key-pin" and "unlockForBoxKey()" in dialog["footer"]
    assert ["/api/user/facts-pin/unlock", {"pin": "0001"}] in posts
    assert [p[0] for p in posts if p[0].startswith("/api/user/inbox")] == ["/api/user/inbox/connections"] * 2
    assert shown is True and unlocked_after is True and closed is None


@_node
def test_a_refused_mint_names_its_reason_in_the_form(tmp_path):
    out = _run(tmp_path, """await loadBoxSettings(); toggleSettingsRow("box-money_transaction");
      openBoxKeyForm("money_transaction"); setBoxKeyLabel("sms-forward");
      routes["POST /api/user/inbox/connections"] = { status: 400, body: { error: "label_invalid" } };
      await mintInboxKey("money_transaction"); const label = group();
      routes["POST /api/user/inbox/connections"] = { status: 500, body: {} };
      await mintInboxKey("money_transaction");
      return [label, group()];""")
    assert '<p class="c-mem-error" role="alert">Give the key a name, up to 60 characters.</p>' in out[0]
    assert '<p class="c-mem-error" role="alert">Could not create the key. Try again.</p>' in out[1]


_ECHO = """(b) => ({ status: 200, body: { schedule: b.schedule, run_times: b.run_times || ["08:30"],
  interval_days: b.interval_days ?? null, quiet_hours: b.quiet_hours || "23:00-08:00" } })"""


@_node
def test_a_time_is_added_up_to_four_and_removed_down_to_one_and_each_field_saves_its_whole_option(tmp_path):
    out = _run(tmp_path, """await loadBoxSettings();
      routes["PUT /api/user/inbox/schedules/voice_note"] = """ + _ECHO + """;
      await removeBoxTime("voice_note", 0);                                  // the last time stays
      await addBoxTime("voice_note"); await addBoxTime("voice_note"); await addBoxTime("voice_note");
      const four = boxFields(boxOf("voice_note"));
      await addBoxTime("voice_note");                                        // no fifth
      await removeBoxTime("voice_note", 1); await setBoxTime("voice_note", "0", "07:00");
      await setBoxSchedule("voice_note", "interval"); await setBoxDays("voice_note", "5"); await setBoxTime("voice_note", "0", "06:30");
      await setBoxSchedule("voice_note", "immediate"); await setBoxSchedule("voice_note", "immediate");   // the same: not sent
      await setBoxQuiet("voice_note", "1", "07:00"); await setBoxQuiet("voice_note", "0", "22:30");
      return [sent("PUT").map((p) => p[1]), four, boxOf("voice_note").quiet_hours, toasts.filter((x) => x[1] === "error")];""")
    puts, four, quiet, errors = out
    assert puts == [{"schedule": "daily", "run_times": ["08:30", "09:30"]},
                    {"schedule": "daily", "run_times": ["08:30", "09:30", "10:30"]},
                    {"schedule": "daily", "run_times": ["08:30", "09:30", "10:30", "11:30"]},
                    {"schedule": "daily", "run_times": ["08:30", "10:30", "11:30"]},
                    {"schedule": "daily", "run_times": ["07:00", "10:30", "11:30"]},
                    {"schedule": "interval", "interval_days": 3},
                    {"schedule": "interval", "interval_days": 5, "run_times": ["08:30"]},
                    {"schedule": "interval", "interval_days": 5, "run_times": ["06:30"]},
                    {"schedule": "immediate"},
                    {"schedule": "immediate", "quiet_hours": "23:00-07:00"},
                    {"schedule": "immediate", "quiet_hours": "22:30-07:00"}]
    assert four.count("<select ") == 4 and four.count("removeBoxTime(") == 4 and "addBoxTime(" not in four
    assert quiet == "22:30-07:00" and errors == []


@_node
def test_a_failed_save_puts_the_previous_state_back_and_several_times_read_as_a_count_in_each_language(tmp_path):
    out = _run(tmp_path, """await loadBoxSettings();
      routes["PUT /api/user/inbox/schedules/voice_note"] = "throw";
      await addBoxTime("voice_note"); const failed = { ...boxOf("voice_note") };
      boxOf("voice_note").run_times = ["07:00", "13:00", "19:30"]; renderBoxSettings(); const en = group();
      _currentLang = "uk"; renderBoxSettings();
      return [failed, toasts, en, group()];""")
    failed, toasts, en, uk = out
    assert failed["run_times"] == ["08:30"] and toasts == [["Could not save. Try again.", "error"]]
    value = lambda html: re.findall(r'<span class="c-row-value">([^<]*)</span>', html)[0]  # noqa: E731
    assert value(en) == "daily, 3 times · iPhone app" and value(uk) == "щодня, 3 рази · застосунок на iPhone"


@_node
def test_a_failed_first_read_draws_nothing_and_a_failed_key_read_leaves_the_phone_line_out(tmp_path):
    out = _run(tmp_path, """routes["GET /api/user/inbox/schedules"] = "throw"; await loadBoxSettings();
      const none = [group(), boxSettingsRows(), toasts.slice()];
      routes["GET /api/user/inbox/schedules"] = { status: 200, body: """ + json.dumps(SCHEDULES) + """ };
      routes["GET /api/user/passkeys"] = { status: 500, body: {} }; await loadBoxSettings();
      return [none, group()];""")
    none, html = out
    assert none == ["", [], [["Could not load the inbox settings.", "error"]]]   # the group's markup starts hidden
    voice = html[html.index('id="srow-box-voice_note-body"'):html.index('id="srow-box-money_transaction"')]
    assert "iPhone" not in voice.split('class="c-field-label">Connections')[1] and "openNotesDevices" not in voice


@_node
def test_a_box_says_when_it_has_no_connection_when_the_read_failed_and_when_an_app_was_never_active(tmp_path):
    out = _run(tmp_path, """
      const never = { ...""" + json.dumps(APP) + """, client_name: "<b>Desk</b>", last_active: null };
      routes["GET /api/user/inbox/connections"] = { status: 200, body: { connections: [never], key_boxes: [] } };
      await loadBoxSettings(); const one = group();
      routes["GET /api/user/inbox/connections"] = { status: 200, body: { connections: [], key_boxes: [] } };
      await loadBoxSettings(); const empty = group();
      routes["GET /api/user/inbox/connections"] = { status: 500, body: {} }; await loadBoxSettings();
      return [one, empty, group()];""")
    one, empty, failed = (html[html.index('id="srow-box-money_transaction-body"'):] for html in out)
    assert "connected Dec 1, 2026 · not active yet" in one
    assert "<b>Desk</b>" not in one and "&#60;b&#62;Desk&#60;/b&#62;" in one
    assert "No app and no key puts records into this inbox." in empty
    assert "Could not load the connections." in failed and "revokeInboxConnection" not in failed


@_node
def test_revoking_a_key_asks_with_the_key_text_and_a_failed_revoke_says_so(tmp_path):
    out = _run(tmp_path, """await loadBoxSettings();
      routes["DELETE /api/user/inbox/connections/k1"] = { status: 500, body: {} };
      await revokeInboxConnection("k1", "key");
      return [confirms, toasts, requests.slice(-2).map((r) => [r.method, r.url]), group().includes('data-grant="k1"')];""")
    confirms, toasts, last, still = out
    assert confirms == ["Delete this key? The program that holds it is refused at once."]
    assert toasts == [["Could not revoke. Try again.", "error"]]
    assert last == [["DELETE", "/api/user/inbox/connections/k1"], ["GET", "/api/user/inbox/connections"]]
    assert still is True


_INBOX_LISTING = r"""
const idle = { state: "idle", requested_at: null, started_at: null, done: null, total: null };
const voiceBox = { box: "voice_note", run: idle, last_result: null, last_run_at: "2026-12-15T08:30:00+00:00" };
const moneyBox = { box: "money_transaction", run: idle, last_result: null, last_run_at: null };
const moneyNote = { item_id: "m1", type_id: "money_transaction", status: "new", occurred_at: "2026-12-10T08:30:00+00:00",
  received_at: "2026-12-10T08:31:00+00:00", status_at: "2026-12-10T08:31:00+00:00", lines: ["2026-12-10", "45 €"],
  schedule: null, next_run_at: null, failed_step: null };
const listing = (boxes, notes) => ({ status: 200, body: { boxes, notes } });
"""


def _box_rows(html: str) -> dict:
    rows = html.split('<div class="c-row c-oi-box" data-box="')[1:]
    return {row[:row.index('"')]: row for row in rows}


@_node
def test_each_box_row_on_the_inbox_tab_links_to_its_row_in_settings_which_opens_in_view(tmp_path):
    out = _run(tmp_path, _INBOX_LISTING + """_activeSection = "inbox";
      routes["GET /api/user/inbox"] = listing([voiceBox, moneyBox], [moneyNote]); await loadOwnerInbox();
      const html = els["owner-inbox-body"].innerHTML;
      openBoxSettings("money_transaction"); await new Promise((r) => setTimeout(r, 0));   // the rows are read, then drawn
      return [html, navigated, _openSettingsRow, rowOpen("money_transaction"), els["srow-box-money_transaction"].scrolled];""")
    html, navigated, open_row, opened, scrolled = out
    rows = _box_rows(html)
    assert sorted(rows) == ["money_transaction", "voice_note"]
    for box, row in rows.items():
        link = (f'<button type="button" class="c-lnk" data-box="{box}" onclick="openBoxSettings(this.dataset.box)">'
                "Inbox settings ›</button>")
        assert row.count("openBoxSettings") == 1 and link in row, box
    # no group of links of its own: the tab's one heading is the records', and every link is a box row's own
    assert "Inboxes" not in html and re.findall(r'<h2 class="c-glabel">([^<]*)</h2>', html) == ["Records"]
    assert html.count("openBoxSettings") == len(rows)
    assert navigated == ["settings"] and open_row == "box-money_transaction"
    assert opened == ["true", False] and scrolled is True


@_node
def test_a_box_with_nothing_to_say_has_no_row_so_no_link_and_a_locked_tab_shows_none(tmp_path):
    out = _run(tmp_path, _INBOX_LISTING + """_activeSection = "inbox";
      routes["GET /api/user/inbox"] = listing([{ ...voiceBox, last_run_at: null }, moneyBox], []); await loadOwnerInbox();
      const quiet = els["owner-inbox-body"].innerHTML;
      els["owner-inbox-body"].innerHTML = ""; factsPin = { has_pin: true, unlocked: false };
      routes["GET /api/user/inbox"] = listing([voiceBox, moneyBox], [moneyNote]); await loadOwnerInbox();
      const locked = els["owner-inbox-body"].innerHTML;
      factsPin = { has_pin: true, unlocked: true }; await loadOwnerInbox(); const open = els["owner-inbox-body"].innerHTML;
      forgetFacts();
      return [quiet, locked, open.includes("openBoxSettings"), els["owner-inbox-body"].innerHTML];""")
    quiet, locked, open_has_link, forgotten = out
    assert "openBoxSettings" not in quiet and "c-oi-box" not in quiet
    assert locked == "" and open_has_link is True and forgotten == ""


@_node
def test_the_settings_rows_reach_the_box_rows_once_drawn(tmp_path):
    out = _run(tmp_path, """const before = [...SETTINGS_ROWS, ...boxSettingsRows()].length;
      await loadBoxSettings(); showSettingsRow("box-voice_note");
      return [before, boxSettingsRows(), rowOpen("voice_note"), els["srow-box-voice_note"].scrolled];""")
    assert out[1] == ["box-voice_note", "box-money_transaction"]
    assert out[2] == ["true", False] and out[3] is True


# What the retired voice-notes row and connections block tests asserted beyond the tests above (review, 2026-12-17).

@_node
def test_each_options_fields_show_the_stored_times_selected_and_the_closed_row_names_the_option(tmp_path):
    out = _run(tmp_path, """
      const seen = {};
      for (const [name, state] of [
          ["daily1", { schedule: "daily", run_times: ["08:30"], interval_days: null }],
          ["daily3", { schedule: "daily", run_times: ["07:00", "13:00", "19:30"], interval_days: null }],
          ["interval", { schedule: "interval", run_times: ["07:00"], interval_days: 3 }],
          ["immediate", { schedule: "immediate", run_times: ["07:00"], interval_days: null }]]) {
        const b = { box: "money_transaction", name: "Money transactions", quiet_hours: "23:00-08:00", ...state };
        seen[name] = [boxFields(b), boxScheduleShort(b)];
      }
      return seen;""")
    selected = lambda html: re.findall(r'<option value="([^"]+)" selected>', html)  # noqa: E731
    daily1, daily1_value = out["daily1"]
    assert selected(daily1) == ["08:30"] and "removeBoxTime(" not in daily1 and "addBoxTime(" in daily1
    assert daily1_value == "daily at 08:30"
    assert selected(out["daily3"][0]) == ["07:00", "13:00", "19:30"] and out["daily3"][1] == "daily, 3 times"
    assert selected(out["interval"][0]) == ["07:00"] and out["interval"][1] == "every 3 days at 07:00"
    assert selected(out["immediate"][0]) == ["23:00", "08:00"] and out["immediate"][1] == "at once"


@_node
def test_a_day_count_below_two_or_above_thirty_is_not_sent(tmp_path):
    out = _run(tmp_path, """await loadBoxSettings();
      routes["PUT /api/user/inbox/schedules/money_transaction"] = (b) => ({ status: 200, body: {
        schedule: b.schedule, run_times: ["07:00"], interval_days: b.interval_days ?? null, quiet_hours: "23:00-08:00" } });
      await setBoxSchedule("money_transaction", "interval");
      await setBoxDays("money_transaction", "1"); await setBoxDays("money_transaction", "31");
      return [sent("PUT").map((p) => p[1]), toasts.filter((x) => x[1] === "error"), boxOf("money_transaction").interval_days];""")
    puts, errors, days = out
    assert puts == [{"schedule": "interval", "interval_days": 3}]
    assert errors == [["Choose from 2 to 30 days.", "error"]] * 2 and days == 3


@_node
def test_only_a_box_that_takes_keys_offers_a_new_key_and_a_mint_reads_the_connections_again(tmp_path):
    out = _run(tmp_path, f"""const CONNECTIONS = {json.dumps(CONNECTIONS)};
      routes["GET /api/user/inbox/connections"] = {{ status: 200, body: {{ ...CONNECTIONS, key_boxes: [] }} }};
      await loadBoxSettings(); const none = group();
      routes["GET /api/user/inbox/connections"] = {{ status: 200, body: CONNECTIONS }};
      await loadBoxSettings(); const offered = group();
      toggleSettingsRow("box-money_transaction"); openBoxKeyForm("money_transaction"); setBoxKeyLabel("sms-forward");
      routes["POST /api/user/inbox/connections"] = {{ status: 201, body: MINTED }};
      const added = {{ kind: "key", grant_id: MINTED.grant_id, label: MINTED.label, box: MINTED.box,
        box_name: MINTED.box_name, granted_at: "2026-12-04T10:00:00+00:00", last_active: null }};
      routes["GET /api/user/inbox/connections"] = {{ status: 200, body: {{ ...CONNECTIONS,
        connections: [...CONNECTIONS.connections, added] }} }};
      const before = requests.length;
      await mintInboxKey("money_transaction");
      return [none, offered, requests.slice(before).map((r) => [r.method, r.url]), group()];""")
    none, offered, calls, after = out
    money = lambda html: html[html.index('id="srow-box-money_transaction-body"'):]  # noqa: E731
    assert "openBoxKeyForm" not in money(none) and "Desk assistant" in money(none)
    assert 'data-box="money_transaction" onclick="openBoxKeyForm(this.dataset.box)">New key</button>' in money(offered)
    assert calls == [["POST", "/api/user/inbox/connections"], ["GET", "/api/user/inbox/connections"]]
    assert "on request · 3 connections" in after and 'data-grant="k2" data-kind="key"' in money(after)
