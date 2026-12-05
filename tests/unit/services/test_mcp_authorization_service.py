"""
Unit tests for MCPAuthorizationService — the OAuth 2.1 business logic
for the remote MCP server exposed to claude.ai.

Tests cover:
- Client save validates redirect-URI host allowlist
- Consent-state JWT roundtrip
- Authorization code mint → consume → one-shot enforcement
- Refresh token rotation (old revoked, new usable)
- Access token JWT verification (audience, type, expiry)
"""

from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
import pytest

from src.domain.mcp import MCPAuthCode, MCPClient, MCPRefreshToken
from src.ports.mcp_client_repository import MCPClientRepository
from tests.support.mcp_gate_fakes import ALLOWED_EMAIL, FakeUserRepo, FakeWhitelistRepo, SCOPE_OF
from src.domain.mcp import MCPTokenTtls
from src.services.mcp_authorization_service import (
    AuthorizationParams,
    MCPAuthError,
    MCPAuthorizationService,
    MCPInvalidGrant,
    MCPInvalidRedirectURI,
)
from tests.support.effective_config import resolving


_TEST_SECRET = "test-secret-that-is-32-characters-long-ok"
_TEST_RESOURCE_URI = "https://dev.alekbot.app/mcp"
_TEST_ALLOWED_HOSTS = ("claude.ai", "claude.com", "localhost", "127.0.0.1")


# ---------------------------------------------------------------------------
# Test fixtures
# ---------------------------------------------------------------------------


class InMemoryMCPRepo(MCPClientRepository):
    def __init__(self):
        self.clients: dict[str, MCPClient] = {}
        self.codes: dict[str, MCPAuthCode] = {}
        self.refresh_tokens: dict[str, MCPRefreshToken] = {}

    async def save_client(self, client: MCPClient) -> None:
        self.clients[client.client_id] = client

    async def get_client(self, client_id: str) -> Optional[MCPClient]:
        return self.clients.get(client_id)

    async def save_auth_code(self, auth_code: MCPAuthCode) -> None:
        self.codes[auth_code.code] = auth_code

    async def get_auth_code(self, code: str) -> Optional[MCPAuthCode]:
        return self.codes.get(code)

    async def consume_auth_code(self, code: str) -> Optional[MCPAuthCode]:
        return self.codes.pop(code, None)

    async def save_refresh_token(self, token: MCPRefreshToken) -> None:
        self.refresh_tokens[token.token_hash] = token

    async def get_refresh_token(self, token_hash: str) -> Optional[MCPRefreshToken]:
        return self.refresh_tokens.get(token_hash)

    async def revoke_refresh_token(self, token_hash: str) -> bool:
        existing = self.refresh_tokens.get(token_hash)
        if not existing:
            return False
        self.refresh_tokens[token_hash] = existing.model_copy(
            update={"revoked_at": datetime.now(timezone.utc)}
        )
        return existing.revoked_at is None

    async def rotate_refresh_token_record(self, old_hash: str, new_token: MCPRefreshToken) -> bool:
        existing = self.refresh_tokens.get(old_hash)
        if existing is None or existing.revoked_at is not None:
            return False
        await self.revoke_refresh_token(old_hash)
        await self.save_refresh_token(new_token)
        return True

    async def recover_refresh_token(
        self, old_hash: str, expected_successor_hash: str, new_token: MCPRefreshToken, now: datetime
    ) -> bool:
        raise NotImplementedError

    async def has_active_grant(self, user_id: str, grant_id: str, now: datetime) -> bool:
        raise NotImplementedError

    async def revoke_user_refresh_tokens(self, user_id: str, now: datetime) -> int:
        raise NotImplementedError

    async def list_worker_grants(self, user_id: str, worker_id: str, now: datetime) -> list:
        raise NotImplementedError

    async def list_resource_grants(self, user_id: str, resource: str, now: datetime) -> list:
        raise NotImplementedError

    async def revoke_grant(self, user_id: str, grant_id: str, now: datetime) -> int:
        raise NotImplementedError

    async def revoke_worker_grants(self, user_id: str, worker_id: str, now: datetime) -> int:
        raise NotImplementedError


@pytest.fixture
def repo():
    return InMemoryMCPRepo()


@pytest.fixture
def service(repo):
    return MCPAuthorizationService(
        repo=repo,
        jwt_secret=_TEST_SECRET,
        mcp_resource_uri=_TEST_RESOURCE_URI,
        consent_base_url="https://dev.alekbot.app/mcp/consent",
        allowed_redirect_hosts=_TEST_ALLOWED_HOSTS,
        drive_resource_uri="https://mcp.example.test/drive-mcp",
        scope_of=SCOPE_OF,
        user_repo=FakeUserRepo({"user-1": ALLOWED_EMAIL}),
        whitelist_repo=FakeWhitelistRepo(),
        ttls=MCPTokenTtls(access_token=3600, refresh_token=2592000, auth_code=600, consent_request=600),
        effective_config=resolving(FakeUserRepo({"user-1": ALLOWED_EMAIL})),
    )


@pytest.fixture
def claude_client():
    return MCPClient(
        client_id="mcp-claude-abc",
        client_secret="plaintext-secret-xyz",
        client_name="Claude",
        redirect_uris=["https://claude.ai/api/mcp/auth_callback"],
        created_at=datetime.now(timezone.utc),
    )


# ---------------------------------------------------------------------------
# save_client — redirect-URI allowlist
# ---------------------------------------------------------------------------


class TestSaveClient:
    async def test_valid_claude_ai_redirect_is_saved(self, service, repo, claude_client):
        await service.save_client(claude_client)
        assert await repo.get_client("mcp-claude-abc") is not None

    async def test_valid_claude_com_redirect_is_saved(self, service):
        c = MCPClient(
            client_id="mcp-x",
            client_secret="s",
            client_name="Claude",
            redirect_uris=["https://claude.com/api/mcp/auth_callback"],
            created_at=datetime.now(timezone.utc),
        )
        await service.save_client(c)

    async def test_subdomain_of_claude_ai_is_allowed(self, service):
        c = MCPClient(
            client_id="mcp-x",
            client_secret="s",
            client_name="Claude",
            redirect_uris=["https://api.claude.ai/api/mcp/auth_callback"],
            created_at=datetime.now(timezone.utc),
        )
        await service.save_client(c)

    async def test_localhost_http_is_allowed(self, service):
        c = MCPClient(
            client_id="mcp-x",
            client_secret="s",
            client_name="Inspector",
            redirect_uris=["http://localhost:8090/cb"],
            created_at=datetime.now(timezone.utc),
        )
        await service.save_client(c)

    async def test_arbitrary_host_is_rejected(self, service):
        c = MCPClient(
            client_id="mcp-x",
            client_secret="s",
            client_name="evil",
            redirect_uris=["https://evil.example.com/cb"],
            created_at=datetime.now(timezone.utc),
        )
        with pytest.raises(MCPInvalidRedirectURI):
            await service.save_client(c)

    async def test_http_on_non_localhost_is_rejected(self, service):
        c = MCPClient(
            client_id="mcp-x",
            client_secret="s",
            client_name="evil",
            redirect_uris=["http://claude.ai/api/mcp/auth_callback"],
            created_at=datetime.now(timezone.utc),
        )
        with pytest.raises(MCPInvalidRedirectURI):
            await service.save_client(c)


# ---------------------------------------------------------------------------
# Consent JWT roundtrip
# ---------------------------------------------------------------------------


class TestConsentRequest:
    async def test_build_and_verify_roundtrip(self, service, claude_client):
        await service.save_client(claude_client)
        url = await service.build_consent_redirect(
            claude_client,
            AuthorizationParams(
                redirect_uri="https://claude.ai/api/mcp/auth_callback",
                code_challenge="abcdef1234567890",
                scopes=["user_context"],
                state="xyz",
                resource="https://dev.alekbot.app/mcp",
            ),
        )
        assert url.startswith("https://dev.alekbot.app/mcp/consent?req=")
        req_jwt = url.split("req=")[1]
        parsed = service.verify_consent_request(req_jwt)
        assert parsed.client_id == "mcp-claude-abc"
        assert parsed.redirect_uri == "https://claude.ai/api/mcp/auth_callback"
        assert parsed.code_challenge == "abcdef1234567890"
        assert parsed.scopes == ["user_context"]
        assert parsed.state == "xyz"
        assert parsed.resource == "https://dev.alekbot.app/mcp"

    async def test_verify_rejects_tampered_jwt(self, service, claude_client):
        await service.save_client(claude_client)
        url = await service.build_consent_redirect(
            claude_client,
            AuthorizationParams(
                redirect_uri="https://claude.ai/api/mcp/auth_callback",
                code_challenge="x" * 32,
                scopes=["user_context"],
            ),
        )
        tampered = url.split("req=")[1][:-5] + "zzzzz"
        with pytest.raises(MCPAuthError):
            service.verify_consent_request(tampered)

    async def test_redirect_uri_must_match_registered(self, service, claude_client):
        await service.save_client(claude_client)
        with pytest.raises(MCPInvalidRedirectURI):
            await service.build_consent_redirect(
                claude_client,
                AuthorizationParams(
                    redirect_uri="https://claude.ai/other-path",
                    code_challenge="x" * 32,
                    scopes=["user_context"],
                ),
            )

    async def test_missing_pkce_is_rejected(self, service, claude_client):
        await service.save_client(claude_client)
        with pytest.raises(MCPAuthError):
            await service.build_consent_redirect(
                claude_client,
                AuthorizationParams(
                    redirect_uri="https://claude.ai/api/mcp/auth_callback",
                    code_challenge="",
                    scopes=["user_context"],
                ),
            )


# ---------------------------------------------------------------------------
# Auth code issuance + finalize
# ---------------------------------------------------------------------------


class TestAuthCodeFlow:
    async def _issue_code(self, service, claude_client) -> str:
        url = await service.build_consent_redirect(
            claude_client,
            AuthorizationParams(
                redirect_uri="https://claude.ai/api/mcp/auth_callback",
                code_challenge="challenge" * 4,
                scopes=["user_context"],
                state="s",
                resource="https://dev.alekbot.app/mcp",
            ),
        )
        req_jwt = url.split("req=")[1]
        code, _ = await service.issue_auth_code_for_consent(
            req_jwt, user_id="user-1", account_id="acc-1"
        )
        return code

    async def test_issue_persists_auth_code_bound_to_user(
        self, service, repo, claude_client
    ):
        await service.save_client(claude_client)
        code = await self._issue_code(service, claude_client)
        stored = await repo.get_auth_code(code)
        assert stored is not None
        assert stored.user_id == "user-1"
        assert stored.account_id == "acc-1"
        assert stored.client_id == "mcp-claude-abc"

    async def test_finalize_mints_access_and_refresh(
        self, service, repo, claude_client
    ):
        await service.save_client(claude_client)
        code = await self._issue_code(service, claude_client)
        issued = await service.finalize_auth_code(code)
        assert issued.access_token
        assert issued.refresh_token
        assert issued.expires_in == 3600
        assert issued.scopes == ["user_context"]
        # Refresh token is persisted by hash
        assert len(repo.refresh_tokens) == 1

    async def test_finalize_is_one_shot(self, service, claude_client):
        await service.save_client(claude_client)
        code = await self._issue_code(service, claude_client)
        await service.finalize_auth_code(code)
        with pytest.raises(MCPInvalidGrant):
            await service.finalize_auth_code(code)


# ---------------------------------------------------------------------------
# Refresh token rotation
# ---------------------------------------------------------------------------


class TestRefreshTokenRotation:
    async def _mint_refresh(self, service, claude_client) -> str:
        await service.save_client(claude_client)
        url = await service.build_consent_redirect(
            claude_client,
            AuthorizationParams(
                redirect_uri="https://claude.ai/api/mcp/auth_callback",
                code_challenge="c" * 32,
                scopes=["user_context"],
            ),
        )
        req_jwt = url.split("req=")[1]
        code, _ = await service.issue_auth_code_for_consent(req_jwt, "user-1", "acc-1")
        issued = await service.finalize_auth_code(code)
        return issued.refresh_token

    async def test_rotation_issues_new_and_revokes_old(self, service, claude_client):
        old = await self._mint_refresh(service, claude_client)
        rotated = await service.rotate_refresh_token(old)
        assert rotated.refresh_token != old
        assert rotated.access_token
        # Old is now unusable
        with pytest.raises(MCPInvalidGrant):
            await service.rotate_refresh_token(old)

    async def test_missing_token_is_invalid_grant(self, service):
        with pytest.raises(MCPInvalidGrant):
            await service.rotate_refresh_token("bogus-token-value")

    async def test_scope_downscoping_preserves_scope_intersection(
        self, service, claude_client
    ):
        old = await self._mint_refresh(service, claude_client)
        rotated = await service.rotate_refresh_token(old, requested_scopes=["user_context"])
        assert rotated.scopes == ["user_context"]

    async def test_revoke_then_load_returns_none(self, service, claude_client):
        old = await self._mint_refresh(service, claude_client)
        await service.revoke_refresh_token_value(old)
        assert await service.load_refresh_token(old) is None


# ---------------------------------------------------------------------------
# Access token verification
# ---------------------------------------------------------------------------


class TestAccessTokenVerification:
    async def test_valid_token_is_decoded(self, service, claude_client):
        await service.save_client(claude_client)
        url = await service.build_consent_redirect(
            claude_client,
            AuthorizationParams(
                redirect_uri="https://claude.ai/api/mcp/auth_callback",
                code_challenge="c" * 32,
                scopes=["user_context"],
                resource="https://dev.alekbot.app/mcp",
            ),
        )
        req_jwt = url.split("req=")[1]
        code, _ = await service.issue_auth_code_for_consent(req_jwt, "user-1", "acc-1")
        issued = await service.finalize_auth_code(code)

        verified = service.verify_access_token(issued.access_token)
        assert verified is not None
        assert verified.user_id == "user-1"
        assert verified.account_id == "acc-1"
        assert verified.client_id == "mcp-claude-abc"
        assert "user_context" in verified.scopes

    async def test_wrong_audience_is_rejected(self, service):
        # Hand-crafted JWT with wrong aud
        bad = jwt.encode(
            {
                "sub": "u",
                "account_id": "a",
                "client_id": "c",
                "scope": "user_context",
                "iat": int(datetime.now(timezone.utc).timestamp()),
                "exp": int((datetime.now(timezone.utc) + timedelta(hours=1)).timestamp()),
                "type": "mcp_access",
                "aud": "wrong-audience",
            },
            _TEST_SECRET,
            algorithm="HS256",
        )
        assert service.verify_access_token(bad) is None

    async def test_wrong_type_is_rejected(self, service):
        bad = jwt.encode(
            {
                "sub": "u",
                "account_id": "a",
                "client_id": "c",
                "scope": "user_context",
                "iat": int(datetime.now(timezone.utc).timestamp()),
                "exp": int((datetime.now(timezone.utc) + timedelta(hours=1)).timestamp()),
                "type": "refresh",  # wrong type
                "aud": _TEST_RESOURCE_URI,
            },
            _TEST_SECRET,
            algorithm="HS256",
        )
        assert service.verify_access_token(bad) is None

    async def test_expired_token_is_rejected(self, service):
        bad = jwt.encode(
            {
                "sub": "u",
                "account_id": "a",
                "client_id": "c",
                "scope": "user_context",
                "iat": int((datetime.now(timezone.utc) - timedelta(hours=2)).timestamp()),
                "exp": int((datetime.now(timezone.utc) - timedelta(hours=1)).timestamp()),
                "type": "mcp_access",
                "aud": _TEST_RESOURCE_URI,
            },
            _TEST_SECRET,
            algorithm="HS256",
        )
        assert service.verify_access_token(bad) is None


# ---------------------------------------------------------------------------
# The account lock (CABINET_DEVICE_SESSIONS_RFC §7.8)
# ---------------------------------------------------------------------------


class _GrantRepo(InMemoryMCPRepo):
    """The in-memory store with a grant check: a grant is active while one of its refresh tokens is unrevoked."""

    async def has_active_grant(self, user_id: str, grant_id: str, now: datetime) -> bool:
        return any(t.user_id == user_id and t.grant_id == grant_id and t.revoked_at is None
                   for t in self.refresh_tokens.values())


class TestAccountLock:
    """A locked user's code is never exchanged, a refresh is refused (and its token revoked), a drive-link grant is
    refused; each reads the stored user fresh."""

    def _world(self):
        repo, users = _GrantRepo(), FakeUserRepo({"user-1": ALLOWED_EMAIL})
        service = MCPAuthorizationService(
            repo=repo, jwt_secret=_TEST_SECRET, mcp_resource_uri=_TEST_RESOURCE_URI,
            consent_base_url="https://dev.alekbot.app/mcp/consent", allowed_redirect_hosts=_TEST_ALLOWED_HOSTS,
            drive_resource_uri="https://mcp.example.test/drive-mcp", scope_of=SCOPE_OF, user_repo=users,
            whitelist_repo=FakeWhitelistRepo(), ttls=MCPTokenTtls(access_token=3600, refresh_token=2592000, auth_code=600, consent_request=600), effective_config=resolving(users))
        return repo, users, service

    @staticmethod
    def _lock(users) -> None:
        users.users["user-1"] = users.users["user-1"].model_copy(update={"is_active": False})

    async def _code(self, service, claude_client) -> str:
        await service.save_client(claude_client)
        url = await service.build_consent_redirect(claude_client, AuthorizationParams(
            redirect_uri="https://claude.ai/api/mcp/auth_callback", code_challenge="c" * 32,
            scopes=["user_context"]))
        code, _ = await service.issue_auth_code_for_consent(url.split("req=")[1], "user-1", "acc-1")
        return code

    async def test_a_code_issued_before_the_lock_is_consumed_and_never_exchanged(self, claude_client):
        repo, users, service = self._world()
        code = await self._code(service, claude_client)
        self._lock(users)

        with pytest.raises(MCPInvalidGrant):
            await service.finalize_auth_code(code)
        assert repo.codes == {} and repo.refresh_tokens == {}

    async def test_a_refresh_of_a_locked_user_is_refused_and_revokes_the_token(self, claude_client):
        repo, users, service = self._world()
        issued = await service.finalize_auth_code(await self._code(service, claude_client))
        self._lock(users)

        with pytest.raises(MCPInvalidGrant):
            await service.rotate_refresh_token(issued.refresh_token)
        assert [t.revoked_at is not None for t in repo.refresh_tokens.values()] == [True]

    async def test_a_drive_link_grant_of_a_locked_user_is_refused(self, claude_client):
        repo, users, service = self._world()
        await service.finalize_auth_code(await self._code(service, claude_client))
        [token] = repo.refresh_tokens.values()
        assert await service.grant_allowed("user-1", token.grant_id) is True

        self._lock(users)

        assert await service.grant_allowed("user-1", token.grant_id) is False


# ---------------------------------------------------------------------------
# The memory inbox resource (MCP_MEMORY_SUBMISSIONS_RFC §5.1)
# ---------------------------------------------------------------------------

_INBOX_URI = "https://dev.alekbot.app/memory-inbox-mcp"
_CALLBACK = "https://claude.ai/api/mcp/auth_callback"


def _client(scope: str) -> MCPClient:
    return MCPClient(client_id=f"mcp-{scope.replace(' ', '-')}", client_secret="s", client_name="Claude",
                     redirect_uris=[_CALLBACK], scope=scope, created_at=datetime.now(timezone.utc))


class TestMemoryInboxResource:
    async def test_an_inbox_client_gets_a_token_for_the_inbox_only(self, service):
        client = _client("memory_submit")
        await service.save_client(client)
        for params in ({"scopes": ["memory_submit"]}, {"scopes": [], "resource": _INBOX_URI}):
            url = await service.build_consent_redirect(client, AuthorizationParams(
                redirect_uri=_CALLBACK, code_challenge="c" * 43, **params))
            req = url.split("req=")[1]
            assert service.verify_consent_request(req).resource == _INBOX_URI
            code, _ = await service.issue_auth_code_for_consent(req, "user-1", "acc-1")
            issued = await service.finalize_auth_code(code)
            assert issued.scopes == ["memory_submit"]
            verified = service.verify_access_token(issued.access_token, resource=_INBOX_URI)
            assert (verified.user_id, verified.account_id, verified.worker_id) == ("user-1", "acc-1", None)
            assert service.verify_access_token(issued.access_token) is None          # not a facts token

    @pytest.mark.parametrize("params", [{"scopes": ["memory_submit"]}, {"scopes": [], "resource": _INBOX_URI}])
    async def test_a_facts_client_cannot_reach_the_inbox_resource(self, service, params):
        client = _client("user_context drive_read")
        await service.save_client(client)
        with pytest.raises(MCPAuthError):
            await service.build_consent_redirect(client, AuthorizationParams(
                redirect_uri=_CALLBACK, code_challenge="c" * 43, **params))
