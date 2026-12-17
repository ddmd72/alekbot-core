"""The system owner's administration area in the Cabinet (CONFIG_OVERRIDE_HIERARCHY_RFC §4.7–§4.9, §6.2;
CABINET_REDESIGN_RFC §5.1): the Administration group of Settings shown only on the owner-only probe, the view with its
own address, the cards built from the view's rows (value, source chip, the inherited default as a hint, a reset for an
own value), nothing saved at once (a pending set, a server preview, Apply with the preview's `expected`, 409 → a fresh
review, the step-up on `passkey_required`), the access list as its own set, the actions through the same dialog, and
every string in the four languages (the registry's keys included).

The page is read as text; the logic of `cabinet-admin.js` runs under node against a small fake DOM and a scripted
`authFetch`, with the script passed through a temp file (a Linux argument is limited to ~128 KB). Every name and address
in this file is invented (`example.com` / `example.org`)."""
import json
import re
import shutil
import subprocess

import pytest

from src.domain.config_admin import AdminAction, AdminRefusal
from src.domain.setting_registry import REGISTRY, AppliesWhen, Invalid, Source
from src.domain.user import InactiveReason
from tests.unit.web.cabinet_source import STATIC, cabinet_source

_HTML = cabinet_source()
_SHELL = (STATIC / "cabinet.html").read_text(encoding="utf-8")
_ADMIN_JS = (STATIC / "cabinet-admin.js").read_text(encoding="utf-8")
_SETTINGS_JS = (STATIC / "cabinet-settings.js").read_text(encoding="utf-8")
_SHELL_JS = (STATIC / "cabinet-shell.js").read_text(encoding="utf-8")
_STRINGS_JS = (STATIC / "cabinet-strings.js").read_text(encoding="utf-8")
_CSS = (STATIC / "cabinet.css").read_text(encoding="utf-8")
LANGS = ("en", "uk", "fr", "es")
_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


def _dict(lang: str) -> dict:
    start = _STRINGS_JS.index(f"        {lang}: {{")
    block = _STRINGS_JS[start:_STRINGS_JS.index("\n        },", start)]
    return dict(re.findall(r'"([a-z_.0-9]+)": "((?:[^"\\]|\\.)*)"', block))


_DICTS = {lang: _dict(lang) for lang in LANGS}


def _element(element_id: str, html: str = _SHELL) -> str:
    start = re.search(r'<(\w+)[^>]*\bid="' + re.escape(element_id) + '"', html)
    assert start, element_id
    tag, depth, i = start.group(1), 0, start.start()
    for m in re.finditer(rf"<(/?){tag}\b[^>]*>", html[i:]):
        depth += -1 if m.group(1) else 1
        if depth == 0:
            return html[i:i + m.end()]
    raise AssertionError(element_id)


def _function(name: str, src: str) -> str:
    match = re.search(r"\n(      (?:async )?function " + name + r"\(.*?\n      \})\n", src, re.S)
    assert match, name
    return match.group(1)


# ------------------------------------------------------------------------------------------------ the markup

def test_the_script_loads_after_the_settings_script_it_builds_on():
    order = re.findall(r'<script src="/cabinet/assets/([\w.-]+)"></script>', _SHELL)
    assert order.index("cabinet-settings.js") < order.index("cabinet-admin.js")


def test_the_entry_is_a_hidden_group_after_more_with_one_row_and_the_view_has_its_own_container():
    settings = _element("section-settings")
    entry = _element("admin-entry")
    assert 'id="admin-entry" class="hidden"' in settings
    assert settings.index('id="settings-more-label"') < settings.index('id="admin-entry"')
    assert entry.count('class="c-row"') == 1 and 'onclick="openAdmin()"' in entry
    assert 'id="admin-entry-value"' in entry and 'class="c-glabel"' in entry
    assert re.search(r'<div class="c-col hidden" id="admin-view"></div>', settings)
    assert 'id="settings-main"' in settings
    assert settings.index('id="settings-main"') < settings.index('id="admin-view"')


def test_no_inline_style_in_the_new_markup_the_script_or_the_rows_it_draws():
    assert "style=" not in _element("admin-entry")
    assert not re.search(r"\sstyle\s*=", _ADMIN_JS) and ".style." not in _ADMIN_JS


def test_the_gate_is_the_owner_only_probe_never_the_account_role():
    assert "isOwner(" not in _ADMIN_JS
    assert "`${API}/api/admin/probe`" in _ADMIN_JS
    load = _function("loadSettings", _SETTINGS_JS)
    assert "closeAdminView();" in load and "loadAdminEntry();" in load
    entry = _function("loadAdminEntry", _ADMIN_JS)
    assert 'probe.status === 200' in entry and 'classList.toggle("hidden", !_adminOk)' in entry


def test_the_view_has_its_own_address_through_the_settings_alias():
    assert re.search(r'SECTION_ALIASES = \{[^}]*\badmin: "settings"', _SHELL_JS)
    # every move is a browser history step now (owner decision, admin fix batch): the address is written with a push
    assert 'qs.set("tab", "admin")' in _function("adminAddressQuery", _ADMIN_JS)
    assert "history.pushState({ admin: step }, \"\", url)" in _function("adminWriteStep", _ADMIN_JS)


@pytest.mark.parametrize("path", [
    "`${API}/api/admin/users`", "`${API}/api/admin/accounts`", "`${adminBase(target)}/view`",
    "`${adminBase(rv.target)}/preview`", "`${adminBase(rv.target)}/apply`",
    "`${adminBase(rv.target)}/actions/${encodeURIComponent(rv.action)}/preview`",
    "`${adminBase(rv.target)}/actions/${encodeURIComponent(rv.action)}/apply`",
])
def test_every_route_of_the_contract_is_requested(path):
    assert path in _ADMIN_JS
    assert "`${API}/api/admin/${encodeURIComponent(target)}`" in _function("adminBase", _ADMIN_JS)


def test_server_values_reach_handlers_through_data_attributes_only():
    for handler in re.findall(r'on[a-z]+="([^"]*)"', _ADMIN_JS):
        assert "${" not in handler, handler


def test_the_source_chip_has_four_kinds_and_the_pending_bar_is_sticky():
    for kind in ("own", "account", "system", "built_in"):
        assert re.search(r"\n      \.c-src-" + kind + r" \{", _CSS), kind
    rules = {kind: re.search(r"\n      \.c-src-" + kind + r" \{(.*?)\}", _CSS, re.S).group(1)
             for kind in ("own", "account", "system", "built_in")}
    assert len(set(rules.values())) == 4
    assert all("#" not in rule and "rgba" not in rule for rule in rules.values())    # tokens only: light and dark
    pending = re.search(r"\n      \.c-pending \{(.*?)\}", _CSS, re.S).group(1)
    assert "position: sticky;" in pending


# ------------------------------------------------------------------------------------------------ the strings

def _plural_bases() -> set:
    return set(re.findall(r'plural\("(admin\.[a-z_.]+)"', _ADMIN_JS)) | {
        "admin.effect.evict_agent_snapshot", "admin.effect.rebuild_biography"}


def _static_keys() -> set:
    keys = set(re.findall(r'"(admin\.[a-z_.]+)"', _ADMIN_JS)) - _plural_bases()
    return {k for k in keys if not k.endswith(".")}


def _dynamic_keys() -> set:
    keys = {f"admin.src.{s.value}" for s in Source} | {"admin.src.own"}
    keys |= {f"admin.legend.{k}" for k in ("own", "account", "system", "built_in", "note")}
    keys |= {f"admin.tab.{t}" for t in ("system", "accounts", "users")}
    keys |= {f"admin.lead.{t}" for t in ("system", "account", "user")}
    keys |= {f"admin.applies.{a.value}" for a in AppliesWhen}
    keys |= {f"admin.refusal.{r.value}" for r in AdminRefusal}
    keys |= {f"admin.invalid.{i.value}" for i in Invalid}
    keys |= {f"admin.reason.{r.value}" for r in InactiveReason}
    keys |= {f"admin.role.{r}" for r in ("owner", "member", "viewer")}
    keys |= {f"admin.na.{n}" for n in ("tier", "daily_token_limit", "monthly_cost_limit")}
    keys |= {f"admin.ref.{n}" for n in ("model_catalogue", "allowed_providers")}
    keys |= {f"admin.action.{a.value}.{part}" for a in AdminAction for part in ("title", "what", "revert")}
    return keys


def _registry_keys() -> set:
    return {key for decl in REGISTRY for key in (decl.group, decl.title_key, decl.hint_key)}


def test_every_registry_title_hint_and_group_key_exists_in_the_four_languages():
    keys = _registry_keys()
    assert len(keys) >= 10
    for key in sorted(keys):
        for lang in LANGS:
            assert _DICTS[lang].get(key), (lang, key)


def test_every_admin_string_the_script_uses_exists_in_the_four_languages():
    keys = _static_keys() | _dynamic_keys() | {"nav.settings"}
    assert len(keys) > 150
    for key in sorted(keys):
        for lang in LANGS:
            assert _DICTS[lang].get(key), (lang, key)


def test_every_plural_has_its_forms_in_each_language():
    for base in sorted(_plural_bases()):
        for lang in LANGS:
            for form in ("one", "other"):
                assert _DICTS[lang].get(f"{base}_{form}"), (lang, base, form)
        for form in ("few", "many"):
            assert _DICTS["uk"].get(f"{base}_{form}"), (base, form)
        for lang in LANGS:
            assert "{n}" in _DICTS[lang][f"{base}_other"], (lang, base)


def test_the_four_languages_differ_where_they_should():
    for key in ("admin.review_apply", "admin.discard_confirm", "admin.without_own", "admin.intent_access.hint",
                "admin.wl.remove_note", "admin.review.proof_note", "admin.refusal.stale"):
        assert len({_DICTS[lang][key] for lang in LANGS}) == len(LANGS), key


def test_placeholders_survive_translation():
    for key, text in _DICTS["en"].items():
        if not key.startswith("admin."):
            continue
        names = set(re.findall(r"\{(\w+)\}", text))
        for lang in LANGS[1:]:
            assert set(re.findall(r"\{(\w+)\}", _DICTS[lang].get(key, text))) == names, (lang, key)


# ------------------------------------------------------------------------------------------------ the logic, under node

_PRELUDE = r"""
const calls = [];
const toasts = [];
const assigned = [];
const addresses = [];
const nodes = {};
const store = {};
let dialog = null;
const classes = () => { const s = new Set(); return { s, add: (c) => s.add(c), remove: (c) => s.delete(c),
  toggle: (c, on) => (on ? s.add(c) : s.delete(c)), contains: (c) => s.has(c) }; };
const stub = (id) => (nodes[id] = nodes[id] || { id, innerHTML: "", textContent: "", value: "", disabled: false,
  dataset: {}, classList: classes(), focus() {}, querySelectorAll() { return []; } });
nodes["admin-entry"] = stub("admin-entry"); nodes["admin-entry"].classList.add("hidden");
nodes["admin-view"] = stub("admin-view"); nodes["admin-view"].classList.add("hidden");
globalThis.document = { getElementById: (id) => (id === "admin-review-dialog" ? dialog : stub(id)) };
globalThis.window = { location: { pathname: "/cabinet", search: "", assign: (u) => assigned.push(u) },
  scrollTo() {}, addEventListener() {} };
globalThis.history = { state: null, replaceState: (s, t, url) => addresses.push(url) };
globalThis.sessionStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); },
  removeItem: (k) => { delete store[k]; } };
globalThis.confirm = () => true;
const API = "";
const I18N_SELECTORS = {};
let _currentLang = "en";
let _activeSection = "settings";
let currentUser = { user: { user_id: "u-owner" } };
const SETTINGS_ENTRY = new URLSearchParams(globalThis.ENTRY || "");
globalThis.ROUTES = {};
globalThis.STEP_UP = false;
const authFetch = async (url, opts) => {
  const method = (opts && opts.method) || "GET";
  const body = opts && opts.body ? JSON.parse(opts.body) : null;
  calls.push([method, url, body]);
  const queue = ROUTES[`${method} ${url}`];
  const answer = Array.isArray(queue) ? (queue.length > 1 ? queue.shift() : queue[0]) : queue;
  const r = answer || { status: 404, data: { error: "not_found" } };
  return { ok: r.status >= 200 && r.status < 300, status: r.status, json: async () => r.data };
};
const showToast = (msg, type) => toasts.push([msg, type]);
async function stepUpIfLocal() { calls.push(["STEP_UP"]); return STEP_UP; }
function writeAddress(name) { addresses.push(`section:${name}`); }
function renderModal(id, title, body, footer) {
  const parts = { ".modal-title": { textContent: title }, ".modal-body": { innerHTML: body }, ".modal-footer": { innerHTML: footer } };
  dialog = { id: `${id}-dialog`, parts, querySelector: (s) => parts[s] };
}
function closeModal() { dialog = null; }
function escapeHtml(str) { return String(str ?? "").replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";"); }
function setSettingsValue(id, text) { stub(id).textContent = text; }
%(strings)s
function t(key) { return (LANG_DICT[_currentLang] || LANG_DICT["en"])[key] || key; }
%(plural)s
const modal = () => (dialog ? { title: dialog.parts[".modal-title"].textContent, body: dialog.parts[".modal-body"].innerHTML,
  footer: dialog.parts[".modal-footer"].innerHTML } : null);
const view = () => nodes["admin-view"].innerHTML;
const out = (x) => process.stdout.write(JSON.stringify(x));
"""

_USERS = [
    {"user_id": "u-owner", "display_name": "Test Owner", "email": "owner@example.com", "account_id": "acc-1",
     "is_active": True, "inactive_reason": None},
    {"user_id": "u-two", "display_name": "Sample User", "email": "sample@example.org", "account_id": "acc-1",
     "is_active": False, "inactive_reason": "pin_attempts"},
]
_ACCOUNTS = [{"account_id": "acc-1", "members": 2, "is_active": True}]


def _row(ref, **levels):
    key = ref.split(":")[0]
    base = {"ref": ref, "title_key": f"admin.{key}.title", "hint_key": f"admin.{key}.hint", "group": "admin.group.access",
            "applies_when": "next_turn", "built_in": True, "system": None, "account": None, "user": None,
            "effective": True, "source": "built_in", "drift": None, "members": []}
    base.update(levels)
    return base


_USER_VIEW = {"target": {"level": "user", "id": "u-two"}, "rows": [
    _row("intent_access:search_email", system=False, effective=False, source="system"),
    _row("intent_access:create_html_page", user=True, effective=True, source="user"),
    _row("external_tasks_enabled", built_in=False, account=False, effective=False, source="account"),
], "read_only": {"is_active": False, "inactive_reason": "pin_attempts", "account_id": "acc-1", "user_decided": {
    "timezone": "Europe/Lisbon", "location": "somewhere", "preferred_language": "fr", "agent_mirror": True,
    "voice_languages": ["fr", "en"], "gmail_auto_index": True, "gmail_auto_index_hour": 8, "gmail_daily_review": False,
    "gmail_daily_review_hour": None, "drive_copy_deep_research": False, "deep_research_second_pass": True,
    "memory_inbox_triage_interval_days": 3}}, "refusal": None}

_SYSTEM_VIEW = {"target": {"level": "system", "id": None}, "rows": [
    _row("intent_access:search_email", system=False, effective=False, source="system",
         drift={"recorded": False, "current": True}),
    _row("external_tasks_enabled", built_in=False, effective=False),
    {**_row("whitelist_emails", group="admin.group.system_access", applies_when="immediately", built_in=None,
            effective=None, source=None), "members": ["owner@example.com"]},
    {**_row("whitelist_domains", group="admin.group.system_access", applies_when="immediately", built_in=None,
            effective=None, source=None), "members": []},
], "read_only": {"provider_catalogue": {
    "allowed_providers": {"smart": ["claude", "openai"], "router": ["gemini"]},
    "models": {"claude": {"eco": "model-a-small", "performance": "model-a-large"}}}}, "refusal": None}

_PREVIEW = {"target": {"level": "user", "id": "u-two"}, "changes": [{
    "ref": "external_tasks_enabled", "title_key": "admin.external_tasks_enabled.title",
    "hint_key": "admin.external_tasks_enabled.hint", "group": "admin.group.access", "stored_old": None,
    "stored_new": True, "old": False, "new": True, "source_old": "account", "source_new": "user",
    "affected": {"count": 1, "user_ids": ["u-two"]}, "applies_when": "next_turn",
    "effects": [{"effect": "evict_agent_snapshot", "users": 1, "accounts": 0}],
    "revert": {"ref": "external_tasks_enabled", "value": None}, "requires_proof": True, "invalid": None,
    "affected_accounts": ["acc-1"]}], "expected": {"external_tasks_enabled": None}, "refusal": None}

_BASE_ROUTES = {
    "GET /api/admin/probe": {"status": 200, "data": {}},
    "GET /api/admin/users": {"status": 200, "data": {"users": _USERS}},
    "GET /api/admin/accounts": {"status": 200, "data": {"accounts": _ACCOUNTS}},
    "GET /api/admin/user%3Au-two/view": {"status": 200, "data": _USER_VIEW},
    "GET /api/admin/system/view": {"status": 200, "data": _SYSTEM_VIEW},
}


def _plural_js() -> str:
    return _function("plural", _SETTINGS_JS)


def _run(tmp_path, body: str, routes=None, entry: str = ""):
    script = (f"globalThis.ENTRY = {json.dumps(entry)};\n"
              + _PRELUDE % {"strings": _STRINGS_JS, "plural": _plural_js()}
              + _ADMIN_JS
              + f"\nObject.assign(ROUTES, {json.dumps({**_BASE_ROUTES, **(routes or {})})});\n"
              + "(async () => {\n" + body + "\n})().catch((e) => { console.error(e && e.stack || e); process.exit(3); });\n")
    path = tmp_path / "admin_probe.js"
    path.write_text(script, encoding="utf-8")
    result = subprocess.run(["node", str(path)], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@_node
def test_a_probe_other_than_200_keeps_the_group_hidden_and_reads_nothing_else(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry();
      out({ hidden: nodes["admin-entry"].classList.contains("hidden"), calls });""",
               routes={"GET /api/admin/probe": {"status": 404, "data": {"error": "not_found"}}})
    assert res["hidden"] is True
    assert res["calls"] == [["GET", "/api/admin/probe", None]]


@_node
def test_the_owner_sees_the_group_with_the_counts(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry();
      out({ hidden: nodes["admin-entry"].classList.contains("hidden"), value: nodes["admin-entry-value"].textContent });""")
    assert res == {"hidden": False, "value": "2 users · 1 account"}


@_node
def test_the_view_opens_from_its_address_and_writes_it_back(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry();
      out({ addresses, shown: !nodes["admin-view"].classList.contains("hidden"),
            mainHidden: nodes["settings-main"].classList.contains("hidden"), html: view() });""",
               entry="tab=admin&view=users&id=u-two")
    assert res["shown"] and res["mainHidden"]
    assert res["addresses"][-1] == "/cabinet?tab=admin&view=users&id=u-two"
    assert "<h1 class=\"c-title\">Sample User" in res["html"]


@_node
def test_the_users_list_marks_the_owner_and_a_locked_user_and_escapes_names(tmp_path):
    users = [{**_USERS[0]}, {**_USERS[1], "display_name": "<img src=x onerror=alert(1)>"}]
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("users", ""); out(view());""",
               routes={"GET /api/admin/users": {"status": 200, "data": {"users": users}}})
    assert "<img" not in res and "&#60;img" in res
    assert re.search(r'data-id="u-two" onclick="adminOpenUser\(this\.dataset\.id\)"', res)
    assert '<span class="c-chip c-chip-warn">locked</span>' in res and "five wrong PINs" in res
    assert '<span class="c-chip c-chip-off">you</span>' in res
    assert 'aria-pressed="true" data-tab="users"' in res


@_node
def test_a_user_card_shows_value_source_and_the_inherited_default_as_a_hint(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("users", "user:u-two");
      adminToggleFamily("intent_access"); out(view());""")
    # the scalar inherits from the account: grey switch, account chip, the hint names the value, its source and that
    # the switch overrides it (owner decision, admin fix batch)
    ext = res[res.index("External task queue"):]
    assert "Applies from the account: off. Switch it to set one for this user." in ext
    assert '<span class="c-src c-src-account">account</span>' in ext and 'class="c-switch c-inh"' in ext
    # the family is one row, opened to its members, each with its chip; an own value carries a reset
    assert "1 of 2 on · 1 own" in res
    assert '<span class="c-src c-src-system">system</span>' in res
    html_page = res[res.index(">create_html_page<"):res.index(">search_email<")] if res.index(">create_html_page<") < res.index(">search_email<") else res[res.index(">create_html_page<"):]
    assert '<span class="c-src c-src-own">own</span>' in html_page and "adminReset(this.dataset.ref)" in html_page
    # read-only blocks and the actions of a user card
    assert "Decided by the user · view only" in res and "Europe/Lisbon · city set" in res and "somewhere" not in res
    assert 'data-action="unlock"' in res and 'data-action="reset_user_cache"' in res and 'data-action="lock"' not in res


@_node
def test_an_edit_only_enters_the_pending_set_and_moving_back_leaves_it(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("users", "user:u-two");
      const before = calls.length;
      adminToggle({ dataset: { ref: "external_tasks_enabled" }, checked: true });
      const staged = { pending: JSON.parse(JSON.stringify(_adminPending)), bar: view().includes("1 change not applied"),
        posts: calls.slice(before).filter((c) => c[0] === "POST").length, changed: view().includes("c-set-pending") };
      adminToggle({ dataset: { ref: "external_tasks_enabled" }, checked: false });
      out({ staged, after: _adminPending, bar: view().includes("c-pending") });""")
    assert res["staged"] == {"pending": {"external_tasks_enabled": {"value": True, "keep": False}}, "bar": True,
                             "posts": 0, "changed": True}
    assert res["after"] == {} and res["bar"] is False


@_node
def test_a_reset_stages_inherit_and_review_shows_every_part_of_the_change(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("users", "user:u-two");
      adminToggle({ dataset: { ref: "external_tasks_enabled" }, checked: true });
      adminReset("intent_access:create_html_page");
      await adminReview("settings");
      out({ post: calls.find((c) => c[1].endsWith("/preview")), modal: modal() });""",
               routes={"POST /api/admin/user%3Au-two/preview": {"status": 200, "data": _PREVIEW}})
    assert res["post"] == ["POST", "/api/admin/user%3Au-two/preview", {"changes": [
        {"ref": "external_tasks_enabled", "value": True}, {"ref": "intent_access:create_html_page", "value": None}]}]
    body = res["modal"]["body"]
    for part in ("Where: Sample User", "What it does", "Lets the assistant hand tasks", "off",
                 '<span class="c-src c-src-account">account</span> → on <span class="c-src c-src-own">own</span>',
                 "1 user: Sample User", "From the next turn", "the agents of 1 user are rebuilt on their next turn",
                 "Reset it here, so it inherits again.", "Needs a fresh proof"):
        assert part in body, part
    assert 'onclick="adminApply()"' in res["modal"]["footer"] and " disabled" not in res["modal"]["footer"]


@_node
def test_apply_sends_the_previews_expected_and_clears_the_set(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("users", "user:u-two");
      adminToggle({ dataset: { ref: "external_tasks_enabled" }, checked: true });
      await adminReview("settings"); await adminApply();
      out({ apply: calls.find((c) => c[1].endsWith("/apply")), pending: _adminPending, toasts, open: !!dialog,
            reread: calls.filter((c) => c[1].endsWith("/view")).length });""",
               routes={"POST /api/admin/user%3Au-two/preview": {"status": 200, "data": _PREVIEW},
                       "POST /api/admin/user%3Au-two/apply": {"status": 200, "data": {"applied": True, "refusal": None}}})
    assert res["apply"] == ["POST", "/api/admin/user%3Au-two/apply", {
        "changes": [{"ref": "external_tasks_enabled", "value": True}], "expected": {"external_tasks_enabled": None}}]
    assert res["pending"] == {} and res["toasts"] == [["Applied", "success"]] and res["open"] is False
    assert res["reread"] == 2


@_node
def test_a_stale_apply_says_so_and_reviews_again(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("users", "user:u-two");
      adminToggle({ dataset: { ref: "external_tasks_enabled" }, checked: true });
      await adminReview("settings"); await adminApply();
      out({ previews: calls.filter((c) => c[1].endsWith("/preview")).length, modal: modal(), pending: _adminPending });""",
               routes={"POST /api/admin/user%3Au-two/preview": {"status": 200, "data": _PREVIEW},
                       "POST /api/admin/user%3Au-two/apply": {"status": 409, "data": {"applied": False, "refusal": "stale"}}})
    assert res["previews"] == 2
    assert "A value changed since this review." in res["modal"]["body"]
    assert res["pending"] == {"external_tasks_enabled": {"value": True, "keep": False}}


@_node
def test_passkey_required_runs_the_step_up_and_applies_again(tmp_path):
    res = _run(tmp_path, """STEP_UP = true; await loadAdminEntry(); await openAdmin("users", "user:u-two");
      adminToggle({ dataset: { ref: "external_tasks_enabled" }, checked: true });
      await adminReview("settings"); await adminApply();
      out({ seq: calls.filter((c) => c[0] === "STEP_UP" || c[1].endsWith("/apply")).map((c) => c[0]), toasts });""",
               routes={"POST /api/admin/user%3Au-two/preview": {"status": 200, "data": _PREVIEW},
                       "POST /api/admin/user%3Au-two/apply": [
                           {"status": 400, "data": {"error": "passkey_required"}},
                           {"status": 200, "data": {"applied": True, "refusal": None}}]})
    assert res["seq"] == ["POST", "STEP_UP", "POST"]
    assert res["toasts"] == [["Applied", "success"]]


@_node
def test_without_a_passkey_here_the_set_waits_across_a_google_sign_in_and_is_reviewed_again(tmp_path):
    first = _run(tmp_path, """await loadAdminEntry(); await openAdmin("users", "user:u-two");
      adminToggle({ dataset: { ref: "external_tasks_enabled" }, checked: true });
      await adminReview("settings"); await adminApply();
      out({ assigned, store });""",
                 routes={"POST /api/admin/user%3Au-two/preview": {"status": 200, "data": _PREVIEW},
                         "POST /api/admin/user%3Au-two/apply": {"status": 400, "data": {"error": "passkey_required"}}})
    assert first["assigned"] == ["/auth/login/google?next=" + "%2Fcabinet%3Ftab%3Dadmin%26view%3Dusers%26id%3Du-two"
                                 "%26resume%3Dadmin_apply"]
    saved = json.loads(first["store"]["alek.pendingAdmin"])
    assert saved == {"kind": "settings", "target": "user:u-two", "action": "",
                     "changes": [{"ref": "external_tasks_enabled", "value": True}]}
    back = _run(tmp_path, f"""sessionStorage.setItem("alek.pendingAdmin", {json.dumps(json.dumps(saved))});
      await loadAdminEntry();
      out({{ pending: _adminPending, previews: calls.filter((c) => c[1].endsWith("/preview")).length,
             resumed: _adminReview && _adminReview.resumed, modal: !!dialog, left: store }});""",
                entry="tab=admin&view=users&id=u-two&resume=admin_apply",
                routes={"POST /api/admin/user%3Au-two/preview": {"status": 200, "data": _PREVIEW}})
    assert back == {"pending": {"external_tasks_enabled": {"value": True, "keep": True}}, "previews": 1,
                    "resumed": True, "modal": True, "left": {}}


@_node
def test_the_access_list_is_its_own_set_with_its_own_apply(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("system", "system");
      adminToggle({ dataset: { ref: "external_tasks_enabled" }, checked: true });
      stub("admin-add-whitelist_emails").value = "  New.Person@Example.org ";
      adminListAdd("whitelist_emails");
      adminListRemove("whitelist_emails:owner@example.com");
      stub("admin-add-whitelist_domains").value = "not a domain";
      adminListAdd("whitelist_domains");
      const html = view();
      await adminReview("access");
      out({ post: calls.find((c) => c[1].endsWith("/preview")), pending: _adminPending, list: _adminList, toasts, html });""",
               routes={"POST /api/admin/system/preview": {"status": 200, "data": {"changes": [], "expected": {}}}})
    assert res["post"] == ["POST", "/api/admin/system/preview", {"changes": [
        {"ref": "whitelist_emails:new.person@example.org", "value": True},
        {"ref": "whitelist_emails:owner@example.com", "value": None}]}]
    assert res["pending"] == {"external_tasks_enabled": {"value": True, "keep": False}}       # untouched, its own set
    assert res["toasts"] == [["That is not a domain.", "error"]]
    assert "2 changes to the list" in res["html"] and "c-member c-member-out" in res["html"]
    assert "Access to the system" in res["html"]


@_node
def test_built_in_drift_offers_keep_and_take_as_pending_changes(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("system", "system");
      const banner = view().includes("The built-in value changed in the code");
      adminDriftKeep("intent_access:search_email"); const keep = JSON.parse(JSON.stringify(_adminPending));
      adminUndo("intent_access:search_email"); adminDriftTake("intent_access:search_email");
      out({ banner, keep, take: _adminPending });""")
    assert res["banner"] is True
    assert res["keep"] == {"intent_access:search_email": {"value": False, "keep": True}}
    assert res["take"] == {"intent_access:search_email": {"value": None, "keep": False}}


@_node
def test_an_action_goes_through_the_same_dialog_with_its_expected_state(tmp_path):
    preview = {"action": "unlock", "target": {"level": "user", "id": "u-two"},
               "affected": {"count": 1, "user_ids": ["u-two"]}, "effects": [], "expected": {"is_active": False},
               "refusal": None, "has_pin": True}
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("users", "user:u-two");
      await adminAction("unlock"); const shown = modal(); await adminApply();
      out({ shown, apply: calls.find((c) => c[1].endsWith("/apply")), lists: calls.filter((c) => c[1] === "/api/admin/users").length });""",
               routes={"POST /api/admin/user%3Au-two/actions/unlock/preview": {"status": 200, "data": preview},
                       "POST /api/admin/user%3Au-two/actions/unlock/apply": {"status": 200, "data": {"applied": True}}})
    assert res["shown"]["title"] == "Unlock the user"
    assert "the PIN and the duress code stay" in res["shown"]["body"] and "1 user: Sample User" in res["shown"]["body"]
    assert res["apply"] == ["POST", "/api/admin/user%3Au-two/actions/unlock/apply", {"expected": {"is_active": False}}]
    assert res["lists"] == 2          # the entry, and the refresh after the unlock (the status changed)


@_node
def test_a_refused_action_preview_cannot_be_applied(tmp_path):
    preview = {"action": "lock", "target": {"level": "user", "id": "u-owner"}, "affected": {"count": 1, "user_ids": []},
               "effects": [], "expected": {}, "refusal": "owner_lock_refused"}
    res = _run(tmp_path, """await loadAdminEntry(); _adminTarget = "user:u-owner"; await adminAction("lock");
      const shown = modal(); await adminApply();
      out({ shown, applied: calls.some((c) => c[1].endsWith("/apply")) });""",
               routes={"POST /api/admin/user%3Au-owner/actions/lock/preview": {
                   "status": 400, "data": {"error": "owner_lock_refused", "preview": preview}}})
    assert "You cannot lock yourself." in res["shown"]["body"] and " disabled" in res["shown"]["footer"]
    assert res["applied"] is False


@_node
def test_leaving_a_card_with_pending_changes_asks_and_a_no_keeps_the_place(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("users", "user:u-two");
      adminToggle({ dataset: { ref: "external_tasks_enabled" }, checked: true });
      globalThis.confirm = () => false; const moved = await adminOpenTarget("");
      out({ moved, target: _adminTarget, pending: Object.keys(_adminPending) });""")
    assert res == {"moved": False, "target": "user:u-two", "pending": ["external_tasks_enabled"]}


@_node
def test_the_system_card_shows_the_provider_catalogue_read_only(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("system", "system"); out(view());""")
    ref = res[res.index("Reference · changed in code"):]
    assert "Model catalogue" in ref and "Allowed providers per agent" in ref
    # a table per block with the providers' names, tiers in order (owner decision, admin fix batch)
    assert re.search(r'<th scope="row">Claude</th><td class="c-mono">model-a-small</td><td class="c-mono">—</td>'
                     r'<td class="c-mono">model-a-large</td>', ref)
    smart = ref[ref.index(">smart<"):ref.index("</tr>", ref.index(">smart<"))]
    assert re.findall(r'<td class="c-table-(yes|no)"', smart) == ["yes", "no", "yes"]          # Claude, Gemini, OpenAI
    assert "<input" not in ref                                       # nothing there is editable


@_node
def test_a_refused_preview_shows_its_lines_and_cannot_be_applied(tmp_path):
    line = {**_PREVIEW["changes"][0], "invalid": "bad_value", "requires_proof": False}
    refused = {**_PREVIEW, "changes": [line], "refusal": "invalid"}
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("users", "user:u-two");
      adminToggle({ dataset: { ref: "external_tasks_enabled" }, checked: true });
      await adminReview("settings"); out(modal());""",
               routes={"POST /api/admin/user%3Au-two/preview": {"status": 400, "data": {"error": "invalid", "preview": refused}}})
    assert "External task queue" in res["body"] and "Not a valid value." in res["body"]
    assert "A change is not valid, so nothing was written." in res["body"] and " disabled" in res["footer"]


@_node
def test_a_409_that_is_not_stale_says_what_it_is_and_does_not_review_again(tmp_path):
    preview = {"action": "lock", "target": {"level": "user", "id": "u-two"}, "affected": {"count": 1, "user_ids": ["u-two"]},
               "effects": [], "expected": {"is_active": True, "inactive_reason": None}, "refusal": None}
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("users", "user:u-two");
      await adminAction("lock"); await adminApply();
      out({ previews: calls.filter((c) => c[1].endsWith("/preview")).length, modal: modal() });""",
               routes={"POST /api/admin/user%3Au-two/actions/lock/preview": {"status": 200, "data": preview},
                       "POST /api/admin/user%3Au-two/actions/lock/apply": {
                           "status": 409, "data": {"error": "already_locked", "preview": {**preview, "refusal": "already_locked"}}}})
    assert res["previews"] == 1
    assert "The user is already locked." in res["modal"]["body"]


@_node
def test_a_language_switch_redraws_the_open_view_and_the_entry(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("users", "user:u-two");
      _currentLang = "uk"; renderAdminLanguage();
      out({ html: view(), entry: nodes["admin-entry-value"].textContent });""")
    assert "Діє значення з акаунта" in res["html"] and "Користувач" in res["html"]
    assert res["entry"] == "2 користувачі · 1 акаунт"


def test_the_shell_redraws_the_admin_view_on_a_language_change():
    block = _SHELL_JS[_SHELL_JS.index("if (changed && active && active.id === \"section-settings\")"):]
    assert "renderAdminLanguage();" in block[:block.index("}")]


# ------------------------------------------------------------------------------------------------ the owner's fix batch

# A browser history for the node harness: entries with state and address, push / replace / back, and the popstate
# listener the page registers (fired asynchronously, as a browser does).
_HISTORY_JS = r"""
const H = { entries: [{ state: null, url: "/cabinet?tab=settings" }], i: 0, backs: 0 };
let popHandler = null;
const setUrl = (url) => { window.location.search = url.slice(url.indexOf("?")); };
window.addEventListener = (type, fn) => { if (type === "popstate") popHandler = fn; };
history.replaceState = (state, title, url) => { H.entries[H.i] = { state, url }; history.state = state; setUrl(url); addresses.push(url); };
history.pushState = (state, title, url) => { H.entries = H.entries.slice(0, H.i + 1); H.entries.push({ state, url }); H.i += 1;
  history.state = state; setUrl(url); };
history.back = () => { H.backs += 1; if (H.i === 0) return; H.i -= 1; const e = H.entries[H.i]; history.state = e.state; setUrl(e.url);
  setTimeout(() => popHandler && popHandler({ state: e.state }), 0); };
const tick = () => new Promise((r) => setTimeout(r, 30));
globalThis.resolveSection = (name) => (["home", "memory", "drives", "reminders", "settings"].includes(name) ? name
  : name === "admin" ? "settings" : "home");
globalThis.navigate = (name) => { calls.push(["navigate", name]); _activeSection = resolveSection(name); };
const backLabel = () => (view().match(/onclick="adminBack\(\)">‹ ([^<]*)</) || [])[1];
const where = () => ({ target: _adminTarget, tab: _adminTab, open: !nodes["admin-view"].classList.contains("hidden"),
  url: H.entries[H.i].url, label: backLabel() });
"""


@_node
def test_a_card_opened_from_a_card_goes_back_to_that_card_and_on_to_settings(tmp_path):
    res = _run(tmp_path, _HISTORY_JS + """await loadAdminEntry();
      await openAdmin("users", ""); const list = where();
      await adminOpenUser("u-two"); const user = where();
      await adminOpenAccount("acc-1"); const account = where();
      await adminBack(); await tick(); const back1 = where();
      await adminBack(); await tick(); const back2 = where();
      await adminBack(); await tick(); const back3 = where();
      out({ list, user, account, back1, back2, back3, backs: H.backs });""")
    assert res["list"]["label"] == "Settings" and res["list"]["url"] == "/cabinet?tab=admin&view=users"
    assert res["user"]["label"] == "Users"
    assert res["account"]["label"] == "Sample User"
    assert res["account"]["url"] == "/cabinet?tab=admin&view=accounts&id=acc-1"
    assert res["back1"]["target"] == "user:u-two" and res["back1"]["label"] == "Users"
    assert res["back1"]["url"] == "/cabinet?tab=admin&view=users&id=u-two"
    assert res["back2"]["target"] == "" and res["back2"]["tab"] == "users" and res["back2"]["label"] == "Settings"
    assert res["back3"]["open"] is False and res["back3"]["url"] == "/cabinet?tab=settings"
    assert res["backs"] == 3                                          # the in-page back is the browser's back


@_node
def test_a_direct_link_goes_one_level_up_in_place(tmp_path):
    res = _run(tmp_path, _HISTORY_JS + """H.entries[0].url = "/cabinet?tab=admin&view=accounts&id=acc-1";
      await loadAdminEntry(); const card = where();
      await adminBack(); const list = where();
      await adminBack(); const settings = where();
      out({ card, list, settings, backs: H.backs, entries: H.entries.length });""",
               entry="tab=admin&view=accounts&id=acc-1",
               routes={"GET /api/admin/account%3Aacc-1/view": {"status": 200, "data": {
                   "target": {}, "rows": [], "read_only": {"members": {}, "usage": {}}, "refusal": None}}})
    assert res["card"]["label"] == "Accounts" and res["card"]["target"] == "account:acc-1"
    assert res["list"]["target"] == "" and res["list"]["tab"] == "accounts" and res["list"]["label"] == "Settings"
    assert res["list"]["url"] == "/cabinet?tab=admin&view=accounts"
    assert res["settings"]["open"] is False and res["settings"]["url"] == "/cabinet?tab=settings"
    assert res["backs"] == 0 and res["entries"] == 1                  # nothing pushed, nothing left behind


@_node
def test_the_browser_back_and_a_tab_switch_are_history_steps(tmp_path):
    res = _run(tmp_path, _HISTORY_JS + """await loadAdminEntry();
      await openAdmin("users", ""); await adminSelectTab("system"); await adminSelectTab("accounts");
      const pushed = H.entries.map((e) => e.state && e.state.admin && [e.state.admin.tab, e.state.admin.target]);
      history.back(); await tick(); const first = where();
      history.back(); await tick(); const second = where();
      history.back(); await tick(); const third = where();
      out({ pushed, first, second, third });""")
    assert res["pushed"] == [None, ["users", ""], ["system", "system"], ["accounts", ""]]
    assert res["first"]["tab"] == "system" and res["first"]["target"] == "system" and res["first"]["label"] == "Users"
    assert res["second"]["tab"] == "users" and res["second"]["label"] == "Settings"
    assert res["third"]["open"] is False


@_node
def test_the_browser_back_asks_before_dropping_pending_changes_and_a_no_keeps_the_card(tmp_path):
    res = _run(tmp_path, _HISTORY_JS + """await loadAdminEntry();
      await openAdmin("users", ""); await adminOpenUser("u-two");
      adminToggle({ dataset: { ref: "external_tasks_enabled" }, checked: true });
      let asked = 0; globalThis.confirm = () => { asked += 1; return false; };
      history.back(); await tick();
      const kept = { ...where(), pending: Object.keys(_adminPending), asked };
      globalThis.confirm = () => true;
      history.back(); await tick();
      out({ kept, left: { ...where(), pending: Object.keys(_adminPending) } });""")
    assert res["kept"]["target"] == "user:u-two" and res["kept"]["pending"] == ["external_tasks_enabled"]
    assert res["kept"]["asked"] == 1 and res["kept"]["url"] == "/cabinet?tab=admin&view=users&id=u-two"
    assert res["left"]["target"] == "" and res["left"]["pending"] == []


@_node
def test_a_popped_entry_of_another_section_opens_that_section(tmp_path):
    res = _run(tmp_path, _HISTORY_JS + """await loadAdminEntry();
      await openAdmin("users", "");
      H.entries[0] = { state: null, url: "/cabinet?tab=memory" };
      history.back(); await tick();
      out({ calls: calls.filter((c) => c[0] === "navigate"), open: where().open });""")
    assert res["calls"] == [["navigate", "memory"]]


_CATALOGUE = {"allowed_providers": {"smart": ["openai", "anthropic", "gemini"], "router": ["gemini"]},
              "models": {"openai": {"eco": "o-s", "performance": "o-l", "tier2": "o-r"},
                         "anthropic": {"ultra": "a-xl", "eco": "a-s", "balanced": "a-m", "tier1": "a-r"},
                         "grok": {"eco": "x-s"}, "gemini": {"balanced": "g-m"}}}


@_node
def test_the_model_catalogue_is_a_table_of_providers_by_tier_with_the_reserved_slots_apart(tmp_path):
    view = {**_SYSTEM_VIEW, "read_only": {"provider_catalogue": _CATALOGUE}}
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("system", "system"); out(view());""",
               routes={"GET /api/admin/system/view": {"status": 200, "data": view}})
    models = res[res.index("Model catalogue"):res.index("Allowed providers per agent")]
    table = models[models.index("<table"):models.index("</table>")]
    assert re.findall(r'<th scope="col">([^<]*)</th>', table) == ["Provider", "ECO", "BALANCED", "PERFORMANCE", "ULTRA"]
    assert re.findall(r'<th scope="row">([^<]*)</th>', table) == ["Claude", "Gemini", "Grok", "OpenAI"]
    claude = table[table.index(">Claude<"):table.index(">Gemini<")]
    assert re.findall(r'<td class="c-mono">([^<]*)</td>', claude) == ["a-s", "a-m", "—", "a-xl"]
    assert "tier" not in table
    reserved = models[models.index('<details class="c-details">'):]
    assert "Reserved slots" in reserved and "tier1: a-r" in reserved and "tier2: o-r" in reserved
    assert 'class="c-table-wrap"' in models                         # it scrolls inside its box


@_node
def test_the_allowed_providers_are_a_table_of_agents_with_marks(tmp_path):
    view = {**_SYSTEM_VIEW, "read_only": {"provider_catalogue": _CATALOGUE}}
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("system", "system"); out(view());""",
               routes={"GET /api/admin/system/view": {"status": 200, "data": view}})
    table = res[res.index("Allowed providers per agent"):]
    assert re.findall(r'<th scope="col">([^<]*)</th>', table) == ["Agent", "Claude", "Gemini", "OpenAI"]
    router = table[table.index(">router<"):table.index("</tr>", table.index(">router<"))]
    assert re.findall(r'<td class="c-table-(yes|no)"', router) == ["no", "yes", "no"]
    smart = table[table.index(">smart<"):table.index("</tr>", table.index(">smart<"))]
    assert re.findall(r'<td class="c-table-(yes|no)"', smart) == ["yes", "yes", "yes"]


@_node
def test_an_inherited_row_says_where_it_comes_from_and_that_the_switch_sets_it_here(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("system", "system"); const system = view();
      await openAdmin("users", "user:u-two"); out({ system, user: view() });""")
    assert "Applies from the code: off. Switch it to set a system value." in res["system"]
    assert '<span class="c-src c-src-built_in">built-in</span>' in res["system"]          # the chip stays as it was
    assert "Applies from the account: off. Switch it to set one for this user." in res["user"]


@_node
def test_the_user_card_has_one_cache_reset_whose_review_names_agents_and_prompts(tmp_path):
    preview = {"action": "reset_user_cache", "target": {"level": "user", "id": "u-two"},
               "affected": {"count": 1, "user_ids": ["u-two"]}, "expected": {}, "refusal": None,
               "effects": [{"effect": "evict_agent_snapshot", "users": 1}, {"effect": "drop_user_prompts", "users": 1}]}
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("users", "user:u-two"); const card = view();
      await adminAction("reset_user_cache"); out({ card, modal: modal() });""",
               routes={"POST /api/admin/user%3Au-two/actions/reset_user_cache/preview": {"status": 200, "data": preview}})
    assert res["card"].count('data-action="reset_') == 1 and 'data-action="reset_user_cache"' in res["card"]
    assert res["modal"]["title"] == "Reset cache"
    body = res["modal"]["body"]
    assert "agents and assembled prompts" in body
    assert "the agents of 1 user are rebuilt on their next turn; the assembled prompts of 1 user are dropped" in body


def test_the_fix_batch_strings_exist_in_the_four_languages():
    keys = {"admin.applies_from", "admin.ref.reserved", "admin.ref.reserved_hint", "admin.ref.provider",
            "admin.ref.agent", "admin.ref.allowed", "admin.ref.not_allowed", "admin.u.reset_hint",
            "admin.s.reset_prompt_hint", "admin.action.reset_prompt_cache.what"}
    keys |= {f"admin.from.{s}" for s in ("built_in", "system", "account")}
    keys |= {f"admin.set_here.{level}" for level in ("system", "account", "user")}
    keys |= {f"admin.action.reset_user_cache.{part}" for part in ("title", "what", "revert")}
    keys |= {f"admin.effect.drop_user_prompts_{form}" for form in ("one", "other")}
    for key in sorted(keys):
        for lang in LANGS:
            assert _DICTS[lang].get(key), (lang, key)
    for form in ("few", "many"):
        assert _DICTS["uk"].get(f"admin.effect.drop_user_prompts_{form}")
    assert _DICTS["uk"]["admin.set_here.system"] == "Перемкни, щоб задати системне."
    assert "лише для цього процесу" not in _DICTS["uk"]["admin.s.reset_prompt_hint"]
    assert _DICTS["uk"]["admin.s.reset_prompt_hint"] == ("Скидає зібрані промпти всіх користувачів. "
                                                          "Потрібно після завантаження токенів.")
    for key in ("admin.set_here.user", "admin.applies_from", "admin.ref.reserved"):
        assert len({_DICTS[lang][key] for lang in LANGS}) == len(LANGS), key


def test_the_only_history_writes_of_the_area_carry_its_step_and_the_sections_keep_replacing():
    assert "history.pushState({ admin: step }" in _ADMIN_JS
    assert 'window.addEventListener("popstate", adminOnPop)' in _ADMIN_JS
    assert "pushState" not in _SHELL_JS and "history.replaceState(history.state" in _SHELL_JS


@_node
@pytest.mark.parametrize("lang", LANGS)
def test_no_rendered_hint_carries_a_doubled_full_stop(tmp_path, lang):
    user_view = {**_USER_VIEW, "rows": _USER_VIEW["rows"] + [
        _row("intent_access:create_doc", built_in=True, effective=True, source="built_in"),
        _row("intent_access:read_mail", system=False, effective=False, source="system")]}
    res = _run(tmp_path, f"""_currentLang = {json.dumps(lang)}; await loadAdminEntry();
      await openAdmin("system", "system"); const system = view();
      await openAdmin("users", "user:u-two"); adminToggleFamily("intent_access"); const user = view();
      out([system, user]);""", routes={"GET /api/admin/user%3Au-two/view": {"status": 200, "data": user_view}})
    hints = [h for page in res for h in re.findall(r'<span class="c-row-sub">([^<]*)</span>', page)]
    applies = [h for h in hints if _DICTS[lang]["admin.applies_from"].split("{")[0] in h]
    assert len(applies) >= 4, applies                                 # on and off values, system and user cards
    assert [h for h in hints if ".." in h] == []


# ------------------------------------------------------------------------------------------------ S3: memory & context

_ALL = ["system", "account", "user"]


def _num(key, levels=_ALL, **levels_values):
    values = {"group": "admin.group.memory", "applies_when": "next_turn", "built_in": 30, "effective": 30,
              "source": "built_in", **levels_values}
    base = _row(key, **values)
    return {**base, "value_kind": "integer", "minimum": 1, "levels": levels}


_MEMORY_ROWS = [
    _num("semantic_search_limit"),
    _num("history_recent_full_turns", built_in=2, system=3, effective=3, source="system"),
    _num("biographical_cache_limit", levels=["system", "account"], built_in=65, effective=65),
    _num("principles_cache_limit", levels=["system", "account"], built_in=20, effective=20),
]


def _memory_routes():
    user = {**_USER_VIEW, "rows": _USER_VIEW["rows"] + _MEMORY_ROWS}
    system = {**_SYSTEM_VIEW, "rows": _SYSTEM_VIEW["rows"] + _MEMORY_ROWS}
    account = {"target": {}, "rows": _MEMORY_ROWS, "read_only": {"members": {}, "usage": {}}, "refusal": None}
    return {"GET /api/admin/user%3Au-two/view": {"status": 200, "data": user},
            "GET /api/admin/system/view": {"status": 200, "data": system},
            "GET /api/admin/account%3Aacc-1/view": {"status": 200, "data": account}}


def _group(html: str, label: str = "Memory &#38; context") -> str:
    start = html.index(f'<h2 class="c-glabel">{label}</h2>')
    nxt = html.find('<h2 class="c-glabel">', start + 10)
    return html[start:nxt if nxt > 0 else len(html)]


@_node
def test_a_number_row_shows_value_source_and_what_applies_and_opens_to_a_field(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("system", "system");
      adminToggleValue("semantic_search_limit"); out(view());""", routes=_memory_routes())
    group = _group(res)
    row = group[group.index("Facts per answer"):group.index("Recent turns in full")]
    assert "Applies from the code: 30. Change it to set a system value." in row
    assert '<span class="c-src c-src-built_in">built-in</span><span class="c-set-value c-inh">30</span>' in row
    assert re.search(r'<label for="admin-num-semantic_search_limit">Value \(a whole number, at least 1\)</label>', row)
    assert re.search(r'<input id="admin-num-semantic_search_limit" class="c-input c-input-num" type="number"'
                     r' inputmode="numeric" min="1" step="1"\s+value="30"', row)
    assert 'onclick="adminSetValue(this.dataset.ref)">Set</button>' in row
    recent = group[group.index("Recent turns in full"):]
    assert '<span class="c-src c-src-own">own</span>' in recent and "Without its own value: 2 · built-in" in recent


@_node
@pytest.mark.parametrize(("typed", "message"), [
    ("0", "The smallest value is 1."), ("-3", "Enter a whole number."), ("2.5", "Enter a whole number."),
    ("abc", "Enter a whole number."), ("", "Enter a whole number."), ("1e3", "Enter a whole number."),
])
def test_an_invalid_number_is_said_under_the_field_and_never_enters_the_set(tmp_path, typed, message):
    res = _run(tmp_path, f"""await loadAdminEntry(); await openAdmin("system", "system");
      adminToggleValue("semantic_search_limit");
      stub("admin-num-semantic_search_limit").value = {json.dumps(typed)};
      adminSetValue("semantic_search_limit");
      const err = stub("admin-num-semantic_search_limit-err");
      out({{ pending: _adminPending, error: err.textContent, shown: !err.classList.contains("hidden"), open: _adminOpenValue }});""",
               routes=_memory_routes())
    assert res == {"pending": {}, "error": message, "shown": True, "open": "semantic_search_limit"}


def _bounded_routes():
    depth = {**_num("memory_search_subject_confidence", built_in=80, effective=80), "minimum": 50, "maximum": 100}
    system = {**_SYSTEM_VIEW, "rows": _SYSTEM_VIEW["rows"] + _MEMORY_ROWS + [depth]}
    return {"GET /api/admin/system/view": {"status": 200, "data": system}}


@_node
@pytest.mark.parametrize(("typed", "message", "pending"), [
    ("101", "The largest value is 100.", {}), ("49", "The smallest value is 50.", {}),
    ("100", "", {"memory_search_subject_confidence": {"value": 100, "keep": False}}),
])
def test_a_bounded_number_shows_its_range_and_refuses_a_value_outside_it(tmp_path, typed, message, pending):
    res = _run(tmp_path, f"""await loadAdminEntry(); await openAdmin("system", "system");
      adminToggleValue("memory_search_subject_confidence");
      const html = view();
      stub("admin-num-memory_search_subject_confidence").value = {json.dumps(typed)};
      adminSetValue("memory_search_subject_confidence");
      const err = stub("admin-num-memory_search_subject_confidence-err");
      out({{ html, pending: _adminPending, error: err.textContent }});""", routes=_bounded_routes())
    assert "Value (a whole number from 50 to 100)" in res["html"]
    assert re.search(r'<input id="admin-num-memory_search_subject_confidence" class="c-input c-input-num" type="number"'
                     r' inputmode="numeric" min="50" max="100" step="1"', res["html"])
    assert (res["pending"], res["error"]) == (pending, message)


@_node
def test_set_enters_the_pending_set_and_reset_or_the_stored_value_takes_it_out(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("system", "system");
      stub("admin-num-semantic_search_limit").value = " 40 "; adminSetValue("semantic_search_limit");
      const set = { pending: JSON.parse(JSON.stringify(_adminPending)), html: view() };
      stub("admin-num-history_recent_full_turns").value = "3"; adminSetValue("history_recent_full_turns");
      const same = Object.keys(_adminPending);
      adminReset("history_recent_full_turns"); const reset = _adminPending["history_recent_full_turns"];
      stub("admin-num-history_recent_full_turns").value = "3"; adminSetValue("history_recent_full_turns");
      out({ set, same, reset, back: Object.keys(_adminPending) });""", routes=_memory_routes())
    assert res["set"]["pending"] == {"semantic_search_limit": {"value": 40, "keep": False}}
    row = _group(res["set"]["html"])
    row = row[row.index("Facts per answer"):row.index("Recent turns in full")]
    assert "c-set-pending" in res["set"]["html"] and '<span class="c-src c-src-changed">changed</span>' in row
    assert '<span class="c-set-value">40</span>' in row and "1 change not applied" in res["set"]["html"]
    assert res["same"] == ["semantic_search_limit"]          # typing the stored value again changes nothing
    assert res["reset"] == {"value": None, "keep": False}
    assert res["back"] == ["semantic_search_limit"]          # the stored value typed after a reset undoes the reset


@_node
def test_the_review_sends_the_typed_number(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("system", "system");
      stub("admin-num-semantic_search_limit").value = "45"; adminSetValue("semantic_search_limit");
      await adminReview("settings"); out(calls.find((c) => c[1].endsWith("/preview")));""",
               routes={**_memory_routes(), "POST /api/admin/system/preview": {"status": 200, "data": {"changes": [], "expected": {}}}})
    assert res == ["POST", "/api/admin/system/preview", {"changes": [{"ref": "semantic_search_limit", "value": 45}]}]


@_node
def test_the_biography_limits_are_offered_on_system_and_account_and_only_pointed_to_on_the_user_card(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry();
      await openAdmin("system", "system"); const system = view();
      await openAdmin("accounts", "account:acc-1"); const account = view();
      await openAdmin("users", "user:u-two"); const user = view();
      out({ system, account, user });""", routes=_memory_routes())
    for card in ("system", "account"):
        group = _group(res[card])
        assert "Biography: facts" in group and "Biography: principles" in group and "Facts per answer" in group, card
    user = _group(res["user"])
    assert "Facts per answer" in user and "Recent turns in full" in user
    assert "Biography: facts" not in user and "admin-num-biographical_cache_limit" not in user
    pointer = user[user.index(">Biography<") - 400:]
    assert 'data-id="acc-1" onclick="adminOpenAccount(this.dataset.id)"' in pointer
    assert "An account setting: change it on the account card." in pointer and "65 facts · 20 principles" in pointer
    assert "Change it to set one for this user." in user


@_node
def test_a_user_card_without_a_memory_row_of_its_own_still_points_to_the_account(tmp_path):
    user = {**_USER_VIEW, "rows": _USER_VIEW["rows"] + _MEMORY_ROWS[2:]}
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("users", "user:u-two"); out(view());""",
               routes={"GET /api/admin/user%3Au-two/view": {"status": 200, "data": user}})
    group = _group(res)
    assert ">Biography<" in group and "Biography: facts" not in group


_S3_KEYS = ["semantic_search_limit", "history_recent_full_turns", "consolidation_threshold", "consolidation_batch_size",
            "fact_review_interval_days", "biographical_cache_limit", "principles_cache_limit"]


def test_the_memory_strings_exist_in_the_four_languages():
    keys = {f"admin.{key}.{part}" for key in _S3_KEYS for part in ("title", "hint")}
    keys |= {"admin.group.memory", "admin.bio.title", "admin.bio.hint", "admin.bio.value", "admin.num.label",
             "admin.num.set", "admin.num.not_integer", "admin.num.below_min"}
    keys |= {f"admin.set_here_value.{level}" for level in _ALL}
    for key in sorted(keys):
        for lang in LANGS:
            assert _DICTS[lang].get(key), (lang, key)
    assert _DICTS["uk"]["admin.set_here_value.system"] == "Зміни, щоб задати системне."
    for key in ("admin.num.below_min", "admin.num.label"):
        for lang in LANGS:
            assert "{min}" in _DICTS[lang][key], (lang, key)


# ------------------------------------------------------------------------------------------------ S4: the models tables

def _mrow(key, member, built_in, **levels):
    row = _row(f"{key}:{member}", group="admin.group.models", applies_when="next_turn", built_in=built_in,
               effective=built_in, source="built_in")
    row.update({"title_key": f"admin.{key}.title", "hint_key": f"admin.{key}.hint", "value_kind": "choice",
                "minimum": None, "levels": _ALL})
    row.update(levels)
    return row


def _agent(agent, tier="eco", provider="gemini", allowed=("gemini",), catalogue=("g-small", "g-large"),
           effective_model="g-small", thinking=True, model=True, **extra):
    return {"agent_type": agent, "tier": _mrow("agent_tiers", agent, tier), "provider": _mrow("agent_providers", agent, provider),
            "thinking": _mrow("agent_thinking", agent, None) if thinking else None,
            "model": _mrow("model_overrides", agent, None) if model else None,
            "allowed_providers": list(allowed), "effective_tier": tier, "effective_provider": provider,
            "provider_not_allowed": False, "catalogue": list(catalogue), "effective_model": effective_model,
            "code_pin": None, "pin_outside_catalogue": False, **extra}


def _models_view(level):
    smart = _agent("smart", tier="performance", provider="anthropic", allowed=("anthropic", "openai"),
                   catalogue=("c-medium", "c-large"), effective_model="c-large")
    if level == "user":
        smart["provider"].update({"user": "openai", "effective": "openai", "source": "user"})
        smart["effective_provider"] = "openai"
        smart["model"].update({"user": "model-z", "effective": "model-z", "source": "user"})
        smart.update({"catalogue": ["o-small", "o-large"], "effective_model": "model-z", "pin_outside_catalogue": True})
    else:
        smart["tier"].update({"system": "ultra", "effective": "ultra", "source": "system"})
        smart["effective_tier"] = "ultra"
    reader = _agent("drive_reader", provider="gemini", allowed=("gemini",), provider_not_allowed=True)
    reader["provider"].update({"system": "grok", "effective": "grok", "source": "system"})
    agents = [_agent("zeta_agent"), reader, _agent("router", thinking=False), smart]
    complexity = [{"complexity": c, "tier": _mrow("complexity_tier", c, tier),
                   "thinking": _mrow("complexity_thinking", c, None), "provider": _mrow("complexity_provider", c, None)}
                  for c, tier in (("small_talk", "eco"), ("deep_reasoning", "performance"))]
    base = _USER_VIEW if level == "user" else _SYSTEM_VIEW
    return {**base, "models": agents, "complexity": complexity}


def _models_routes():
    return {"GET /api/admin/user%3Au-two/view": {"status": 200, "data": _models_view("user")},
            "GET /api/admin/system/view": {"status": 200, "data": _models_view("system")}}


def _models_group(html):
    return _group(html, "Models")


@_node
def test_the_system_card_shows_one_table_per_area_with_inherited_and_own_cells(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("system", "system"); out(view());""",
               routes=_models_routes())
    group = _models_group(res)
    areas = re.findall(r'<div class="c-row c-set c-models-area"><div class="c-set-main"><span class="c-set-title">([^<]*)</span>', group)
    assert areas == ["Dialogue", "Drive", "Other"]
    assert re.findall(r'<th scope="col">([^<]*)</th>', group)[:5] == ["Agent", "Tier", "Provider", "Thinking", "Model"]
    dialogue = group[group.index(">Dialogue<"):group.index(">Drive<")]
    assert dialogue.index(">router<") < dialogue.index(">smart<")                      # the area's own order
    smart = dialogue[dialogue.index('data-agent="smart"'):dialogue.index("</tr>", dialogue.index('data-agent="smart"'))]
    tier, provider = re.findall(r"<td[^>]*>.*?</td>", smart, re.S)[:2]
    assert "ULTRA" in tier and 'c-src c-src-own">own<' in tier and 'onclick="event.stopPropagation(); adminReset(this.dataset.ref)"' in tier
    assert provider.startswith('<td class="c-inh">') and "Claude" in provider and "c-src-built_in" in provider
    assert "by tier — c-large" in smart
    reader = group[group.index('data-agent="drive_reader"'):]
    reader = reader[:reader.index("</tr>")]
    assert "Gemini" in reader and ">!</span>" in reader                 # the provider it runs on, marked to look at


@_node
def test_the_user_card_lists_its_own_agents_first_and_the_rest_behind_one_row(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("users", "user:u-two"); const short = view();
      adminShowAllModels(true); out({ short, all: view() });""", routes=_models_routes())
    short = _models_group(res["short"])
    assert 'data-agent="smart"' in short and 'data-agent="router"' not in short
    assert "3 more agents, all inherited" in short and 'onclick="adminShowAllModels(true)"' in short
    full = _models_group(res["all"])
    assert all(f'data-agent="{a}"' in full for a in ("smart", "router", "drive_reader", "zeta_agent"))
    assert "Show only the agents with own values" in full


@_node
def test_opening_an_agent_shows_its_fields_with_only_its_providers_and_the_pin_warning(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("users", "user:u-two");
      adminToggleAgent("smart"); out(view());""", routes=_models_routes())
    edit = res[res.index('<div class="c-models-edit"'):]
    assert "The model pin model-z is not in the catalogue of OpenAI" in edit
    tier = edit[edit.index('id="admin-choice-agent_tiers:smart"'):edit.index("</select>")]
    assert re.findall(r'<option value="([^"]*)"', tier) == ["", "eco", "balanced", "performance", "ultra", "tier1", "tier2", "tier3"]
    assert '<optgroup label="Reserved slots">' in tier and "Inherit — PERFORMANCE · built-in" in tier
    provider = edit[edit.index('aria-label="Provider"'):]
    provider = provider[:provider.index("</div>")]
    assert re.findall(r'data-value="([^"]*)"', provider) == ["", "anthropic", "openai"]   # segmented: inherit + allowed
    assert 'aria-pressed="true" data-ref="agent_providers:smart" data-value="openai"' in provider
    model = edit[edit.index('id="admin-choice-model_overrides:smart"'):]
    model = model[:model.index("</select>")]
    assert re.findall(r'<option value="([^"]*)"', model) == ["", "o-small", "o-large", "model-z"]
    assert "by tier — model-z" in model and "model-z (not in the catalogue)" in model
    assert 'value="model-z" selected' in model


@_node
def test_a_provider_outside_the_agents_set_is_a_warning_and_never_offered(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("system", "system");
      adminToggleAgent("drive_reader"); out(view());""", routes=_models_routes())
    edit = res[res.index('<div class="c-models-edit"'):]
    assert "The stored provider Grok is not one drive_reader may run on, so it runs on Gemini." in edit
    provider = edit[edit.index('aria-label="Provider"'):]
    provider = provider[:provider.index("</div>")]
    assert re.findall(r'data-value="([^"]*)"', provider) == ["", "gemini"]


@_node
def test_a_choice_enters_the_pending_set_and_the_review_sends_it(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("system", "system");
      adminChoose("agent_tiers:router", "balanced"); adminChoose("agent_thinking:router", "");
      const staged = JSON.parse(JSON.stringify(_adminPending));
      adminChoose("agent_tiers:smart", "ultra");                   // the stored value: no change
      adminChoose("agent_tiers:smart", "");                         // inherit: removes the system value
      const html = view();
      await adminReview("settings");
      out({ staged, pending: _adminPending, html, post: calls.find((c) => c[1].endsWith("/preview")) });""",
               routes={**_models_routes(), "POST /api/admin/system/preview": {"status": 200, "data": {"changes": [], "expected": {}}}})
    assert res["staged"] == {"agent_tiers:router": {"value": "balanced", "keep": False}}
    assert res["pending"] == {"agent_tiers:router": {"value": "balanced", "keep": False},
                              "agent_tiers:smart": {"value": None, "keep": False}}
    router = res["html"][res["html"].index('data-agent="router"'):]
    assert 'class="c-cell-pending"' in router[:router.index("</tr>")] and "BALANCED" in router[:router.index("</tr>")]
    assert res["post"] == ["POST", "/api/admin/system/preview", {"changes": [
        {"ref": "agent_tiers:router", "value": "balanced"}, {"ref": "agent_tiers:smart", "value": None}]}]


@_node
def test_smart_by_complexity_is_its_own_table_with_smarts_providers(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("system", "system");
      adminToggleAgent("cx:deep_reasoning"); out(view());""", routes=_models_routes())
    group = _group(res, "Smart by complexity")
    assert re.findall(r'<th scope="col">([^<]*)</th>', group) == ["Request kind", "Tier", "Thinking", "Provider"]
    assert group.index("Small talk") < group.index("Deep reasoning") and "as Smart" in group
    provider = group[group.index('aria-label="Provider"'):]
    provider = provider[:provider.index("</div>")]
    assert re.findall(r'data-value="([^"]*)"', provider) == ["", "anthropic", "openai"]


def test_the_choices_mirror_the_registry_and_the_models_strings_exist_in_four_languages():
    from src.domain.setting_registry import THINKING_EFFORTS, TIER_VALUES
    tiers = json.loads(re.search(r"const ADMIN_TIER_CHOICES = (\[[^\]]*\]);", _ADMIN_JS).group(1))
    thinking = json.loads(re.search(r"const ADMIN_THINKING_CHOICES = (\[[^\]]*\]);", _ADMIN_JS).group(1))
    assert tiers == list(TIER_VALUES) and thinking == list(THINKING_EFFORTS)
    keys = {f"admin.models.{k}" for k in ("agent", "tier", "provider", "thinking", "model", "complexity", "model_of",
                                          "by_tier", "inherit", "as_smart", "by_complexity", "by_complexity_hint",
                                          "show_own", "close", "warn", "not_allowed", "pin_outside", "outside_option",
                                          "more_one", "more_other")}
    keys |= {f"admin.area.{a}" for a in ("dialogue", "memory", "mail", "drive", "search", "documents", "media", "voice", "other")}
    keys |= {f"admin.cx.{c}" for c in ("small_talk", "info_search", "simple_analytics", "deep_reasoning")}
    keys.add("admin.group.models")
    for key in sorted(keys):
        for lang in LANGS:
            assert _DICTS[lang].get(key), (lang, key)
    for form in ("few", "many"):
        assert _DICTS["uk"].get(f"admin.models.more_{form}")


# ------------------------------------------------------------------------------------------------ S5: voice & limits

_AREAS = ["biography", "family", "food", "sport", "work"]
_OLD_LIST = ["biographical", "preference"]
_DEFAULT_AREAS = ["biography", "food", "sport"]


def _vrow(key, kind, levels=_ALL, **values):
    base = _row(key, group="admin.group.voice_limits", applies_when="next_call", **values)
    return {**base, "value_kind": kind, "minimum": {"integer": 1, "decimal": 0.01}.get(kind), "levels": levels}


def _voice_view(level):
    rows = [
        _vrow("voice_provider", "choice", built_in="xai", effective="xai"),
        _vrow("voice_fact_domains", "choices", built_in=_DEFAULT_AREAS, effective=_DEFAULT_AREAS),
        _vrow("max_video_duration_s", "integer", built_in=10, effective=10),
        _vrow("daily_cost_limit", "decimal", levels=["system", "account"], built_in=5.0, effective=5.0),
    ]
    reads = {"built_in": _DEFAULT_AREAS, "effective": _DEFAULT_AREAS}
    if level == "user":
        rows[0].update(system="openai", effective="openai", source="system")
        rows[1].update(user=_OLD_LIST, source="user")
        reads["user"] = _DEFAULT_AREAS
    if level == "account":
        rows[3].update(account=12.5, effective=12.5, source="account")
    labels = {k: {"en": k.replace("_", " ").title(), "fr": f"fr-{k}", "uk": f"uk-{k}", "es": f"es-{k}"} for k in _AREAS}
    options = {"voice_provider": {"allowed": ["xai", "openai"], "labels": {}, "reads_as": {}},
               "voice_fact_domains": {"allowed": _AREAS, "labels": labels, "reads_as": reads}}
    base = {"user": _USER_VIEW, "system": _SYSTEM_VIEW}.get(
        level, {"target": {}, "rows": [], "read_only": {"members": {}, "usage": {}}, "refusal": None})
    return {**base, "rows": base["rows"] + rows, "options": options}


def _voice_routes(**extra):
    return {"GET /api/admin/user%3Au-two/view": {"status": 200, "data": _voice_view("user")},
            "GET /api/admin/system/view": {"status": 200, "data": _voice_view("system")},
            "GET /api/admin/account%3Aacc-1/view": {"status": 200, "data": _voice_view("account")}, **extra}


def _voice_group(html):
    return _group(html, "Voice &#38; limits")


@_node
def test_the_voice_group_offers_the_provider_as_a_segmented_choice_and_the_cost_alert_only_above_the_user(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry();
      await openAdmin("users", "user:u-two"); adminToggleValue("voice_provider"); const user = view();
      await openAdmin("system", "system"); const system = view();
      await openAdmin("accounts", "account:acc-1"); const account = view();
      out({ user, system, account });""", routes=_voice_routes())
    user = _voice_group(res["user"])
    provider = user[user.index("Voice provider"):user.index("Facts Lelik knows")]
    assert '<span class="c-src c-src-system">system</span><span class="c-set-value c-inh">OpenAI</span>' in provider
    seg = provider[provider.index('class="c-seg"'):]
    assert re.findall(r'data-value="([^"]*)"', seg[:seg.index("</div>")]) == ["", "xai", "openai"]
    assert "Daily cost alert" not in user and "Video length cap, seconds" in user
    for card in ("system", "account"):
        assert "Daily cost alert" in _voice_group(res[card]), card
    account = _voice_group(res["account"])
    cost = account[account.index("Daily cost alert"):]
    assert '<span class="c-src c-src-own">own</span><span class="c-set-value">$12.50</span>' in cost
    assert "Without its own value: $5.00 · built-in" in cost


@_node
@pytest.mark.parametrize(("typed", "stored"), [("7.5", 7.5), ("7,50", 7.5), (" 12 ", 12)])
def test_an_amount_is_typed_with_cents_and_the_review_sends_it(tmp_path, typed, stored):
    res = _run(tmp_path, f"""await loadAdminEntry(); await openAdmin("system", "system");
      adminToggleValue("daily_cost_limit"); const html = view();
      stub("admin-num-daily_cost_limit").value = {json.dumps(typed)}; adminSetValue("daily_cost_limit");
      await adminReview("settings"); out({{ html, post: calls.find((c) => c[1].endsWith("/preview")) }});""",
               routes=_voice_routes(**{"POST /api/admin/system/preview": {"status": 200, "data": {"changes": [], "expected": {}}}}))
    field = _voice_group(res["html"])
    assert "Amount in US dollars (at least $0.01)" in field and 'inputmode="decimal"' in field
    assert res["post"] == ["POST", "/api/admin/system/preview", {"changes": [{"ref": "daily_cost_limit", "value": stored}]}]


@_node
@pytest.mark.parametrize(("typed", "message"), [("0", "The smallest amount is $0.01."), ("0.001", "Enter an amount, such as 5 or 7.50."),
                                                ("-2", "Enter an amount, such as 5 or 7.50."), ("abc", "Enter an amount, such as 5 or 7.50.")])
def test_an_invalid_amount_is_said_under_the_field(tmp_path, typed, message):
    res = _run(tmp_path, f"""await loadAdminEntry(); await openAdmin("system", "system");
      stub("admin-num-daily_cost_limit").value = {json.dumps(typed)}; adminSetValue("daily_cost_limit");
      out({{ pending: _adminPending, error: stub("admin-num-daily_cost_limit-err").textContent }});""", routes=_voice_routes())
    assert res == {"pending": {}, "error": message}


@_node
def test_the_life_areas_are_pills_marked_as_lelik_reads_them_and_a_toggle_stages_the_list_in_registry_order(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("users", "user:u-two");
      adminToggleValue("voice_fact_domains"); const html = view();
      adminToggleChoice("voice_fact_domains", "work"); const added = JSON.parse(JSON.stringify(_adminPending));
      adminToggleChoice("voice_fact_domains", "biography"); const both = JSON.parse(JSON.stringify(_adminPending));
      _adminPending = {}; adminReset("voice_fact_domains"); const reset = view();
      out({ html, added, both, reset });""", routes=_voice_routes())
    group = _voice_group(res["html"])
    marks = re.findall(r'class="c-pill" aria-pressed="(true|false)" data-ref="voice_fact_domains" data-value="([a-z_]+)"', group)
    assert marks == [("true", "biography"), ("false", "family"), ("true", "food"), ("true", "sport"), ("false", "work")]
    assert "Stored in an older form: biographical, preference. Lelik reads it as the areas marked." in group
    assert ">3 areas</span>" in group and '<span class="c-src c-src-own">own</span>' in group
    assert res["added"] == {"voice_fact_domains": {"value": ["biography", "food", "sport", "work"], "keep": False}}
    assert res["both"] == {"voice_fact_domains": {"value": ["food", "sport", "work"], "keep": False}}
    reset = _voice_group(res["reset"])
    assert re.findall(r'class="c-pill" aria-pressed="true"[^>]*data-value="([a-z_]+)"', reset) == _DEFAULT_AREAS
    assert "c-set-pending" in reset and "older form" not in reset


@_node
def test_the_review_names_the_areas_and_the_provider(tmp_path):
    preview = {"target": {"level": "user", "id": "u-two"}, "changes": [{
        **_PREVIEW["changes"][0], "ref": "voice_fact_domains", "title_key": "admin.voice_fact_domains.title",
        "hint_key": "admin.voice_fact_domains.hint", "old": _OLD_LIST, "new": ["food", "work"], "source_old": "user",
        "source_new": "user", "applies_when": "next_call", "requires_proof": False}, {
        **_PREVIEW["changes"][0], "ref": "voice_provider", "title_key": "admin.voice_provider.title",
        "hint_key": "admin.voice_provider.hint", "old": "openai", "new": "xai", "source_old": "system",
        "source_new": "user", "applies_when": "next_call", "requires_proof": False}],
        "expected": {}, "refusal": None}
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("users", "user:u-two");
      adminToggleChoice("voice_fact_domains", "work"); await adminReview("settings"); out(modal().body);""",
               routes=_voice_routes(**{"POST /api/admin/user%3Au-two/preview": {"status": 200, "data": preview}}))
    assert "Food, Work" in res and "From the next call" in res
    assert re.search(r"OpenAI <span[^>]*>system</span> → Grok", res)


def test_the_voice_and_limits_strings_exist_in_the_four_languages():
    keys = {f"admin.{key}.{part}" for key in ("voice_provider", "voice_fact_domains", "max_video_duration_s",
                                              "daily_cost_limit") for part in ("title", "hint")}
    keys |= {"admin.group.voice_limits", "admin.applies.next_usage_increment", "admin.num.label_amount",
             "admin.num.not_amount", "admin.num.below_min_amount", "admin.choices.count_one", "admin.choices.count_other",
             "admin.choices.label", "admin.choices.legacy"}
    for key in sorted(keys):
        for lang in LANGS:
            assert _DICTS[lang].get(key), (lang, key)
    for form in ("few", "many"):
        assert _DICTS["uk"].get(f"admin.choices.count_{form}")
    assert len({_DICTS[lang]["admin.daily_cost_limit.hint"] for lang in LANGS}) == len(LANGS)


# ------------------------------------------------------------------------------------------------ the owner inbox rows

def _inbox_row(ref, **fields):
    return _row(ref, group="admin.group.inbox", applies_when="next_scheduled_run", **fields)


_INBOX_VIEW = {"target": {"level": "user", "id": "u-two"}, "rows": [
    _inbox_row("inbox_schedule:bank_transaction", value_kind="choice", built_in="daily", effective="daily"),
    _inbox_row("inbox_run_times:bank_transaction", value_kind="time_list", built_in=["08:30", "20:00"],
               effective=["08:30", "20:00"]),
    _inbox_row("inbox_expire_days:bank_transaction", value_kind="integer", minimum=7, maximum=365, built_in=90,
               effective=90),
    _inbox_row("inbox_quiet_hours", value_kind="time_range", built_in="23:00-08:00", effective="23:00-08:00"),
], "options": {"inbox_schedule:bank_transaction": {
    "allowed": ["immediate", "daily", "interval", "on_demand"], "labels": {}, "reads_as": {}}},
    "read_only": {"is_active": True, "inactive_reason": None, "account_id": "acc-1", "user_decided": {}}, "refusal": None}
# Each user sets his own boxes' schedules in Settings → Inbox (owner, 2026-12-17): the inbox group is drawn on the
# system card only, so its rows are read there.
_INBOX_SYSTEM_VIEW = {**_INBOX_VIEW, "target": {"level": "system", "id": None}}
_INBOX_SYSTEM_ROUTES = {"GET /api/admin/system/view": {"status": 200, "data": _INBOX_SYSTEM_VIEW}}


@_node
def test_the_system_card_shows_an_inbox_family_as_per_type_rows_with_a_time_list_and_the_quiet_hours_range(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("system", "system");
      adminToggleFamily("inbox_run_times"); adminToggleValue("inbox_run_times:bank_transaction");
      const list = view();
      adminToggleValue("inbox_quiet_hours");
      out({ list, range: view() });""", routes=_INBOX_SYSTEM_ROUTES)
    list_view, range_view = res["list"], res["range"]
    assert "Inbox" in list_view and "1 types · 0 own" in list_view
    assert '>bank_transaction<' in list_view and "08:30, 20:00" in list_view
    assert list_view.count('type="time"') == 2 and 'value="08:30"' in list_view and 'value="20:00"' in list_view
    assert 'onclick="adminTimeAdd(this.dataset.ref)"' in list_view and "Add a time" in list_view
    assert "Quiet hours" in range_view and "23:00-08:00" in range_view
    assert range_view.count('type="time"') == 2 and 'value="23:00"' in range_view and 'value="08:00"' in range_view


@_node
def test_a_family_row_of_a_choice_offers_its_four_schedules_by_name(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("system", "system");
      adminToggleFamily("inbox_schedule"); adminToggleValue("inbox_schedule:bank_transaction"); out(view());""",
               routes=_INBOX_SYSTEM_ROUTES)
    for name in ("At once", "Every day", "Every few days", "Only on request"):
        assert name in res


@_node
def test_a_time_list_edit_enters_the_pending_set_sorted_in_its_stored_form_and_a_bad_time_never_does(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("users", "user:u-two");
      adminToggleFamily("inbox_run_times"); const ref = "inbox_run_times:bank_transaction"; adminToggleValue(ref);
      adminTimeEdit({ dataset: { ref, index: "0" }, value: "21:15" });
      adminTimeEdit({ dataset: { ref, index: "1" }, value: "07:00" });
      adminTimeAdd(ref); adminTimeEdit({ dataset: { ref, index: "2" }, value: "07:00" });
      adminTimeSet(ref);
      const duplicate = { pending: JSON.parse(JSON.stringify(_adminPending)), error: nodes[`admin-time-${ref}-err`].textContent };
      adminTimeRemove(ref, 2); adminTimeAdd(ref); adminTimeEdit({ dataset: { ref, index: "2" }, value: "" });
      adminTimeSet(ref);
      const blank = { pending: JSON.parse(JSON.stringify(_adminPending)), error: nodes[`admin-time-${ref}-err`].textContent };
      adminTimeRemove(ref, 2); adminTimeSet(ref);
      out({ duplicate, blank, pending: _adminPending, open: _adminOpenValue });""",
               routes={"GET /api/admin/user%3Au-two/view": {"status": 200, "data": _INBOX_VIEW}})
    assert res["duplicate"] == {"pending": {}, "error": "A time can be listed only once."}
    assert res["blank"] == {"pending": {}, "error": "Fill in every time as hours and minutes."}
    assert res["pending"] == {"inbox_run_times:bank_transaction": {"value": ["07:00", "21:15"], "keep": False}}
    assert res["open"] == ""


_OWN_QUIET_VIEW = {**_INBOX_VIEW, "rows": [
    _inbox_row("inbox_quiet_hours", value_kind="time_range", built_in="23:00-08:00", user="22:30-08:00",
               effective="22:30-08:00", source="user")]}


@_node
def test_a_quiet_hours_edit_enters_the_pending_set_as_one_range(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("system", "system");
      adminToggleValue("inbox_quiet_hours");
      adminTimeEdit({ dataset: { ref: "inbox_quiet_hours", index: "0" }, value: "22:30" });
      adminTimeSet("inbox_quiet_hours");
      out({ staged: _adminPending, shown: view().includes("22:30-08:00") });""", routes=_INBOX_SYSTEM_ROUTES)
    assert res["staged"] == {"inbox_quiet_hours": {"value": "22:30-08:00", "keep": False}}
    assert res["shown"] is True


@_node
def test_typing_the_range_already_stored_at_the_level_is_no_change(tmp_path):
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("users", "user:u-two");
      adminToggleValue("inbox_quiet_hours");
      adminTimeEdit({ dataset: { ref: "inbox_quiet_hours", index: "0" }, value: "22:30" });
      adminTimeSet("inbox_quiet_hours");
      out(_adminPending);""",
               routes={"GET /api/admin/user%3Au-two/view": {"status": 200, "data": _OWN_QUIET_VIEW}})
    assert res == {}


@_node
def test_the_inbox_group_is_edited_at_the_system_level_only_and_a_user_card_shows_none_of_it(tmp_path):
    # Each user sets his own boxes' schedules in Settings → Inbox (owner, 2026-12-17): the administration keeps the
    # system defaults, and a user card drops the whole group while keeping the others.
    system_view = {**_INBOX_VIEW, "target": {"level": "system", "id": None}}
    user_view = {**_INBOX_VIEW, "rows": [*_USER_VIEW["rows"], *_INBOX_VIEW["rows"]]}
    res = _run(tmp_path, """await loadAdminEntry(); await openAdmin("users", "user:u-two"); const user = view();
      await openAdmin("system", "system"); out({ user, system: view() });""",
               routes={"GET /api/admin/user%3Au-two/view": {"status": 200, "data": user_view},
                       "GET /api/admin/system/view": {"status": 200, "data": system_view}})
    groups = lambda html: re.findall(r'<h2 class="c-glabel">([^<]*)</h2>', html)  # noqa: E731
    assert "Access" in groups(res["user"]) and "Inbox" not in groups(res["user"])
    assert "inbox_run_times" not in res["user"] and "Quiet hours" not in res["user"]
    assert "Inbox" in groups(res["system"])
    assert "inbox_run_times" in res["system"] and "Quiet hours" in res["system"]
