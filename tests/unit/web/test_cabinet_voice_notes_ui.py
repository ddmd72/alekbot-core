"""The "Voice notes" row of Settings → Voice (VOICE_NOTES_RFC §9.5, §9.10; the approved mockup of 2026-12-14): one
dropdown "Process my notes", on screen only the chosen schedule's own fields, a switch that sends the schedule alone (the
server removes the values of the one left behind), one to four daily times, the closed row's value, the phone line from
the passkey list, every change saved at once with a toast and put back when refused. The markup is read as text; the
row's logic runs under node on a stand-in DOM. Times are invented (08:30, 13:00, 19:00)."""
import json
import re
import shutil
import subprocess

import pytest

from tests.unit.web.test_cabinet_settings import _SECTIONS_JS, _SETTINGS, _SETTINGS_JS, _dict, _element, _function

_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")

DAILY = {"schedule": "daily", "run_times": ["08:30"], "interval_days": None, "quiet_hours": "23:00-08:00"}
KEY = {"id": "k1", "kind": "capture_key", "label": "iPhone", "platform_hint": "iOS", "synced": False,
       "created_at": "2026-12-03T09:00:00+00:00", "last_used_at": None}
FACE_ID = {**KEY, "id": "k0", "kind": "webauthn", "created_at": "2026-12-05T09:00:00+00:00"}

_DOM = r"""
const LANG = {en: %(en)s, uk: %(uk)s};
let _currentLang = "en";
const t = (k) => LANG[_currentLang][k] || k;
const els = new Proxy({}, {get: (o, id) => o[id] ??= (() => {
  const classes = new Set(), attrs = {};
  return {id, textContent: "", innerHTML: "", value: "", disabled: false, attrs, scrolled: false,
    setAttribute(k, v) { attrs[k] = v; }, getAttribute(k) { return attrs[k] ?? null; },
    scrollIntoView() { this.scrolled = true; },
    classList: {toggle: (c, on) => { (on === undefined ? !classes.has(c) : on) ? classes.add(c) : classes.delete(c); },
                contains: (c) => classes.has(c)}};
})()});
const document = {getElementById: (id) => els[id]};
const API = "";
const toasts = [], requests = [], opened = [];
let routes = {}, failing = new Set();
const showToast = (m, kind) => toasts.push([m, kind]);
const escapeHtml = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
const openSettingsRow = (id) => opened.push(id);
const authFetch = async (url, init) => {
  const method = (init && init.method) || "GET";
  requests.push({method, url, body: init && init.body ? JSON.parse(init.body) : null});
  const key = method + " " + url;
  if (failing.has(key)) return {ok: false, status: 400, json: async () => ({error: "run_times"})};
  if (failing.has("throw " + key)) throw new Error("offline");
  const body = typeof routes[key] === "function" ? routes[key](JSON.parse(init.body)) : routes[key];
  return {ok: body !== undefined, status: body !== undefined ? 200 : 404, json: async () => body};
};
const GET = "GET /api/user/voice-notes/settings", PUT = "PUT /api/user/voice-notes/settings";
const KEYS = "GET /api/user/passkeys";
// The server stand-in answers a PUT with the state it would store: the schedule's own fields, the others back to the
// built-in (one 08:30), the quiet hours kept.
let stored = null;
const serve = (state, passkeys) => {
  stored = {...state};
  routes = {[GET]: stored, [KEYS]: {passkeys, offer: false}, [PUT]: (b) => {
    stored = {schedule: b.schedule, run_times: b.run_times || ["08:30"], interval_days: b.interval_days ?? null,
              quiet_hours: b.quiet_hours || stored.quiet_hours};
    return stored;
  }};
};
const fields = () => els["notes-fields"].innerHTML;
const view = () => {
  const html = fields();
  return {selects: (html.match(/<select /g) || []).length,
          selected: [...html.matchAll(/<option value="([^"]+)" selected>/g)].map((m) => m[1]),
          removes: (html.match(/removeNotesTime\(/g) || []).length, add: html.includes("addNotesTime()"),
          number: (/type="number"[^>]*value="(\d+)"/.exec(html) || [])[1] || null,
          quiet: html.includes("setNotesQuiet("), ask: html.includes('<span class="c-mono">$inbox</span>'),
          how: els["notes-how"].value, value: els["settings-notes-value"].textContent};
};
const puts = () => requests.filter((r) => r.method === "PUT").map((r) => r.body);
"""


def _block(text: str, start: str, end: str) -> str:
    a = text.index(start)
    return text[a:text.index(end, a)]


def _run(body: str):
    sources = "\n".join([
        _function("plural"), _function("setSettingsValue"), _function("fetchPasskeys"),
        _block(_SETTINGS_JS, "      /* ── Voice notes (Voice row", "      /* ── Voice message languages"),
    ])
    script = (_DOM % {"en": json.dumps(_dict("en")), "uk": json.dumps(_dict("uk"))}) + sources + \
        "\n(async () => {\n" + body + \
        "\n})().then((out) => process.stdout.write(JSON.stringify(out)), (e) => { console.error(e); process.exit(1); });"
    out = subprocess.run(["node", "-"], input=script, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def _json(value) -> str:
    return json.dumps(value)


# ---------------------------------------------------------------------------------------------------- the markup

def test_the_row_is_the_last_of_the_voice_group_and_opens_in_place():
    voice = _SETTINGS[_SETTINGS.index('id="settings-voice-label"'):_SETTINGS.index('id="settings-more-label"')]
    ids = re.findall(r'<button type="button" class="c-row" id="(srow-[a-z]+)"', voice)
    assert ids[-1] == "srow-notes"
    row = _element("srow-notes")
    assert 'onclick="toggleSettingsRow(\'notes\')"' in row and 'id="settings-notes-value"' in row and "c-chev" in row
    assert "notes" in re.search(r"const SETTINGS_ROWS = (\[.*?\]);", _SETTINGS_JS, re.S).group(1)


def test_the_body_is_one_line_the_phone_line_one_dropdown_and_the_chosen_options_box():
    body = _element("srow-notes-body")
    assert "style=" not in body
    assert body.count('<p class="c-hint"') == 1 and 'class="c-mini hidden" id="notes-phone"' in body
    select = _element("notes-how", body)
    assert 'onchange="setNotesSchedule(this.value)"' in select
    assert re.findall(r'<option value="(\w+)"', select) == ["daily", "interval", "immediate", "on_demand"]
    assert body.count("<select") == 1                              # the option's own fields are drawn by the script
    assert '<div class="c-mini c-sub hidden" id="notes-fields"></div>' in body


# ---------------------------------------------------------------------------------------------------- under node

@_node
def test_each_option_shows_only_its_own_fields():
    out = _run("""
      const seen = {};
      for (const [name, state] of [
          ["daily1", {schedule: "daily", run_times: ["08:30"], interval_days: null, quiet_hours: "23:00-08:00"}],
          ["daily3", {schedule: "daily", run_times: ["08:30", "13:00", "19:00"], interval_days: null, quiet_hours: "23:00-08:00"}],
          ["daily4", {schedule: "daily", run_times: ["06:00", "08:30", "13:00", "19:00"], interval_days: null, quiet_hours: "23:00-08:00"}],
          ["interval", {schedule: "interval", run_times: ["08:30"], interval_days: 3, quiet_hours: "23:00-08:00"}],
          ["immediate", {schedule: "immediate", run_times: ["08:30"], interval_days: null, quiet_hours: "23:00-08:00"}],
          ["on_demand", {schedule: "on_demand", run_times: ["08:30"], interval_days: null, quiet_hours: "23:00-08:00"}]]) {
        serve(state, []); await loadNotes(); seen[name] = view();
      }
      return seen;""")
    assert out["daily1"] == {"selects": 1, "selected": ["08:30"], "removes": 0, "add": True, "number": None,
                             "quiet": False, "ask": False, "how": "daily", "value": "Every day · 08:30"}
    assert out["daily3"] == {"selects": 3, "selected": ["08:30", "13:00", "19:00"], "removes": 3, "add": True,
                             "number": None, "quiet": False, "ask": False, "how": "daily", "value": "Every day · 3 times"}
    assert out["daily4"]["selects"] == 4 and out["daily4"]["removes"] == 4 and out["daily4"]["add"] is False
    assert out["interval"] == {"selects": 1, "selected": ["08:30"], "removes": 0, "add": False, "number": "3",
                               "quiet": False, "ask": False, "how": "interval", "value": "Every 3 days · 08:30"}
    assert out["immediate"] == {"selects": 2, "selected": ["23:00", "08:00"], "removes": 0, "add": False,
                                "number": None, "quiet": True, "ask": False, "how": "immediate",
                                "value": "Right after I record"}
    assert out["on_demand"] == {"selects": 0, "selected": [], "removes": 0, "add": False, "number": None,
                                "quiet": False, "ask": True, "how": "on_demand", "value": "When I ask"}


@_node
def test_the_texts_of_the_options_and_the_value_in_another_language():
    out = _run(f"""
      serve({_json(DAILY)}, []); await loadNotes(); const daily = fields();
      serve({{...{_json(DAILY)}, schedule: "on_demand"}}, []); await loadNotes(); const ask = fields();
      serve({{...{_json(DAILY)}, schedule: "immediate"}}, []); await loadNotes(); const quiet = fields();
      _currentLang = "uk"; serve({{...{_json(DAILY)}, run_times: ["08:30", "13:00", "19:00"]}}, []); await loadNotes();
      return [daily, ask, quiet, els["settings-notes-value"].textContent];""")
    daily, ask, quiet, uk_value = out
    assert "In your timezone." in daily and "+ Add a time" in daily
    assert ask == '<p class="c-hint">Send <span class="c-mono">$inbox</span> in chat, or press <b>Process now</b> ' \
                  'in the Inbox tab.</p>'
    assert "Each note gets its own message." in quiet and "Not between" in quiet
    assert uk_value == "Щодня · 3 рази"


@_node
def test_switching_the_option_sends_the_schedule_alone_and_shows_only_the_new_fields():
    out = _run(f"""
      serve({{...{_json(DAILY)}, run_times: ["08:30", "13:00", "19:00"]}}, []); await loadNotes();
      await setNotesSchedule("on_demand"); const asked = view();
      await setNotesSchedule("interval"); const every = view();
      await setNotesSchedule("daily"); const back = view();
      await setNotesSchedule("daily");                                    // the same choice: nothing to send
      return {{puts: puts(), asked, every, back, toasts}};""")
    assert out["puts"] == [{"schedule": "on_demand"}, {"schedule": "interval", "interval_days": 3},
                           {"schedule": "daily"}]
    assert out["asked"]["selects"] == 0 and out["asked"]["ask"] and out["asked"]["value"] == "When I ask"
    assert out["every"]["number"] == "3" and out["every"]["selects"] == 1 and out["every"]["removes"] == 0
    assert out["back"]["selected"] == ["08:30"] and out["back"]["removes"] == 0          # the three times are gone
    assert out["toasts"] == [["Saved", "success"]] * 3


@_node
def test_a_time_is_added_up_to_four_and_removed_down_to_one():
    out = _run(f"""
      serve({_json(DAILY)}, []); await loadNotes();
      await removeNotesTime(0);                                           // the last time stays
      await addNotesTime(); await addNotesTime(); await addNotesTime();
      const four = view();
      await addNotesTime();                                               // no fifth
      await removeNotesTime(1);
      return {{puts: puts(), four, after: view()}};""")
    assert out["puts"] == [{"schedule": "daily", "run_times": ["08:30", "09:30"]},
                           {"schedule": "daily", "run_times": ["08:30", "09:30", "10:30"]},
                           {"schedule": "daily", "run_times": ["08:30", "09:30", "10:30", "11:30"]},
                           {"schedule": "daily", "run_times": ["08:30", "10:30", "11:30"]}]
    assert out["four"]["selects"] == 4 and out["four"]["add"] is False and out["four"]["removes"] == 4
    assert out["after"]["selects"] == 3 and out["after"]["add"] is True


@_node
def test_each_field_saves_its_whole_option_at_once():
    out = _run(f"""
      serve({{...{_json(DAILY)}, run_times: ["08:30", "13:00"]}}, []); await loadNotes();
      await setNotesTime(1, "19:00");
      await setNotesTime(0, "19:00");                                     // already on the list: not sent
      serve({{...{_json(DAILY)}, schedule: "interval", interval_days: 3}}, []); await loadNotes();
      await setNotesDays("5"); await setNotesTime(0, "07:00");
      await setNotesDays("1"); await setNotesDays("31");                  // outside 2-30: not sent
      serve({{...{_json(DAILY)}, schedule: "immediate"}}, []); await loadNotes();
      await setNotesQuiet(1, "07:00"); await setNotesQuiet(0, "22:30");
      return {{puts: puts(), toasts, quiet: view().selected}};""")
    assert out["puts"] == [{"schedule": "daily", "run_times": ["08:30", "19:00"]},
                           {"schedule": "interval", "interval_days": 5, "run_times": ["08:30"]},
                           {"schedule": "interval", "interval_days": 5, "run_times": ["07:00"]},
                           {"schedule": "immediate", "quiet_hours": "23:00-07:00"},
                           {"schedule": "immediate", "quiet_hours": "22:30-07:00"}]
    assert out["quiet"] == ["22:30", "07:00"]
    errors = [m for m, kind in out["toasts"] if kind == "error"]
    assert errors == ["That time is already on the list.", "Choose from 2 to 30 days.", "Choose from 2 to 30 days."]


@_node
def test_a_refused_or_failed_save_puts_the_previous_state_back():
    out = _run(f"""
      serve({{...{_json(DAILY)}, run_times: ["08:30", "13:00"]}}, []); await loadNotes();
      failing.add(PUT); await setNotesSchedule("on_demand");
      const refused = view();
      failing.clear(); failing.add("throw " + PUT); await addNotesTime();
      return {{refused, failed: view(), toasts}};""")
    for state in (out["refused"], out["failed"]):
        assert state["how"] == "daily" and state["selected"] == ["08:30", "13:00"]
        assert state["value"] == "Every day · 2 times"
    assert out["toasts"] == [["Could not save. Try again.", "error"]] * 2


@_node
def test_the_phone_line_names_the_newest_capture_key_and_links_to_where_keys_are_removed():
    out = _run(f"""
      const seen = [];
      for (const keys of [[{_json(KEY)}, {_json(FACE_ID)}], [{_json(FACE_ID)}]]) {{
        serve({_json(DAILY)}, keys); await loadNotes();
        seen.push([els["notes-phone"].innerHTML, els["notes-phone"].classList.contains("hidden")]);
      }}
      failing.add(KEYS); await loadNotes();
      seen.push([els["notes-phone"].innerHTML, els["notes-phone"].classList.contains("hidden")]);
      failing.clear(); serve({_json(DAILY)}, [{_json(KEY)}]); await loadNotes(); openNotesDevices();
      return {{seen, opened, scrolled: els["srow-passkeys"].scrolled}};""")
    (with_key, shown), (no_key, shown_none), (failed, hidden) = out["seen"]
    assert not shown and not shown_none and hidden and failed == ""
    assert re.search(r"iPhone capture key added on [^<]*2026", with_key)
    assert 'onclick="openNotesDevices()">Devices</button>' in with_key
    assert "Record notes from the iPhone app" in no_key and "<button" not in no_key
    assert out["opened"] == ["passkeys"] and out["scrolled"] is True


@_node
def test_a_failed_read_leaves_the_value_blank_and_the_dropdown_off():
    out = _run("""
      routes = {}; await loadNotes();
      return [els["settings-notes-value"].textContent, els["notes-how"].disabled, fields(),
              els["notes-fields"].classList.contains("hidden")];""")
    assert out == ["", True, "", True]
