"""The Cabinet's connect links and connect toasts come from `GET /api/connectors` (MULTI_DRIVE_RFC §5.2, slice 1a):
the Gmail, drive and To Do cards build `/auth/connect/<kind>` (Reconnect of a stored credential:
`?credential=<id>`) from the connector of their integration, and the callback's `?connected=<kind>` /
`?connect_error=<status>&kind=<kind>` toasts are named by the connector's label (Gmail and Tasks keep their scope
texts, every integration its localised "connected" text). The static checks read the page; the behavioural ones run
the helpers under node when node is installed."""
import json
import re
import shutil
import subprocess

import pytest

from tests.unit.web.call_page_harness import session_prelude
from tests.unit.web.cabinet_source import cabinet_source

_HTML = cabinet_source()
CONNECTORS = [
    {"kind": "gmail", "integration": "mail", "label": "Gmail"},
    {"kind": "microsoft_todo", "integration": "tasks", "label": "Microsoft To Do"},
    {"kind": "microsoft_onedrive", "integration": "drive", "label": "OneDrive"},
]
# The callback's error toasts (and the "Integration" fallback name) come from LANG_DICT templates the connector's label
# fills in, so the t() stub serves their real English text: the toast then proves the key, the template and the name
# together. Every other key stays "T:<key>".
_ENGLISH_KEYS = ("toast.scope_mail", "toast.scope_tasks", "toast.scope_generic", "toast.connect_other_account",
                 "toast.connect_error", "toast.platform_connected", "platform.integration")


def _english() -> dict:
    body = re.search(r"const LANG_DICT = \{(.*?)\n      \};", _HTML, re.S).group(1)
    block = re.search(r"\n        en: \{(.*?)\n        \},", body, re.S).group(1)
    return dict(re.findall(r'^\s*"([\w.]+)": "((?:[^"\\]|\\.)*)",?$', block, re.M))


_EN = _english()
_TEXTS = {key: _EN.get(key) for key in _ENGLISH_KEYS}


def _helpers() -> str:
    block = re.search(r"/\* ── Connectors.*?(?=\n      async function loadGmailStatus)", _HTML, re.S)
    escape = re.search(r"\n(\s*function escapeHtml\(str\) \{.*?\n\s*\})\n", _HTML, re.S)
    assert block and escape
    return block.group(0) + "\n" + escape.group(1)


def _run(body: str, connectors=CONNECTORS):
    script = (
        'const API = ""; const toasts = []; let fetches = 0;\n'
        f'const TEXTS = {json.dumps(_TEXTS)};\n'
        'function t(key) { return key in TEXTS ? TEXTS[key] : "T:" + key; }\n'
        'function showToast(msg, type) { toasts.push([msg, type]); }\n'
        f'const CONNECTORS = {json.dumps(connectors)};\n'
        'globalThis.fetch = async (url) => { fetches += 1; if (url !== "/api/connectors") throw new Error(url);\n'
        '  return { ok: true, json: async () => ({ connectors: CONNECTORS }) }; };\n'
        'const window = {}; const document = { addEventListener() {} };\n'
        + session_prelude(_HTML) + _helpers() + "\n(async () => {\n" + body + "\n})().catch((e) => { console.error(e); process.exit(1); });\n")
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30, check=True).stdout
    return json.loads(out)


def _body(pattern: str) -> str:
    return re.search(pattern, _HTML, re.S).group(0)


def test_no_card_names_a_connect_path_of_its_own():
    assert "/auth/connect-" not in _HTML
    assert not re.search(r"/auth/connect/[A-Za-z_]", _HTML)   # every link names a kind the server gave
    for card in ("renderGmailStatus", "renderServiceStatus"):
        assert "connectButton(data.connect_href" in _body(rf"function {card}\(.*?\n      }}\n"), card
    for loader, integration in (("loadGmailStatus", "mail"), ("loadTasksStatus", "tasks")):
        body = _body(rf"async function {loader}\(\) \{{.*?\n      }}\n")
        assert f'connectHref("{integration}")' in body, loader
    assert 'connectHref("mail", data.credential_id)' in _HTML
    # Δ14 (GOOGLE_DRIVE_RFC stage 3): the drive card offers every drive connector of /api/connectors, and each row of
    # the connection list (MULTI_DRIVE_RFC §11.7) reconnects to its own kind with its own credential
    assert "renderAddDrive(data)" in _body(r"function renderDriveStatus\(.*?\n      }\n")
    loader = _body(r"async function loadDriveStatus\(\) \{.*?\n      }\n")
    # The three reads run side by side (the Drives loading fix); add_kinds is the loadConnectors() result, filtered.
    reads = re.search(r"const \[\s*\w+,\s*\w+,\s*(\w+)\s*\] = await Promise\.all\(\[\s*authFetch\(`\$\{API\}/api/drive/"
                      r"connections`.*?\),\s*loadDeepResearchCopy\(\),\s*loadConnectors\(\),\s*\]\);", loader, re.S)
    assert reads, "loadDriveStatus reads connections, the copy setting and the connectors together"
    assert f'data.add_kinds = {reads.group(1)}.filter((c) => c.integration === "drive");' in loader
    assert ("`/auth/connect/${encodeURIComponent(row.kind)}"
            "?credential=${encodeURIComponent(row.reconnect.credential_id)}`") in loader
    assert "addDrive('${escapeHtml(c.kind)}')" in _body(r"function renderAddDrive\(.*?\n      }\n")
    assert "`/auth/connect/${encodeURIComponent(kind)}?intent=add`" in _body(r"function addDrive\(.*?\n      }\n")


def test_the_old_callback_params_are_gone_and_the_new_ones_are_read():
    for old in ("gmail_connected", "gmail_error", "tasks_error", "microsoft_todo_connected", "drive_error"):
        assert f'qs.get("{old}")' not in _HTML, old
    assert "await showConnectToasts(qs);" in _HTML


node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


@node
def test_the_links_are_built_from_the_connector_of_the_integration():
    out = _run('process.stdout.write(JSON.stringify([await connectHref("mail"), await connectHref("drive", "cred 1/x"),'
               ' await connectHref("tasks"), await connectHref("calendar"), connectButton("", "Connect"),'
               ' connectButton("/auth/connect/gmail", "Connect"), fetches]));')
    assert out == ["/auth/connect/gmail", "/auth/connect/microsoft_onedrive?credential=cred%201%2Fx",
                   "/auth/connect/microsoft_todo", "", "",
                   '<a href="/auth/connect/gmail" class="btn btn-black">Connect</a>', 1]   # one read, memoised


@node
@pytest.mark.parametrize("query, toast", [
    ("connected=gmail", ["T:toast.gmail_connected", "success"]),
    ("connected=microsoft_todo", ["T:toast.todo_connected", "success"]),
    ("connected=microsoft_onedrive", ["T:toast.drive_connected", "success"]),
    ("connect_error=scope&kind=gmail",
     ["Google did not grant access to your mail — reconnect and tick the Gmail checkbox", "error"]),
    ("connect_error=scope&kind=microsoft_onedrive",
     ["OneDrive did not get the access it needs — reconnect and allow every permission asked", "error"]),
    ("connect_error=account&kind=gmail",
     ["Gmail: you signed in with another account — reconnect with the account this connection uses", "error"]),
    ("connect_error=exchange&kind=microsoft_todo", ["Microsoft To Do connection error", "error"]),
    ("connect_error=denied", ["Integration connection error", "error"]),
])
def test_the_callback_toast_is_named_by_the_connector(query, toast):
    out = _run(f'await showConnectToasts(new URLSearchParams("{query}"));'
               ' process.stdout.write(JSON.stringify(toasts));')
    assert out == [toast]


@node
def test_no_callback_param_means_no_toast_and_no_read():
    assert _run('await showConnectToasts(new URLSearchParams("tab=integrations"));'
                ' process.stdout.write(JSON.stringify([toasts, fetches]));') == [[], 0]
