"""The Cabinet's side of linking a chat account (CABINET_DEVICE_SESSIONS_RFC §7.3, §7.7): a `passkey_required` refusal
runs the passkey change's step-up and retries once, or, in a browser without a local passkey (or when the retry is
still refused), leaves for the Google sign-in with a resume flag while the typed id waits in sessionStorage, never in
the URL; the resumed link never leaves a second time. A `facts_locked` refusal opens the PIN entry, whose right PIN
(the Memory gate's unlock route) runs the link again. Runs the Cabinet functions under node with stubbed neighbours
(skipped without node)."""
import json
import re
import shutil
import subprocess
from urllib.parse import parse_qs, urlparse

import pytest

from tests.unit.web.cabinet_source import cabinet_source

_HTML = cabinet_source()
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")

_NAMES = ("postLink", "linkError", "rememberPendingLink", "takePendingLink", "stepUpIfLocal", "linkPlatform",
          "askLinkPin", "unlockForLink", "resumePasskeyFlow")


def _function(name: str) -> str:
    match = re.search(r"\n(\s*(?:async )?function " + name + r"\(.*?\n      \})\n", _HTML, re.S)
    assert match, name
    return match.group(1)


def _constant(name: str) -> str:
    match = re.search(r"\n\s*(const " + name + r" = [^\n]*;)\n", _HTML)
    assert match, name
    return match.group(1)


_PAGE = """
  const log = {{ posts: [], stepUps: 0, assigned: [], toasts: [], modals: [], closed: 0, unlocks: [], locked: 0,
                loaded: 0, replaced: [] }};
  const answers = {answers};
  const pinAnswers = {pin_answers};
  const store = {{ ...{stored} }};
  const sessionStorage = {{ getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => {{ store[k] = String(v); }},
                           removeItem: (k) => {{ delete store[k]; }} }};
  const els = {{ "input-telegram": {{ value: " 555 " }}, "link-pin-input": {{ value: "0001" }},
                "link-pin-error": {{ textContent: "" }}, "passkeys-resume-hint": {{ classList: {{ remove() {{}} }} }} }};
  const document = {{ getElementById: (id) => els[id] }};
  const API = "";
  const TEXTS = {texts};
  const t = (k) => (k in TEXTS ? TEXTS[k] : k);
  const escapeHtml = (s) => String(s);
  const showToast = (m, kind) => log.toasts.push([m, kind || "success"]);
  const loadPlatforms = () => {{ log.loaded++; }};
  const renderModal = (id, title, body, footer) => log.modals.push(id);
  const closeModal = () => {{ log.closed++; }};
  const pinErrorText = (data) => "pin:" + (data && data.error);
  const onAccountLocked = () => {{ log.locked++; }};
  const addPasskeyHere = async () => "added";
  const removePasskey = async () => {{}};
  let factsPin = {{ has_pin: false, unlocked: false }};
  const pinRequest = async (method, path, body) => {{ log.unlocks.push([method, path, body]); return pinAnswers.shift(); }};
  const reply = (status, body) => ({{ ok: status < 300, status, clone: () => ({{ json: async () => body }}) }});
  const authFetch = async (url, init) => {{
    log.posts.push([url, JSON.parse(init.body)]);
    const [status, body] = answers.shift();
    return reply(status, body);
  }};
  const window = {{
    alekSession: {{ hasLocalPasskey: () => {marker}, ensurePasskey: async () => {{ log.stepUps++; return {step_up}; }} }},
    location: {{ assign: (u) => log.assigned.push(u), search: {search}, pathname: "/cabinet" }},
    history: {{ replaceState: (a, b, u) => log.replaced.push(u) }},
  }};
  {constants}
  {functions}
  (async () => {{
    const outcome = await ({call});
    process.stdout.write(JSON.stringify({{ outcome, log, store, factsPin, pinInput: els["link-pin-input"].value,
                                          pinError: els["link-pin-error"].textContent }}));
  }})();
"""

_REFUSED_PROOF = [400, {"error": "passkey_required"}]
_REFUSED_PIN = [403, {"error": "facts_locked"}]
_OK = [200, {"success": True}]
_PENDING = {"id": "telegram", "label": "Telegram", "value": "555"}


def _english() -> dict:
    body = re.search(r"const LANG_DICT = \{(.*?)\n      \};", _HTML, re.S).group(1)
    block = re.search(r"\n        en: \{(.*?)\n        \},", body, re.S).group(1)
    return dict(re.findall(r'^\s*"([\w.]+)": "((?:[^"\\]|\\.)*)",?$', block, re.M))


# The "linked" toast is a LANG_DICT template the platform's label fills in, so t() serves its real English text and the
# toast proves the key, the template and the name together; every other key stays the bare key.
_TEXTS = json.dumps({"toast.platform_linked": _english().get("toast.platform_linked")})


def _page(call: str, *, answers, marker="false", step_up="true", pin_answers="[]", stored=None, search='""') -> dict:
    script = _PAGE.format(
        call=call, answers=json.dumps(answers), marker=marker, step_up=step_up, pin_answers=pin_answers,
        stored=json.dumps(stored or {}), search=search, texts=_TEXTS,
        constants="\n".join(_constant(n) for n in ("PENDING_LINK_KEY", "LINKABLE")) + "\nlet _linkAwaitingPin = null;",
        functions="\n".join(_function(n) for n in _NAMES))
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30, check=True).stdout
    return json.loads(out)


def test_a_linked_account_posts_once_and_reloads_the_row():
    out = _page('linkPlatform("telegram", "Telegram")', answers=[_OK])
    assert out["outcome"] == "linked"
    assert out["log"]["posts"] == [["/api/user/link-telegram", {"telegram_user_id": "555"}]]
    assert out["log"]["loaded"] == 1 and out["log"]["stepUps"] == 0


def test_without_a_local_passkey_the_page_leaves_for_google_and_keeps_the_id_out_of_the_url():
    out = _page('linkPlatform("telegram", "Telegram")', answers=[_REFUSED_PROOF], marker="false")
    assert out["outcome"] == "redirect" and out["log"]["stepUps"] == 0
    (target,) = out["log"]["assigned"]
    url = urlparse(target)
    assert url.path == "/auth/login/google"
    assert parse_qs(url.query) == {"next": ["/cabinet?tab=settings&resume=link_platform"]}
    assert "555" not in target
    assert json.loads(out["store"]["alek.pendingLink"]) == _PENDING


def test_with_a_local_passkey_the_page_steps_up_and_retries_once():
    out = _page('linkPlatform("telegram", "Telegram")', answers=[_REFUSED_PROOF, _OK], marker="true")
    assert out["outcome"] == "linked" and out["log"]["stepUps"] == 1 and len(out["log"]["posts"]) == 2
    assert out["log"]["assigned"] == []


def test_a_retry_still_refused_after_the_step_up_leaves_for_google():
    out = _page('linkPlatform("telegram", "Telegram")', answers=[_REFUSED_PROOF, _REFUSED_PROOF], marker="true")
    assert out["outcome"] == "redirect" and out["log"]["stepUps"] == 1 and len(out["log"]["assigned"]) == 1


def test_the_resumed_link_runs_by_itself_after_the_sign_in_and_consumes_the_stored_id():
    out = _page('resumePasskeyFlow(new URLSearchParams("tab=settings&resume=link_platform"))', answers=[_OK],
                stored={"alek.pendingLink": json.dumps(_PENDING)}, search='"?tab=settings&resume=link_platform"')
    assert out["log"]["posts"] == [["/api/user/link-telegram", {"telegram_user_id": "555"}]]
    assert "alek.pendingLink" not in out["store"]
    assert out["log"]["replaced"] == ["/cabinet?tab=settings"]


def test_a_resumed_link_still_refused_never_leaves_a_second_time():
    out = _page('resumePasskeyFlow(new URLSearchParams("resume=link_platform"))', answers=[_REFUSED_PROOF],
                stored={"alek.pendingLink": json.dumps(_PENDING)})
    assert out["log"]["assigned"] == []
    assert out["log"]["toasts"] == [["platform.link_proof_failed", "error"]]


def test_a_stored_link_of_another_platform_is_not_run():
    pending = {**_PENDING, "id": "phone"}
    out = _page('resumePasskeyFlow(new URLSearchParams("resume=link_platform"))', answers=[],
                stored={"alek.pendingLink": json.dumps(pending)})
    assert out["log"]["posts"] == [] and "alek.pendingLink" not in out["store"]


def test_closed_facts_open_the_pin_entry_and_a_right_pin_links_again():
    out = _page('linkPlatform("telegram", "Telegram").then(async (first) => [first, await unlockForLink()])',
                answers=[_REFUSED_PIN, _OK], pin_answers='[{ ok: true, status: 200, data: { status: "unlocked" } }]')
    assert out["outcome"][0] == "pin" and out["log"]["modals"] == ["link-pin"]
    assert out["log"]["unlocks"] == [["POST", "/unlock", {"pin": "0001"}]]
    assert out["pinInput"] == ""                                            # the code is cleared once sent
    assert len(out["log"]["posts"]) == 2 and out["log"]["closed"] == 1
    assert out["factsPin"] == {"has_pin": True, "unlocked": True}
    assert out["log"]["toasts"] == [["Telegram linked", "success"]]


def test_a_wrong_pin_shows_the_attempts_and_links_nothing():
    out = _page('linkPlatform("telegram", "Telegram").then(() => unlockForLink())', answers=[_REFUSED_PIN],
                pin_answers='[{ ok: false, status: 400, data: { error: "wrong_code", attempts_left: 4 } }]')
    assert out["pinError"] == "pin:wrong_code"
    assert len(out["log"]["posts"]) == 1 and out["log"]["closed"] == 0


def test_a_locked_account_closes_the_pin_entry():
    out = _page('linkPlatform("telegram", "Telegram").then(() => unlockForLink())', answers=[_REFUSED_PIN],
                pin_answers='[{ ok: false, status: 423, data: { error: "account_locked" } }]')
    assert out["log"]["locked"] == 1 and out["log"]["closed"] == 1 and len(out["log"]["posts"]) == 1


def _field_page(call, *, answers, stored):
    script = _PAGE.format(
        call=call, answers=json.dumps(answers), marker="false", step_up="true", pin_answers="[]",
        stored=json.dumps(stored), search='""', texts=_TEXTS,
        constants="\n".join(_constant(n) for n in ("PENDING_LINK_KEY", "LINKABLE")) + "\nlet _linkAwaitingPin = null;",
        functions="\n".join(_function(n) for n in _NAMES)).replace(
        "process.stdout.write(JSON.stringify({ outcome,", 'process.stdout.write(JSON.stringify({ field: els["input-telegram"].value, outcome,')
    return json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30, check=True).stdout)


def test_a_resumed_link_that_is_not_linked_puts_the_typed_id_back_in_its_field():
    stored = {"alek.pendingLink": json.dumps({**_PENDING, "value": "777"})}
    call = 'resumePasskeyFlow(new URLSearchParams("resume=link_platform"))'
    out = _field_page(call, answers=[[400, {"error": "already_linked"}]], stored=stored)
    assert out["field"] == "777"


def test_a_resumed_link_that_is_linked_leaves_the_field_alone():
    stored = {"alek.pendingLink": json.dumps({**_PENDING, "value": "777"})}
    call = 'resumePasskeyFlow(new URLSearchParams("resume=link_platform"))'
    out = _field_page(call, answers=[_OK], stored=stored)
    assert out["field"] == " 555 "
