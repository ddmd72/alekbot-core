"""The consent page for a grant of the owner inbox's intake (`/inbox-mcp`): it lists the served boxes as radio buttons
(none picked in advance) with each box's line, says the app can only put records into the box picked and cannot read
anything, offers Deny only when no box is served, and its POST refuses (400, no code) a box outside the served set;
a picked box is stamped on the code.

Real `MCPAuthorizationService` over `FirestoreMCPClientRepository` on `EvalDb`, a signed-in Cabinet session of
`tests/support/cabinet_session_kit.py`. Alex Doe is the kit's default user.
"""
import re
from datetime import datetime, timezone
from html import escape
from types import SimpleNamespace
from typing import Optional, Tuple
from urllib.parse import parse_qs, urlsplit

import pytest
from quart import Quart

from src.adapters.firestore_mcp_client_repository import FirestoreMCPClientRepository
from src.composition.mcp_setup import SCOPE_OF
from src.domain.mcp import MCPClient
from src.domain.money_transaction import MONEY_TRANSACTION_BOX, MONEY_TRANSACTION_TYPE_ID
from src.domain.owner_inbox_intake import IntakeBox
from src.domain.user import UserProfile
from src.services.mcp_authorization_service import AuthorizationParams, MCPAuthorizationService
from src.web.mcp_consent_app import build_mcp_consent_blueprint
from tests.support.aes_gcm_cipher import AesGcmTestCipher
from tests.support.cabinet_session_kit import CabinetSessionKit
from tests.support.effective_config import resolving
from tests.support.firestore_eval import EvalDb
from tests.support.mcp_gate_fakes import FakeWhitelistRepo

BASE = "https://mcp.example.test"
FACTS, INBOX = f"{BASE}/mcp", f"{BASE}/inbox-mcp"
REDIRECT = "https://claude.ai/api/mcp/auth_callback"
ENV = SimpleNamespace(mcp_oauth_clients_collection="c", mcp_auth_codes_collection="a", mcp_refresh_tokens_collection="r")
MONEY = MONEY_TRANSACTION_TYPE_ID
PARCEL_BOX = IntakeBox(box="parcel_notice", title="Parcel <notices>", consent_line="Notices about parcels & post.")


class Users:
    async def get_user(self, user_id: str) -> Optional[UserProfile]:
        return None


class Site:
    def __init__(self, boxes: Tuple[IntakeBox, ...] = (MONEY_TRANSACTION_BOX, PARCEL_BOX)) -> None:
        self.db = EvalDb()
        self.repo = FirestoreMCPClientRepository(self.db, ENV, cipher=AesGcmTestCipher(), digest_key=bytes(range(32)))
        self.mcp = MCPAuthorizationService(
            self.repo, jwt_secret="consent-inbox-jwt-secret-0123456789abcdef", mcp_resource_uri=FACTS,
            drive_resource_uri=f"{BASE}/drive-mcp", scope_of=SCOPE_OF, consent_base_url=f"{BASE}/mcp/consent",
            allowed_redirect_hosts=("claude.ai",), user_repo=Users(), whitelist_repo=FakeWhitelistRepo(),  # type: ignore[arg-type]
            effective_config=resolving(Users()), inbox_boxes=boxes)  # type: ignore[arg-type]
        self.kit = CabinetSessionKit()
        app = Quart("consent")
        app.register_blueprint(build_mcp_consent_blueprint(self.mcp, self.kit.verifier))
        self.http = app.test_client()

    async def start(self) -> "Site":
        self.alex = (await self.kit.sign_in()).bearer
        await self.repo.save_client(MCPClient(client_id="cli-a", client_secret="s", client_name="Bank feed",
                                              redirect_uris=[REDIRECT], scope="user_context inbox_put",
                                              created_at=datetime.now(timezone.utc)))
        return self

    async def request(self, resource: str = INBOX) -> str:
        url = await self.mcp.build_consent_redirect(await self.repo.get_client("cli-a"), AuthorizationParams(
            redirect_uri=REDIRECT, code_challenge="c" * 43, scopes=[], state="st", resource=resource))
        return url.split("req=", 1)[1]

    async def page(self, req: str) -> Tuple[int, str]:
        resp = await self.http.get("/mcp/consent", query_string={"req": req}, headers=self.alex)
        return resp.status_code, (await resp.get_data()).decode()

    async def approve(self, req: str, **form: str) -> Tuple[int, Optional[str]]:
        resp = await self.http.post("/mcp/consent", form={"req": req, "action": "approve", **form}, headers=self.alex)
        return resp.status_code, resp.headers.get("location")

    def codes(self) -> dict:
        return self.db.collection("a").docs


def _radios(body: str) -> list:
    return re.findall(r'<input type="radio" name="box" value="([^"]*)" required />', body)


@pytest.fixture
async def site() -> Site:
    return await Site().start()


async def test_the_page_lists_the_served_boxes_picks_none_and_says_it_only_puts(site):
    status, body = await site.page(await site.request())
    assert status == 200 and "Authorize inbox connector" in body and "<strong>Bank feed</strong>" in body
    assert _radios(body) == [MONEY, PARCEL_BOX.box] and "checked" not in body
    assert escape(MONEY_TRANSACTION_BOX.consent_line) in body
    assert "can only put records into the inbox you pick" in body and "cannot read anything" in body
    assert "Parcel &lt;notices&gt;" in body and "parcels &amp; post" in body           # every box text is escaped
    assert 'value="approve"' in body and 'value="deny"' in body


async def test_approve_with_a_served_box_stamps_it_on_the_code(site):
    status, location = await site.approve(await site.request(), box=PARCEL_BOX.box)
    assert status == 302
    query = parse_qs(urlsplit(location).query)
    assert query["state"] == ["st"]
    assert (await site.repo.get_auth_code(query["code"][0])).box == PARCEL_BOX.box


@pytest.mark.parametrize("form", [{}, {"box": ""}, {"box": "voice_note"}, {"box": "money"}])
async def test_approve_with_a_box_outside_the_served_set_is_400_with_no_code(site, form):
    assert await site.approve(await site.request(), **form) == (400, None)
    assert site.codes() == {}


async def test_a_facts_grant_shows_no_box_and_never_carries_one(site):
    _, body = await site.page(await site.request(FACTS))
    assert _radios(body) == [] and "Authorize MCP connector" in body
    status, location = await site.approve(await site.request(FACTS), box=MONEY)    # a stray form field is not read
    assert status == 302
    assert (await site.repo.get_auth_code(parse_qs(urlsplit(location).query)["code"][0])).box is None


async def test_no_served_box_offers_deny_only():
    site = await Site(boxes=()).start()
    _, body = await site.page(await site.request())
    assert _radios(body) == [] and 'value="approve"' not in body and 'value="deny"' in body
    assert "No inbox on this server takes records" in body
    assert await site.approve(await site.request(), box=MONEY) == (400, None)
