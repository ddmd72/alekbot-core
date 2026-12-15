"""A grant of the owner inbox's intake resource (`/inbox-mcp`) is bound to one box, as a tasks grant is bound to a worker:
the box picked at consent is stamped on the code, copied onto the refresh token and into the access token's `box`
claim, kept by every rotation, and listed with the grant. A non-inbox grant refuses a box; an inbox grant without one of
the served boxes is refused at consent, at code exchange and at refresh.

The real `MCPAuthorizationService` over `FirestoreMCPClientRepository` on `EvalDb`; assertions are on the stored code and
token documents and on the minted tokens' claims. Alex Doe is `u1` (account `a1`).
"""
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Optional, Tuple

import jwt
import pytest

from src.adapters.firestore_mcp_client_repository import FirestoreMCPClientRepository
from src.composition.mcp_setup import SCOPE_OF
from src.composition.owner_inbox_types import intake_boxes
from src.domain.mcp import MCPClient
from src.domain.mcp_resource import MCPResource
from src.domain.money_transaction import MONEY_TRANSACTION_BOX, MONEY_TRANSACTION_TYPE_ID
from src.domain.owner_inbox_intake import IntakeBox
from src.domain.user import UserBotConfig, UserProfile
from src.services.mcp_authorization_service import (
    AuthorizationParams,
    MCPAuthError,
    MCPAuthorizationService,
    MCPInvalidGrant,
)
from tests.support.aes_gcm_cipher import AesGcmTestCipher
from tests.support.effective_config import resolving
from tests.support.firestore_eval import EvalDb
from tests.support.mcp_gate_fakes import ALLOWED_EMAIL, FakeWhitelistRepo

BASE = "https://mcp.example.test"
FACTS, DRIVE, TASKS, INBOX = f"{BASE}/mcp", f"{BASE}/drive-mcp", f"{BASE}/tasks-mcp", f"{BASE}/inbox-mcp"
REDIRECT = "https://claude.ai/api/mcp/auth_callback"
SECRET = "inbox-grant-jwt-secret-0123456789abcdef-xyz"
ENV = SimpleNamespace(mcp_oauth_clients_collection="c", mcp_auth_codes_collection="a", mcp_refresh_tokens_collection="r")
MONEY = MONEY_TRANSACTION_TYPE_ID
PARCEL_BOX = IntakeBox(box="parcel_notice", title="Parcel notices", consent_line="Notices about parcels.")


class Users:
    def __init__(self) -> None:
        self.profiles = {"u1": UserProfile(user_id="u1", account_id="a1", email=ALLOWED_EMAIL,
                                           config=UserBotConfig(timezone="Europe/Lisbon", external_tasks_enabled=True))}

    async def get_user(self, user_id: str) -> Optional[UserProfile]:
        return self.profiles.get(user_id)


class Site:
    def __init__(self) -> None:
        self.db = EvalDb()
        self.repo = FirestoreMCPClientRepository(self.db, ENV, cipher=AesGcmTestCipher(), digest_key=bytes(range(32)))
        self.users = Users()
        self.mcp = self.service((MONEY_TRANSACTION_BOX, PARCEL_BOX))

    def service(self, boxes: Tuple[IntakeBox, ...]) -> MCPAuthorizationService:
        return MCPAuthorizationService(
            self.repo, jwt_secret=SECRET, mcp_resource_uri=FACTS, drive_resource_uri=DRIVE, scope_of=SCOPE_OF,
            consent_base_url=f"{BASE}/mcp/consent", allowed_redirect_hosts=("claude.ai",), user_repo=self.users,  # type: ignore[arg-type]
            whitelist_repo=FakeWhitelistRepo(), effective_config=resolving(self.users), inbox_boxes=boxes)  # type: ignore[arg-type]

    async def consent(self, scope: str = "inbox_put", resource: str = INBOX) -> str:
        client = MCPClient(client_id=f"cli-{scope}", client_secret="s", client_name="Bank feed",
                           redirect_uris=[REDIRECT], scope=scope, created_at=datetime.now(timezone.utc))
        await self.mcp.save_client(client)
        url = await self.mcp.build_consent_redirect(client, AuthorizationParams(
            redirect_uri=REDIRECT, code_challenge="c" * 43, scopes=[scope], resource=resource))
        return url.split("req=", 1)[1]

    async def code(self, box: Optional[str] = MONEY, **kwargs) -> str:
        code, _ = await self.mcp.issue_auth_code_for_consent(await self.consent(**kwargs), "u1", "a1", box=box)
        return code

    def refresh_docs(self) -> dict:
        return self.db.collection("r").docs


def claims(token: str) -> dict:
    return jwt.decode(token, SECRET, algorithms=["HS256"], options={"verify_aud": False})


@pytest.fixture
def site() -> Site:
    return Site()


async def test_the_box_picked_at_consent_flows_to_the_code_the_refresh_token_and_the_access_token(site):
    code = await site.code(box=MONEY)
    assert (await site.repo.get_auth_code(code)).box == MONEY
    issued = await site.mcp.finalize_auth_code(code)
    [stored] = site.refresh_docs().values()
    assert stored["box"] == MONEY and stored["resource"] == INBOX
    assert claims(issued.access_token)["box"] == MONEY
    verified = site.mcp.verify_access_token(issued.access_token, resource=INBOX)
    assert (verified.box, verified.scopes) == (MONEY, ["inbox_put"])
    [grant] = await site.mcp.resource_grants("u1", MCPResource.INBOX)
    assert (grant.grant_id, grant.box, grant.client_name) == (verified.grant_id, MONEY, "Bank feed")


async def test_every_refresh_keeps_the_box(site):
    issued = await site.mcp.finalize_auth_code(await site.code(box=PARCEL_BOX.box))
    for _ in range(2):
        issued = await site.mcp.rotate_refresh_token(issued.refresh_token, ["inbox_put"])
        assert claims(issued.access_token)["box"] == PARCEL_BOX.box
    assert sorted(doc["box"] for doc in site.refresh_docs().values()) == [PARCEL_BOX.box] * 3
    [grant] = await site.mcp.resource_grants("u1", MCPResource.INBOX)
    assert grant.box == PARCEL_BOX.box


@pytest.mark.parametrize("stored_box", [None, "voice_note"])
async def test_a_refresh_never_mints_an_inbox_token_without_a_served_box(site, stored_box):
    issued = await site.mcp.finalize_auth_code(await site.code(box=MONEY))
    [token_hash] = site.refresh_docs()
    site.refresh_docs()[token_hash] = dict(site.refresh_docs()[token_hash], box=stored_box)
    with pytest.raises(MCPInvalidGrant):
        await site.mcp.rotate_refresh_token(issued.refresh_token)
    assert site.refresh_docs()[token_hash]["revoked_at"] is not None          # the presented token is revoked
    assert len(site.refresh_docs()) == 1                                       # and no successor was made


async def test_a_box_no_longer_served_is_refused_at_exchange_and_at_refresh(site):
    issued = await site.mcp.finalize_auth_code(await site.code(box=PARCEL_BOX.box))
    pending = await site.code(box=PARCEL_BOX.box)
    site.mcp = site.service((MONEY_TRANSACTION_BOX,))          # the parcel box is withdrawn
    with pytest.raises(MCPInvalidGrant):
        await site.mcp.finalize_auth_code(pending)
    with pytest.raises(MCPInvalidGrant):
        await site.mcp.rotate_refresh_token(issued.refresh_token)


@pytest.mark.parametrize("box", [None, "", "voice_note", "money"])
async def test_an_inbox_grant_without_a_served_box_gets_no_code(site, box):
    with pytest.raises(MCPAuthError):
        await site.code(box=box)
    assert site.db.collection("a").docs == {}


@pytest.mark.parametrize("scope,resource,bound", [
    ("user_context", FACTS, {}),
    ("drive_read", DRIVE, {}),
    ("memory_submit", f"{BASE}/memory-inbox-mcp", {}),
    ("external_tasks", TASKS, {"worker_id": "w1"}),
])
async def test_a_grant_of_another_resource_refuses_a_box(site, scope, resource, bound):
    req = await site.consent(scope, resource)
    with pytest.raises(MCPAuthError):
        await site.mcp.issue_auth_code_for_consent(req, "u1", "a1", box=MONEY, **bound)
    assert site.db.collection("a").docs == {}
    code, _ = await site.mcp.issue_auth_code_for_consent(req, "u1", "a1", **bound)      # the same grant, no box
    issued = await site.mcp.finalize_auth_code(code)
    assert "box" not in claims(issued.access_token)


async def test_the_served_boxes_are_the_registrys_intake_types():
    assert [box.box for box in intake_boxes()] == [MONEY]
