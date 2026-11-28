"""The facts PIN on the MCP consent page (`src/web/mcp_consent_app.py`, CABINET_DEVICE_SESSIONS_RFC §7.7): for a user
with a PIN, Approve is accepted only while the facts are open on this Cabinet session, opened by the Cabinet's own
unlock route; Deny and a user without a PIN are unchanged, and a failed PIN read holds the approval back.

The PIN, the device sessions and the gate are the real ones of `PinLockWorld` behind the real Cabinet gate; the
authorization service is scripted at its boundary (it issues `the-code`). Codes: `0001` (the PIN) and `0000` (a wrong
one) only. The PIN entry's own script runs under node with a fake DOM (skipped when node is not installed)."""
import base64
import hashlib
import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from unittest.mock import AsyncMock, Mock

import pytest
from quart import Quart

from src.domain.billing import AccountTier, BillingAccount
from src.domain.user import UserProfile
from src.services.mcp_authorization_service import ConsentRequest
from src.services.session_service import SessionService
from src.web.cabinet_auth import CabinetSessionVerifier
from src.web.facts_pin_app import create_facts_pin_blueprint
from src.web.mcp_consent_app import build_mcp_consent_blueprint
from tests.support.pin_lock_world import PIN, SECRET, WRONG, PinLockWorld

ALEX = UserProfile(user_id="user-alex", external_user_id="firebase|alex", email="alex@example.com",
                   display_name="Alex", account_id="acct-alex")
ACCOUNT = BillingAccount(account_id="acct-alex", tier=AccountTier.FAMILY, iam_policy={"user-alex": "owner"})
RESOURCES = ["https://dev.alekbot.app/mcp", "https://dev.alekbot.app/drive-mcp",
             "https://dev.alekbot.app/memory-inbox-mcp"]
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def _consent(resource: str = RESOURCES[0]) -> ConsentRequest:
    return ConsentRequest(client_id="mcp-claude-1", redirect_uri="https://claude.ai/api/mcp/auth_callback",
                          code_challenge="c" * 43, code_challenge_method="S256", resource=resource,
                          scopes=["user_context"], state="xyz")


class Site:
    """The PIN routes and the consent page on one app over one `PinLockWorld`."""

    def __init__(self, resource: str = RESOURCES[0]) -> None:
        self.world = PinLockWorld()
        self.world.clock.now = datetime.now(timezone.utc)    # the gate verifies a JWT's `exp` against the real time
        self.mcp = Mock()
        self.mcp.verify_consent_request = Mock(return_value=_consent(resource))
        self.mcp.get_client = AsyncMock(return_value=Mock(client_name="Claude"))
        self.mcp.issue_auth_code_for_consent = AsyncMock(return_value=("the-code", _consent(resource)))
        verifier = CabinetSessionVerifier(SessionService(secret_key=SECRET), self.world.device_sessions)
        app = Quart("consent_facts_pin")
        app.register_blueprint(create_facts_pin_blueprint(verifier, self.world.service, self.world.device_sessions))
        app.register_blueprint(build_mcp_consent_blueprint(self.mcp, verifier, facts_pin=self.world.service))
        self.client = app.test_client()

    async def sign_in(self, sid: str) -> dict:
        session = await self.world.add_session(sid)
        return {"Authorization": f"Bearer {self.world.device_sessions.mint_access(session, ALEX, ACCOUNT)}"}

    async def page(self, auth: dict):
        resp = await self.client.get("/mcp/consent?req=JWT", headers=auth)
        return resp, (await resp.get_data()).decode()

    async def post(self, auth: dict, action: str = "approve"):
        return await self.client.post("/mcp/consent", headers=auth, form={"req": "JWT", "action": action})

    async def unlock(self, auth: dict, pin: str = PIN):
        return await self.client.post("/api/user/facts-pin/unlock", headers=auth, json={"pin": pin})


@pytest.fixture
async def site():
    s = Site()
    await s.world.seed()
    return s


def _approve_button(body: str) -> bool:
    return 'name="action" value="approve"' in body


# ---------------------------------------------------------------- a user with a PIN

@pytest.mark.parametrize("resource", RESOURCES, ids=["facts", "drive", "inbox"])
async def test_with_the_facts_closed_the_page_asks_for_the_pin_and_an_approval_is_refused(resource):
    site = Site(resource)
    await site.world.seed()
    await site.world.set_pin()
    alex = await site.sign_in("sid-1")
    resp, body = await site.page(alex)
    assert resp.status_code == 200
    assert 'id="pin-code"' in body and not _approve_button(body) and 'value="deny"' in body
    refused = await site.post(alex)
    assert refused.status_code == 403
    site.mcp.issue_auth_code_for_consent.assert_not_awaited()                # no code was issued


async def test_after_the_cabinet_unlock_the_approval_issues_the_code(site):
    await site.world.set_pin()
    alex = await site.sign_in("sid-1")
    assert (await site.unlock(alex)).status_code == 200
    resp, body = await site.page(alex)
    assert _approve_button(body) and 'id="pin-code"' not in body
    approved = await site.post(alex)
    assert approved.status_code == 302 and "code=the-code" in approved.headers["Location"]


async def test_a_wrong_pin_opens_nothing(site):
    await site.world.set_pin()
    alex = await site.sign_in("sid-1")
    assert (await site.unlock(alex, WRONG)).status_code == 400
    assert (await site.post(alex)).status_code == 403
    site.mcp.issue_auth_code_for_consent.assert_not_awaited()


async def test_an_unlock_on_another_device_does_not_open_this_one(site):
    await site.world.set_pin()
    phone, laptop = await site.sign_in("sid-1"), await site.sign_in("sid-2")
    assert (await site.unlock(phone)).status_code == 200
    assert (await site.post(laptop)).status_code == 403
    site.mcp.issue_auth_code_for_consent.assert_not_awaited()


async def test_deny_works_while_the_facts_are_closed(site):
    await site.world.set_pin()
    alex = await site.sign_in("sid-1")
    resp = await site.post(alex, "deny")
    assert resp.status_code == 302 and "error=access_denied" in resp.headers["Location"]
    site.mcp.issue_auth_code_for_consent.assert_not_awaited()


async def test_a_failed_pin_read_holds_the_approval_back(site, monkeypatch, caplog):
    alex = await site.sign_in("sid-1")

    async def down(*_args):
        raise RuntimeError("pin store down")

    monkeypatch.setattr(site.world.service, "facts_open", down)
    resp, body = await site.page(alex)
    assert 'id="pin-code"' in body and not _approve_button(body)
    assert (await site.post(alex)).status_code == 403
    site.mcp.issue_auth_code_for_consent.assert_not_awaited()
    assert "facts PIN check failed" in caplog.text


# ---------------------------------------------------------------- a user without a PIN

async def test_without_a_pin_nothing_is_asked_and_the_approval_issues_the_code(site):
    alex = await site.sign_in("sid-1")
    resp, body = await site.page(alex)
    assert _approve_button(body) and "<script" not in body
    assert "script-src" not in resp.headers["Content-Security-Policy"]
    approved = await site.post(alex)
    assert approved.status_code == 302 and "code=the-code" in approved.headers["Location"]


# ---------------------------------------------------------------- the PIN entry

async def test_the_pin_page_allows_only_its_own_inline_script_and_the_session_script(site):
    await site.world.set_pin()
    resp, body = await site.page(await site.sign_in("sid-1"))
    inline = re.findall(r"<script>(.*?)</script>", body, re.S)
    assert re.findall(r'<script src="([^"]+)"', body) == ["/auth/session.js"] and len(inline) == 1
    digest = base64.b64encode(hashlib.sha256(inline[0].encode("utf-8")).digest()).decode("ascii")
    csp = resp.headers["Content-Security-Policy"]
    script_src = next(d.strip() for d in csp.split(";") if d.strip().startswith("script-src"))
    assert script_src == f"script-src 'self' 'sha256-{digest}'"
    assert "frame-ancestors 'none'" in csp and resp.headers["X-Frame-Options"] == "DENY"
    assert "<form" not in body.split('id="pin-code"')[0].rsplit('<div class="pin">', 1)[1]   # the PIN is in no form


_HARNESS = r"""
const log = [];
const els = {};
["pin-code", "pin-unlock", "pin-error"].forEach((id) => {
  els[id] = { id, value: "", textContent: "", disabled: false, listeners: {},
              addEventListener(t, f) { this.listeners[t] = f; } };
});
global.document = { getElementById: (id) => els[id] };
global.location = { reload: () => log.push("reload") };
const answer = %(answer)s;
global.window = { alekSession: { authFetch: async (url, init) => {
  log.push(init.method + " " + url + " " + init.body);
  return { status: answer.status, json: async () => answer.body };
} } };
%(page)s
els["pin-code"].value = "0001";
els["pin-unlock"].listeners.click();
setTimeout(() => console.log(JSON.stringify({ log, note: els["pin-error"].textContent,
                                              value: els["pin-code"].value })), 50);
"""


async def _run_script(site, status: int, body: dict) -> dict:
    await site.world.set_pin()
    _, page = await site.page(await site.sign_in("sid-1"))
    script = re.search(r"<script>(.*?)</script>", page, re.S).group(1)
    source = _HARNESS % {"answer": json.dumps({"status": status, "body": body}), "page": script}
    out = subprocess.run(["node", "-e", source], capture_output=True, text=True, timeout=30, check=True)
    return json.loads(out.stdout)


@needs_node
async def test_the_entry_posts_the_pin_to_the_cabinet_unlock_and_reloads(site):
    out = await _run_script(site, 200, {"status": "unlocked"})
    assert out["log"] == ['POST /api/user/facts-pin/unlock {"pin":"0001"}', "reload"]


@needs_node
async def test_a_wrong_pin_shows_the_attempts_left_and_clears_the_field(site):
    out = await _run_script(site, 400, {"error": "wrong_code", "attempts_left": 4})
    assert "reload" not in out["log"] and "4" in out["note"] and out["value"] == ""


async def test_an_approval_while_the_facts_are_closed_shows_the_pin_entry_again():
    site = Site()
    await site.world.seed()
    await site.world.set_pin()
    alex = await site.sign_in("sid-1")
    refused = await site.post(alex)
    body = (await refused.get_data()).decode()
    assert refused.status_code == 403
    assert 'id="pin-code"' in body and not _approve_button(body) and 'value="deny"' in body
    site.mcp.issue_auth_code_for_consent.assert_not_awaited()
