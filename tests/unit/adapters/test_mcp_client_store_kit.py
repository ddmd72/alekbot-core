"""MCPClientRepository kit (P6 · T2): the docstring of `src/ports/mcp_client_repository.py` checked against
`FirestoreMCPClientRepository` on the evaluating Firestore fake (H1), with the index refusal ON. Assertions are on the
raw stored documents and on what readers return.

Refusals are the caller's (the docstring: the caller compares client_id, the SDK token handler refuses an expired code
or token, the service a revoked one), so they are checked through the real chain over the real repository: the `mcp`
SDK's `TokenHandler` and `ClientAuthenticator` -> `MCPSdkOAuthProvider` -> `MCPAuthorizationService` -> the adapter, with
every outcome asserted on the HTTP answer and on the stored documents.

At rest (SECRETS_AT_REST_RFC §2.2, §2.5): a client secret is stored as ciphertext bound to `mcp_clients/{client_id}` and an
authorization code under its keyed digest with no `code` field; what each stored shape must not hold, and the cipher's
failure modes, are in `test_mcp_client_store_cipher_kit.py`. This kit keeps every other behaviour on the new shape.

`store` is the one fixture that selects the backend.
"""
import asyncio
import base64
import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest
from mcp.server.auth.handlers.token import TokenHandler
from mcp.server.auth.middleware.client_auth import ClientAuthenticator
from google.api_core.exceptions import AlreadyExists
from mcp.server.auth.provider import TokenError
from pydantic import ValidationError
from starlette.requests import Request

from src.adapters.firestore_mcp_client_repository import FirestoreMCPClientRepository
from src.composition.mcp_sdk_oauth_provider import MCPSdkOAuthProvider
from src.domain.mcp import MCPAuthCode, MCPClient, MCPRefreshToken, RefreshRevocation
from src.domain.secret_digest import keyed_digest
from src.services.mcp_authorization_service import MCPAuthorizationService, MCPInvalidGrant
from tests.support.aes_gcm_cipher import AesGcmTestCipher
from tests.support.mcp_gate_fakes import allowing_repos, SCOPE_OF
from tests.support.effective_config import resolving

INDEXES_FILE = Path(__file__).resolve().parents[3] / "config" / "firestore.indexes.json"
CLIENTS, CODES, REFRESH = "eval_mcp_oauth_clients", "eval_mcp_auth_codes", "eval_mcp_refresh_tokens"
NOW = datetime.now(timezone.utc).replace(microsecond=0)   # NOW, SOON, PAST: re-stamped per test by `_instants`
SOON = NOW + timedelta(minutes=10)
PAST = NOW - timedelta(seconds=5)
REDIRECT = "https://claude.ai/api/mcp/auth_callback"
VERIFIER = "v" * 64
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode().rstrip("=")
DROP = object()
DIGEST_KEY = bytes(range(32))


def sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def dig(code: str) -> str:
    """The doc id of an authorization code: its keyed digest (purpose `mcp_code`, §2.5)."""
    return keyed_digest(DIGEST_KEY, "mcp_code", code)


def holds(doc: dict, secret: str) -> bool:
    return any(isinstance(v, str) and secret in v for v in doc.values()) or any(
        isinstance(v, list) and any(isinstance(i, str) and secret in i for i in v) for v in doc.values())


class MCPStore:
    """The real repository over one EvalDb with the declared indexes (each collection mapped to its index group), and
    the real token endpoint over it."""

    def __init__(self, kit_db) -> None:
        self.db = kit_db(indexes=INDEXES_FILE, groups={
            CLIENTS: "development_mcp_oauth_clients", CODES: "development_mcp_auth_codes",
            REFRESH: "development_mcp_refresh_tokens"})
        self.repo = FirestoreMCPClientRepository(self.db, SimpleNamespace(
            mcp_oauth_clients_collection=CLIENTS, mcp_auth_codes_collection=CODES,
            mcp_refresh_tokens_collection=REFRESH), cipher=AesGcmTestCipher(), digest_key=DIGEST_KEY)
        self.service = MCPAuthorizationService(
            self.repo, jwt_secret="kit-secret-that-is-at-least-32-characters", mcp_resource_uri="https://dev.example/mcp",
            consent_base_url="https://dev.example/mcp/consent", allowed_redirect_hosts=("claude.ai",),
            drive_resource_uri="https://dev.example/drive-mcp",
            scope_of=SCOPE_OF,
            user_repo=allowing_repos("usr-1", "usr-x", "usr-cli-a", "usr-cli-b")[0], whitelist_repo=allowing_repos("usr-1", "usr-x", "usr-cli-a", "usr-cli-b")[1], effective_config=resolving(allowing_repos("usr-1", "usr-x", "usr-cli-a", "usr-cli-b")[0]))
        provider = MCPSdkOAuthProvider(self.service)
        self.handler = TokenHandler(provider=provider, client_authenticator=ClientAuthenticator(provider))

    def docs(self, collection: str) -> dict:
        return self.db.collection(collection).docs

    async def token(self, **form):
        """POST /token with `form`; (status, JSON body)."""
        body = urlencode(form).encode()

        async def receive():
            return {"type": "http.request", "body": body, "more_body": False}

        scope = {"type": "http", "method": "POST", "path": "/token", "query_string": b"",
                 "headers": [(b"content-type", b"application/x-www-form-urlencoded")]}
        response = await self.handler.handle(Request(scope, receive))
        return response.status_code, json.loads(response.body)

    async def exchange_code(self, client_id: str, code: str):
        return await self.token(grant_type="authorization_code", client_id=client_id, client_secret=f"secret-{client_id}",
                                code=code, redirect_uri=REDIRECT, code_verifier=VERIFIER)

    async def exchange_refresh(self, client_id: str, refresh_token: str):
        return await self.token(grant_type="refresh_token", client_id=client_id, client_secret=f"secret-{client_id}",
                                refresh_token=refresh_token)


@pytest.fixture(autouse=True)
def _instants(monkeypatch):
    """NOW, SOON and PAST taken when each test starts. A code lives ten minutes against the real clock the SDK's token
    handler reads, so instants taken at import had expired by the time a late test of a long run exchanged its code."""
    now = datetime.now(timezone.utc).replace(microsecond=0)
    for name, value in (("NOW", now), ("SOON", now + timedelta(minutes=10)), ("PAST", now - timedelta(seconds=5))):
        monkeypatch.setitem(globals(), name, value)


@pytest.fixture
def store(kit_db):
    return MCPStore(kit_db)


def client(client_id="cli-a", **over) -> MCPClient:
    fields = dict(client_id=client_id, client_secret=f"secret-{client_id}", client_secret_expires_at=None,
                  client_name="Claude", redirect_uris=[REDIRECT], grant_types=["authorization_code", "refresh_token"],
                  response_types=["code"], scope="user_context", token_endpoint_auth_method="client_secret_post",
                  created_at=NOW)
    fields.update(over)
    return MCPClient(**fields)


def auth_code(code="code-a", client_id="cli-a", **over) -> MCPAuthCode:
    fields = dict(code=code, client_id=client_id, user_id=f"usr-{client_id}", account_id=f"acc-{client_id}",
                  redirect_uri=REDIRECT, code_challenge=CHALLENGE, code_challenge_method="S256",
                  resource="https://dev.example/mcp", scopes=["user_context"], expires_at=SOON)
    fields.update(over)
    return MCPAuthCode(**fields)


def refresh(value="rt-a", client_id="cli-a", **over) -> MCPRefreshToken:
    fields = dict(token_hash=sha(value), client_id=client_id, user_id=f"usr-{client_id}",
                  account_id=f"acc-{client_id}", scopes=["user_context"], resource="https://dev.example/mcp",
                  expires_at=NOW + timedelta(days=30), revoked_at=None)
    fields.update(over)
    return MCPRefreshToken(**fields)


def strip(doc: dict, **over) -> dict:
    out = dict(doc)
    for key, value in over.items():
        if value is DROP:
            out.pop(key)
        else:
            out[key] = value
    return out


# ---------------------------------------------------------------------------------------------------- clients

async def test_save_client_stores_every_field_under_client_id(store):
    await store.repo.save_client(client(client_secret_expires_at=1_900_000_000))
    assert set(store.docs(CLIENTS)) == {"cli-a"}
    stored = dict(store.docs(CLIENTS)["cli-a"])
    sealed = stored.pop("client_secret")
    assert stored == {
        "client_id": "cli-a", "client_secret_expires_at": 1_900_000_000,
        "client_name": "Claude", "redirect_uris": [REDIRECT], "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"], "scope": "user_context", "token_endpoint_auth_method": "client_secret_post",
        "created_at": NOW,
    }
    assert not holds(store.docs(CLIENTS)["cli-a"], "secret-cli-a")
    assert await store.repo._cipher.decrypt(sealed, aad="mcp_clients/cli-a") == "secret-cli-a"


async def test_get_client_returns_every_field_as_saved(store):
    saved = client(client_secret_expires_at=1_900_000_000, client_name="Other", scope="a b",
                   redirect_uris=[REDIRECT, "https://claude.ai/other"], grant_types=["authorization_code"],
                   response_types=["code", "token"], token_endpoint_auth_method="client_secret_basic")
    await store.repo.save_client(saved)
    got = await store.repo.get_client("cli-a")
    assert got == saved
    assert got.created_at.utcoffset() == timedelta(0)


async def test_save_client_replaces_a_client_with_that_id(store):
    await store.repo.save_client(client(client_name="First", scope="first"))
    await store.repo.save_client(client(client_name="Second", client_secret="new"))
    assert await store.repo.get_client("cli-a") == client(client_name="Second", client_secret="new")
    assert len(store.docs(CLIENTS)) == 1


async def test_an_absent_client_is_none_and_the_token_endpoint_refuses_it(store):
    await store.repo.save_client(client("cli-a"))
    assert await store.repo.get_client("cli-x") is None
    await store.repo.save_auth_code(auth_code(client_id="cli-a"))
    status, body = await store.exchange_code("cli-x", "code-a")
    assert (status, body["error"]) == (401, "unauthorized_client")
    assert dig("code-a") in store.docs(CODES)


async def stored_client(store, **over) -> dict:
    """The document `save_client(client())` stores (its secret a real ciphertext), with `over` applied."""
    await store.repo.save_client(client())
    return strip(store.docs(CLIENTS)["cli-a"], **over)


async def test_legacy_client_defaults(store):
    store.docs(CLIENTS)["cli-a"] = strip(FirestoreMCPClientRepository._client_to_fs(client(), None), grant_types=DROP,
                                         response_types=DROP, token_endpoint_auth_method=DROP, scope=DROP,
                                         client_name=DROP, client_secret=DROP, client_secret_expires_at=DROP)
    got = await store.repo.get_client("cli-a")
    assert (got.grant_types, got.response_types, got.token_endpoint_auth_method) == (
        ["authorization_code", "refresh_token"], ["code"], "client_secret_post")
    assert (got.scope, got.client_name, got.client_secret, got.client_secret_expires_at) == ("user_context", "", None, None)


async def test_legacy_client_without_redirect_uris_reads_empty_and_is_refused(store):
    store.docs(CLIENTS)["cli-a"] = await stored_client(store, redirect_uris=DROP)
    assert (await store.repo.get_client("cli-a")).redirect_uris == []
    await store.repo.save_auth_code(auth_code())
    with pytest.raises(ValidationError):
        await store.exchange_code("cli-a", "code-a")
    assert dig("code-a") in store.docs(CODES) and store.docs(REFRESH) == {}


@pytest.mark.parametrize("field", ["client_id", "created_at"])
async def test_legacy_client_missing_a_required_field_raises(store, field):
    store.docs(CLIENTS)["cli-a"] = await stored_client(store, **{field: DROP})
    with pytest.raises(KeyError):
        await store.repo.get_client("cli-a")


# ------------------------------------------------------------------------------------------ authorization codes

async def test_save_auth_code_stores_every_field_under_the_codes_digest(store):
    # reviewer edit, task queue step 4.1 (EXTERNAL_TASK_QUEUE_RFC §5.4 "OAuth"): the worker id is a new stored field
    await store.repo.save_auth_code(auth_code())
    assert store.docs(CODES) == {dig("code-a"): {
        "client_id": "cli-a", "user_id": "usr-cli-a", "account_id": "acc-cli-a",
        "redirect_uri": REDIRECT, "code_challenge": CHALLENGE, "code_challenge_method": "S256",
        "resource": "https://dev.example/mcp", "scopes": ["user_context"], "expires_at": SOON,
        "worker_id": None,
    }}
    assert not holds(store.docs(CODES)[dig("code-a")], "code-a")


async def test_get_auth_code_returns_it_as_saved_without_consuming_it(store):
    plus3 = timezone(timedelta(hours=3))
    saved = auth_code(scopes=["a", "b"], resource=None, expires_at=datetime(2030, 1, 1, 13, 0, tzinfo=plus3))
    await store.repo.save_auth_code(saved)
    first, second = await store.repo.get_auth_code("code-a"), await store.repo.get_auth_code("code-a")
    assert first == second == saved
    assert first.expires_at == datetime(2030, 1, 1, 10, 0, tzinfo=timezone.utc)
    assert first.expires_at.utcoffset() == timedelta(0)
    assert dig("code-a") in store.docs(CODES)


async def test_save_auth_code_replaces_a_code_with_that_value(store):
    await store.repo.save_auth_code(auth_code(client_id="cli-a"))
    await store.repo.save_auth_code(auth_code(client_id="cli-b"))
    assert (await store.repo.get_auth_code("code-a")).client_id == "cli-b"
    assert len(store.docs(CODES)) == 1


async def test_consume_deletes_the_code_and_returns_it_once(store):
    await store.repo.save_auth_code(auth_code())
    await store.repo.save_auth_code(auth_code("code-b", "cli-b"))
    assert await store.repo.consume_auth_code("code-a") == auth_code()
    assert set(store.docs(CODES)) == {dig("code-b")}
    assert await store.repo.consume_auth_code("code-a") is None
    assert await store.repo.get_auth_code("code-a") is None


async def test_an_absent_code_is_none(store):
    assert await store.repo.get_auth_code("nope") is None
    assert await store.repo.consume_auth_code("nope") is None
    assert store.docs(CODES) == {}


async def test_tenancy_each_code_reads_back_its_own_client_user_and_account(store):
    await store.repo.save_auth_code(auth_code("code-a", "cli-a"))
    await store.repo.save_auth_code(auth_code("code-b", "cli-b", user_id="usr-x", account_id="acc-y"))
    a, b = await store.repo.get_auth_code("code-a"), await store.repo.get_auth_code("code-b")
    assert (a.client_id, a.user_id, a.account_id) == ("cli-a", "usr-cli-a", "acc-cli-a")
    assert (b.client_id, b.user_id, b.account_id) == ("cli-b", "usr-x", "acc-y")


async def test_an_expired_code_is_returned_not_deleted(store):
    await store.repo.save_auth_code(auth_code(expires_at=PAST))
    got = await store.repo.get_auth_code("code-a")
    assert got.expires_at == PAST and got.expires_at.utcoffset() == timedelta(0)
    assert dig("code-a") in store.docs(CODES)


async def test_legacy_code_defaults(store):
    store.docs(CODES)[dig("code-a")] = strip(FirestoreMCPClientRepository._code_to_fs(auth_code()),
                                             code_challenge_method=DROP, resource=DROP, scopes=DROP)
    got = await store.repo.get_auth_code("code-a")
    assert (got.code_challenge_method, got.resource, got.scopes) == ("S256", None, [])


@pytest.mark.parametrize("field", ["client_id", "user_id", "account_id", "redirect_uri", "code_challenge",
                                   "expires_at"])
async def test_legacy_code_missing_a_required_field_raises(store, field):
    store.docs(CODES)[dig("code-a")] = strip(FirestoreMCPClientRepository._code_to_fs(auth_code()), **{field: DROP})
    with pytest.raises(KeyError):
        await store.repo.get_auth_code("code-a")
    with pytest.raises(KeyError):
        await store.repo.consume_auth_code("code-a")


async def test_of_concurrent_consumers_of_one_code_exactly_one_gets_it(store):
    await store.repo.save_auth_code(auth_code())
    store.db.collection(CODES).yield_on_get = True        # both read the code before either deletes it
    results = await asyncio.gather(store.repo.consume_auth_code("code-a"), store.repo.consume_auth_code("code-a"))
    assert sum(r is not None for r in results) == 1, results


# ------------------------------------------------------------------------------------------- refresh tokens

async def test_save_refresh_token_stores_every_field_under_the_hash(store):
    # reviewer edit, drive MCP slice 4 (RFC §3.3.8, card DELTA 3): the grant id is a new stored field
    # reviewer edit, task queue step 4.1 (EXTERNAL_TASK_QUEUE_RFC §5.4 "OAuth", §5.6): worker id, granted and issued
    # times are new stored fields
    # reviewer edit, refresh reuse recovery (decisions/mcp_refresh_reuse_recovery.md, Consequences): the successor's
    # hash and the revoke reason are new stored fields, None on a token that was never revoked
    await store.repo.save_refresh_token(refresh(grant_id="grant-a"))
    assert store.docs(REFRESH) == {sha("rt-a"): {
        "token_hash": sha("rt-a"), "client_id": "cli-a", "user_id": "usr-cli-a", "account_id": "acc-cli-a",
        "scopes": ["user_context"], "resource": "https://dev.example/mcp", "expires_at": NOW + timedelta(days=30),
        "revoked_at": None, "grant_id": "grant-a", "worker_id": None, "granted_at": None, "issued_at": None,
        "replaced_by": None, "revoked_reason": None,
    }}


async def test_get_refresh_token_returns_it_as_saved(store):
    saved = refresh(scopes=["a", "b"], resource=None)
    await store.repo.save_refresh_token(saved)
    got = await store.repo.get_refresh_token(sha("rt-a"))
    assert got == saved and got.is_active
    assert got.expires_at.utcoffset() == timedelta(0)


async def test_save_refresh_token_replaces_a_token_with_that_hash(store):
    await store.repo.save_refresh_token(refresh(client_id="cli-a"))
    await store.repo.save_refresh_token(refresh(client_id="cli-b", revoked_at=NOW))
    assert await store.repo.get_refresh_token(sha("rt-a")) == refresh(client_id="cli-b", revoked_at=NOW)
    assert len(store.docs(REFRESH)) == 1


async def test_get_refresh_token_returns_a_revoked_one_with_revoked_at(store):
    await store.repo.save_refresh_token(refresh(revoked_at=PAST))
    got = await store.repo.get_refresh_token(sha("rt-a"))
    assert got.revoked_at == PAST and got.revoked_at.utcoffset() == timedelta(0) and not got.is_active


async def test_an_absent_refresh_token_is_none(store):
    assert await store.repo.get_refresh_token(sha("nope")) is None


async def test_tenancy_each_token_reads_back_its_own_client_user_and_account(store):
    await store.repo.save_refresh_token(refresh("rt-a", "cli-a"))
    await store.repo.save_refresh_token(refresh("rt-b", "cli-b", user_id="usr-x", account_id="acc-y"))
    a, b = await store.repo.get_refresh_token(sha("rt-a")), await store.repo.get_refresh_token(sha("rt-b"))
    assert (a.client_id, a.user_id, a.account_id) == ("cli-a", "usr-cli-a", "acc-cli-a")
    assert (b.client_id, b.user_id, b.account_id) == ("cli-b", "usr-x", "acc-y")


async def test_an_expired_refresh_token_is_returned_not_deleted(store):
    await store.repo.save_refresh_token(refresh(expires_at=PAST))
    assert (await store.repo.get_refresh_token(sha("rt-a"))).expires_at == PAST
    assert sha("rt-a") in store.docs(REFRESH)


async def test_legacy_refresh_token_without_revoked_at_is_active(store):
    store.docs(REFRESH)[sha("rt-a")] = strip(FirestoreMCPClientRepository._refresh_to_fs(refresh()), revoked_at=DROP,
                                             scopes=DROP, resource=DROP)
    got = await store.repo.get_refresh_token(sha("rt-a"))
    assert (got.revoked_at, got.is_active, got.scopes, got.resource) == (None, True, [], None)


@pytest.mark.parametrize("field", ["token_hash", "client_id", "user_id", "account_id", "expires_at"])
async def test_legacy_refresh_token_missing_a_required_field_raises(store, field):
    store.docs(REFRESH)[sha("rt-a")] = strip(FirestoreMCPClientRepository._refresh_to_fs(refresh()), **{field: DROP})
    with pytest.raises(KeyError):
        await store.repo.get_refresh_token(sha("rt-a"))


async def test_revoke_sets_revoked_at_to_now_and_keeps_every_other_field(store):
    await store.repo.save_refresh_token(refresh())
    await store.repo.save_refresh_token(refresh("rt-b"))
    before = dict(store.docs(REFRESH)[sha("rt-a")])
    started = datetime.now(timezone.utc)
    await store.repo.revoke_refresh_token(sha("rt-a"))
    doc = store.docs(REFRESH)[sha("rt-a")]
    assert started <= doc["revoked_at"] <= datetime.now(timezone.utc)
    assert {k: v for k, v in doc.items() if k != "revoked_at"} == {k: v for k, v in before.items() if k != "revoked_at"}
    assert not (await store.repo.get_refresh_token(sha("rt-a"))).is_active
    assert (await store.repo.get_refresh_token(sha("rt-b"))).is_active


async def test_revoke_of_an_absent_hash_is_a_no_op(store):
    await store.repo.revoke_refresh_token(sha("nope"))
    assert store.docs(REFRESH) == {}


async def test_revoking_again_moves_revoked_at_to_now(store):
    await store.repo.save_refresh_token(refresh(revoked_at=PAST - timedelta(days=1)))
    started = datetime.now(timezone.utc)
    await store.repo.revoke_refresh_token(sha("rt-a"))
    assert started <= store.docs(REFRESH)[sha("rt-a")]["revoked_at"] <= datetime.now(timezone.utc)


async def test_revoke_says_whether_it_revoked_an_active_token(store):
    await store.repo.save_refresh_token(refresh())
    await store.repo.save_refresh_token(refresh("rt-b", revoked_at=PAST))
    assert await store.repo.revoke_refresh_token(sha("rt-a")) is True
    assert await store.repo.revoke_refresh_token(sha("rt-a")) is False
    assert await store.repo.revoke_refresh_token(sha("rt-b")) is False
    assert await store.repo.revoke_refresh_token(sha("nope")) is False
    assert set(store.docs(REFRESH)) == {sha("rt-a"), sha("rt-b")}


async def test_of_concurrent_revokes_of_one_active_token_exactly_one_says_it_revoked(store):
    await store.repo.save_refresh_token(refresh())
    store.db.collection(REFRESH).yield_on_get = True      # both read the token active before either commits
    results = await asyncio.gather(store.repo.revoke_refresh_token(sha("rt-a")),
                                   store.repo.revoke_refresh_token(sha("rt-a")))
    assert sorted(results) == [False, True]
    assert store.docs(REFRESH)[sha("rt-a")]["revoked_at"] is not None


async def test_revoking_a_users_tokens_revokes_each_live_one_of_that_user_only(store):
    # CABINET_DEVICE_SESSIONS_RFC §7.6, §7.8: the kill switch and the account lock end every connector grant
    await store.repo.save_refresh_token(refresh("rt-a", "cli-a", user_id="usr-1", grant_id="grant-a"))
    await store.repo.save_refresh_token(refresh("rt-b", "cli-b", user_id="usr-1"))
    await store.repo.save_refresh_token(refresh("rt-old", "cli-a", user_id="usr-1", revoked_at=PAST))
    await store.repo.save_refresh_token(refresh("rt-x", "cli-a", user_id="usr-x"))
    before = {h: dict(doc) for h, doc in store.docs(REFRESH).items()}
    assert await store.repo.revoke_user_refresh_tokens("usr-1", NOW) == 2
    docs = store.docs(REFRESH)
    assert (docs[sha("rt-a")]["revoked_at"], docs[sha("rt-b")]["revoked_at"]) == (NOW, NOW)
    for value in ("rt-a", "rt-b"):
        assert {k: v for k, v in docs[sha(value)].items() if k != "revoked_at"} == {
            k: v for k, v in before[sha(value)].items() if k != "revoked_at"}
    assert docs[sha("rt-old")]["revoked_at"] == PAST
    assert docs[sha("rt-x")] == before[sha("rt-x")]
    assert await store.repo.has_active_grant("usr-1", "grant-a", NOW) is False
    assert await store.repo.revoke_user_refresh_tokens("usr-1", NOW) == 0
    assert await store.repo.revoke_user_refresh_tokens("usr-nobody", NOW) == 0


async def test_a_token_revoked_with_its_users_tokens_is_refused_at_the_token_endpoint(store):
    await store.repo.save_client(client("cli-a"))
    await store.repo.save_refresh_token(refresh())
    await store.repo.revoke_user_refresh_tokens("usr-cli-a", NOW)
    status, body = await store.exchange_refresh("cli-a", "rt-a")
    assert (status, body["error"]) == (400, "invalid_grant")
    assert list(store.docs(REFRESH)) == [sha("rt-a")]


async def test_of_concurrent_exchanges_of_one_refresh_token_exactly_one_succeeds(store):
    await store.repo.save_refresh_token(refresh())
    store.db.collection(REFRESH).yield_on_get = True      # both exchanges read the token before either revokes it
    results = await asyncio.gather(store.service.rotate_refresh_token("rt-a"), store.service.rotate_refresh_token("rt-a"),
                                   return_exceptions=True)
    assert sum(not isinstance(r, Exception) for r in results) == 1, results
    assert sum(isinstance(r, MCPInvalidGrant) for r in results) == 1
    assert len(store.docs(REFRESH)) == 2                  # the old one, revoked, and one new token


# ------------------------------------------------------------------- the token endpoint over the real store

async def test_a_code_exchange_consumes_the_code_and_stores_a_refresh_token_of_the_codes_owner(store):
    await store.repo.save_client(client("cli-a"))
    # The expiry is taken now, not from the import-time SOON: the cloud gate imports every kit at collection and runs
    # this file after dozens of others, and the SDK refuses a code past its expiry by the wall clock.
    fresh = datetime.now(timezone.utc) + timedelta(minutes=10)
    await store.repo.save_auth_code(auth_code(client_id="cli-a", user_id="usr-1", account_id="acc-1", expires_at=fresh))
    status, body = await store.exchange_code("cli-a", "code-a")
    assert status == 200 and body["refresh_token"] and body["access_token"]
    assert store.docs(CODES) == {}
    stored = store.docs(REFRESH)[sha(body["refresh_token"])]
    assert (stored["client_id"], stored["user_id"], stored["account_id"], stored["revoked_at"]) == (
        "cli-a", "usr-1", "acc-1", None)
    status, body = await store.exchange_code("cli-a", "code-a")
    assert (status, body["error"]) == (400, "invalid_grant")


async def test_a_code_of_another_client_is_refused_and_stays(store):
    await store.repo.save_client(client("cli-a"))
    await store.repo.save_client(client("cli-b"))
    await store.repo.save_auth_code(auth_code(client_id="cli-a"))
    status, body = await store.exchange_code("cli-b", "code-a")
    assert (status, body["error"]) == (400, "invalid_grant")
    assert dig("code-a") in store.docs(CODES) and store.docs(REFRESH) == {}


async def test_an_expired_code_is_refused_and_stays(store):
    await store.repo.save_client(client("cli-a"))
    await store.repo.save_auth_code(auth_code(expires_at=PAST))
    status, body = await store.exchange_code("cli-a", "code-a")
    assert (status, body["error"], body["error_description"]) == (400, "invalid_grant", "authorization code has expired")
    assert dig("code-a") in store.docs(CODES) and store.docs(REFRESH) == {}


async def test_a_refresh_exchange_rotates_the_token(store):
    # reviewer edit, refresh reuse recovery (decisions/mcp_refresh_reuse_recovery.md): the old token is refused once
    # its successor has been used; while the successor is unused it is recovered instead (the recovery tests below)
    await store.repo.save_client(client("cli-a"))
    await store.repo.save_refresh_token(refresh(user_id="usr-1", account_id="acc-1"))
    status, body = await store.exchange_refresh("cli-a", "rt-a")
    assert status == 200
    assert store.docs(REFRESH)[sha("rt-a")]["revoked_at"] is not None
    new = store.docs(REFRESH)[sha(body["refresh_token"])]
    assert (new["client_id"], new["user_id"], new["account_id"], new["revoked_at"]) == ("cli-a", "usr-1", "acc-1", None)
    status, next_body = await store.exchange_refresh("cli-a", body["refresh_token"])
    assert status == 200
    before = {h: dict(doc) for h, doc in store.docs(REFRESH).items()}
    status, body = await store.exchange_refresh("cli-a", "rt-a")
    assert (status, body["error"]) == (400, "invalid_grant")
    assert store.docs(REFRESH) == before
    assert {h for h, doc in before.items() if doc["revoked_at"] is None} == {sha(next_body["refresh_token"])}


async def test_a_refresh_token_of_another_client_is_refused(store):
    await store.repo.save_client(client("cli-a"))
    await store.repo.save_client(client("cli-b"))
    await store.repo.save_refresh_token(refresh(client_id="cli-a"))
    status, body = await store.exchange_refresh("cli-b", "rt-a")
    assert (status, body["error"]) == (400, "invalid_grant")
    assert list(store.docs(REFRESH)) == [sha("rt-a")] and store.docs(REFRESH)[sha("rt-a")]["revoked_at"] is None


async def test_an_expired_refresh_token_is_refused(store):
    await store.repo.save_client(client("cli-a"))
    await store.repo.save_refresh_token(refresh(expires_at=PAST))
    status, body = await store.exchange_refresh("cli-a", "rt-a")
    assert (status, body["error"], body["error_description"]) == (400, "invalid_grant", "refresh token has expired")
    assert list(store.docs(REFRESH)) == [sha("rt-a")] and store.docs(REFRESH)[sha("rt-a")]["revoked_at"] is None


async def test_a_revoked_refresh_token_is_refused(store):
    await store.repo.save_client(client("cli-a"))
    await store.repo.save_refresh_token(refresh(revoked_at=PAST))
    status, body = await store.exchange_refresh("cli-a", "rt-a")
    assert (status, body["error"]) == (400, "invalid_grant")
    assert list(store.docs(REFRESH)) == [sha("rt-a")]


async def test_an_unknown_refresh_token_is_refused(store):
    await store.repo.save_client(client("cli-a"))
    status, body = await store.exchange_refresh("cli-a", "rt-unknown")
    assert (status, body["error"]) == (400, "invalid_grant")
    assert store.docs(REFRESH) == {}


# --------------------------------------------------------------------------------------------------- errors

class _Down:
    async def get(self, *a, **kw):
        raise RuntimeError("backend down")

    async def set(self, *a, **kw):
        raise RuntimeError("backend down")

    async def update(self, *a, **kw):
        raise RuntimeError("backend down")

    async def delete(self, *a, **kw):
        raise RuntimeError("backend down")


@pytest.mark.parametrize("collection,call", [
    ("_clients", lambda repo: repo.save_client(client())),
    ("_clients", lambda repo: repo.get_client("cli-a")),
    ("_codes", lambda repo: repo.save_auth_code(auth_code())),
    ("_codes", lambda repo: repo.get_auth_code("code-a")),
    ("_codes", lambda repo: repo.consume_auth_code("code-a")),
    ("_refresh", lambda repo: repo.save_refresh_token(refresh())),
    ("_refresh", lambda repo: repo.get_refresh_token(sha("rt-a"))),
    ("_refresh", lambda repo: repo.revoke_refresh_token(sha("rt-a"))),
])
async def test_a_backend_error_propagates(store, monkeypatch, collection, call):
    await store.repo.save_client(client())
    await store.repo.save_auth_code(auth_code())
    await store.repo.save_refresh_token(refresh())
    monkeypatch.setattr(getattr(store.repo, collection), "document", lambda _doc_id: _Down())
    with pytest.raises(RuntimeError, match="backend down"):
        await call(store.repo)


@pytest.mark.parametrize("collection,exchange", [
    (CODES, lambda store: store.exchange_code("cli-a", "code-a")),
    (REFRESH, lambda store: store.exchange_refresh("cli-a", "rt-a")),
])
async def test_a_backend_error_fails_the_token_endpoint_and_never_grants(store, monkeypatch, collection, exchange):
    await store.repo.save_client(client())
    await store.repo.save_auth_code(auth_code())
    await store.repo.save_refresh_token(refresh())
    before = {c: {k: dict(v) for k, v in store.docs(c).items()} for c in (CODES, REFRESH)}
    monkeypatch.setattr(store.db.collection(collection), "document", lambda _doc_id: _Down())
    with pytest.raises(RuntimeError, match="backend down"):
        await exchange(store)
    assert {c: store.docs(c) for c in (CODES, REFRESH)} == before


# ------------------------------------------------------ refresh reuse recovery (decisions/mcp_refresh_reuse_recovery.md)
#
# A client that lost a rotation's response still holds the old token R; the rotation stored its successor S. R is
# exchanged once more only while S is unused (active, unexpired) and R is unexpired, through the real token endpoint.

def rotated(old="rt-a", successor="rt-s", **over) -> MCPRefreshToken:
    """R as a rotation leaves it: revoked, naming its successor."""
    return refresh(old, revoked_at=PAST, replaced_by=sha(successor), revoked_reason=RefreshRevocation.ROTATED, **over)


async def lost_rotation(store, old="rt-a", successor="rt-s", r_over=None, s_over=None) -> None:
    """R rotated into S, whose response never reached the client: both stored as the rotation stores them."""
    await store.repo.save_client(client("cli-a"))
    await store.repo.save_refresh_token(rotated(old, successor, **(r_over or {})))
    await store.repo.save_refresh_token(refresh(successor, grant_id="grant-a", **(s_over or {})))


def active(store) -> set:
    return {h for h, doc in store.docs(REFRESH).items() if doc["revoked_at"] is None}


async def test_rotation_records_the_successor_on_the_revoked_token_in_the_claim(store):
    await store.repo.save_refresh_token(refresh(grant_id="grant-a"))
    issued = await store.service.rotate_refresh_token("rt-a")
    old, new = store.docs(REFRESH)[sha("rt-a")], store.docs(REFRESH)[sha(issued.refresh_token)]
    assert (old["replaced_by"], old["revoked_reason"]) == (sha(issued.refresh_token), "rotated")
    assert old["revoked_at"] is not None
    assert (new["replaced_by"], new["revoked_reason"], new["revoked_at"], new["grant_id"]) == (None, None, None, "grant-a")
    got = await store.repo.get_refresh_token(sha("rt-a"))
    assert (got.replaced_by, got.revoked_reason) == (sha(issued.refresh_token), RefreshRevocation.ROTATED)


async def test_of_concurrent_rotations_the_loser_never_repoints_the_old_token(store):
    await store.repo.save_refresh_token(refresh())
    store.db.collection(REFRESH).yield_on_get = True      # both exchanges read the token before either revokes it
    results = await asyncio.gather(store.service.rotate_refresh_token("rt-a"), store.service.rotate_refresh_token("rt-a"),
                                   return_exceptions=True)
    [won] = [r for r in results if not isinstance(r, Exception)]
    assert store.docs(REFRESH)[sha("rt-a")]["replaced_by"] == sha(won.refresh_token)
    assert active(store) == {sha(won.refresh_token)}


async def test_a_claim_on_a_revoked_token_writes_nothing(store):
    await store.repo.save_refresh_token(rotated())
    before = dict(store.docs(REFRESH)[sha("rt-a")])
    assert await store.repo.revoke_refresh_token(sha("rt-a"), replaced_by=sha("rt-other")) is False
    assert store.docs(REFRESH)[sha("rt-a")] == before


async def test_a_revoke_without_a_successor_makes_a_rotated_token_unrecoverable(store):
    await lost_rotation(store)
    assert await store.repo.revoke_refresh_token(sha("rt-a")) is False
    doc = store.docs(REFRESH)[sha("rt-a")]
    assert (doc["replaced_by"], doc["revoked_reason"]) == (None, None) and doc["revoked_at"] is not None
    status, body = await store.exchange_refresh("cli-a", "rt-a")
    assert (status, body["error"]) == (400, "invalid_grant")
    assert active(store) == {sha("rt-s")}


async def test_a_lost_rotation_is_recovered_once_more_while_its_successor_is_unused(store, caplog):
    await store.repo.save_client(client("cli-a"))
    await store.repo.save_refresh_token(refresh(user_id="usr-1", account_id="acc-1", grant_id="grant-a",
                                                worker_id=None, granted_at=PAST))
    status, lost = await store.exchange_refresh("cli-a", "rt-a")          # the client never reads this response
    assert status == 200
    with caplog.at_level(logging.WARNING):
        status, body = await store.exchange_refresh("cli-a", "rt-a")
    assert status == 200 and body["refresh_token"] not in ("rt-a", lost["refresh_token"])
    docs = store.docs(REFRESH)
    old, unused, new = docs[sha("rt-a")], docs[sha(lost["refresh_token"])], docs[sha(body["refresh_token"])]
    assert old["replaced_by"] == sha(body["refresh_token"]) and old["revoked_at"] is not None
    assert (unused["revoked_reason"], unused["replaced_by"]) == ("superseded_by_recovery", None)
    assert unused["revoked_at"] is not None
    assert (new["client_id"], new["user_id"], new["account_id"], new["grant_id"], new["granted_at"], new["scopes"],
            new["resource"], new["revoked_at"]) == (
        "cli-a", "usr-1", "acc-1", "grant-a", PAST, ["user_context"], "https://dev.example/mcp", None)
    assert active(store) == {sha(body["refresh_token"])}
    verified = store.service.verify_access_token(body["access_token"])
    assert (verified.user_id, verified.account_id, verified.client_id, verified.grant_id) == (
        "usr-1", "acc-1", "cli-a", "grant-a")
    [line] = [r.getMessage() for r in caplog.records if "refresh reuse recovered" in r.getMessage()]
    assert line.startswith("[MCP] refresh reuse recovered:") and "client=cli-a" in line
    assert "rt-a" not in line and sha("rt-a") not in line and sha("rt-a")[:8] in line
    # The successor the client never received is refused; the new token rotates normally.
    status, refused = await store.exchange_refresh("cli-a", lost["refresh_token"])
    assert (status, refused["error"]) == (400, "invalid_grant")
    status, rotated_body = await store.exchange_refresh("cli-a", body["refresh_token"])
    assert status == 200
    assert active(store) == {sha(rotated_body["refresh_token"])}


async def test_a_recovery_repeats_while_each_new_token_stays_unused(store):
    await lost_rotation(store)
    issued = []
    for _ in range(3):
        status, body = await store.exchange_refresh("cli-a", "rt-a")
        assert status == 200
        issued.append(body["refresh_token"])
        assert active(store) == {sha(body["refresh_token"])}
        assert store.docs(REFRESH)[sha("rt-a")]["replaced_by"] == sha(body["refresh_token"])
    assert len(set(issued)) == 3 and len(store.docs(REFRESH)) == 5


@pytest.mark.parametrize("case,s_over,r_over,description", [
    ("successor expired", {"expires_at": PAST}, {}, "refresh token does not exist"),
    ("successor revoked without a successor", {"revoked_at": PAST}, {}, "refresh token does not exist"),
    ("successor of another client", {"client_id": "cli-b"}, {}, "refresh token does not exist"),
    ("old token expired", {}, {"expires_at": PAST}, "refresh token does not exist"),
])
async def test_a_rotated_token_is_refused_unless_the_rule_holds(store, case, s_over, r_over, description):
    # PAST here is the import-time instant: earlier still, so an expiry or revocation in the past either way
    await lost_rotation(store, s_over=s_over, r_over=r_over)
    before = {h: dict(doc) for h, doc in store.docs(REFRESH).items()}
    status, body = await store.exchange_refresh("cli-a", "rt-a")
    assert (status, body["error"], body["error_description"]) == (400, "invalid_grant", description), case
    assert store.docs(REFRESH) == before


async def test_a_rotated_token_whose_successor_was_used_is_refused(store):
    await lost_rotation(store)
    status, used = await store.exchange_refresh("cli-a", "rt-s")
    assert status == 200
    before = {h: dict(doc) for h, doc in store.docs(REFRESH).items()}
    status, body = await store.exchange_refresh("cli-a", "rt-a")
    assert (status, body["error"]) == (400, "invalid_grant")
    assert store.docs(REFRESH) == before and active(store) == {sha(used["refresh_token"])}


async def test_a_rotated_token_whose_successor_the_kill_switch_revoked_is_refused(store):
    await lost_rotation(store)
    assert await store.repo.revoke_user_refresh_tokens("usr-cli-a", NOW) == 1
    status, body = await store.exchange_refresh("cli-a", "rt-a")
    assert (status, body["error"]) == (400, "invalid_grant")
    assert active(store) == set()


async def test_a_legacy_revoked_token_without_the_recovery_fields_is_refused(store):
    await store.repo.save_client(client("cli-a"))
    store.docs(REFRESH)[sha("rt-a")] = strip(FirestoreMCPClientRepository._refresh_to_fs(refresh(revoked_at=PAST)),
                                             replaced_by=DROP, revoked_reason=DROP)
    await store.repo.save_refresh_token(refresh("rt-s"))
    got = await store.repo.get_refresh_token(sha("rt-a"))
    assert (got.replaced_by, got.revoked_reason) == (None, None)
    status, body = await store.exchange_refresh("cli-a", "rt-a")
    assert (status, body["error"]) == (400, "invalid_grant")
    assert active(store) == {sha("rt-s")}


async def test_a_recovery_of_a_grant_no_longer_allowed_is_refused_and_revokes_the_presented_token(store):
    await lost_rotation(store, r_over={"user_id": "usr-gone"}, s_over={"user_id": "usr-gone"})
    status, body = await store.exchange_refresh("cli-a", "rt-a")
    assert (status, body["error"], body["error_description"]) == (400, "invalid_grant", "grant no longer allowed")
    old = store.docs(REFRESH)[sha("rt-a")]
    assert (old["replaced_by"], old["revoked_reason"]) == (None, None) and old["revoked_at"] is not None
    assert len(store.docs(REFRESH)) == 2


async def test_a_recovery_asking_a_scope_of_another_resource_is_refused(store):
    await lost_rotation(store, r_over={"scopes": ["user_context", "drive_read"]})
    before = {h: dict(doc) for h, doc in store.docs(REFRESH).items()}
    status, body = await store.token(grant_type="refresh_token", client_id="cli-a", client_secret="secret-cli-a",
                                     refresh_token="rt-a", scope="drive_read")
    assert (status, body["error"]) == (400, "invalid_grant")
    assert store.docs(REFRESH) == before


async def test_a_successor_used_between_the_load_and_the_exchange_is_refused(store):
    await lost_rotation(store)
    provider = MCPSdkOAuthProvider(store.service)
    sdk_client = await provider.get_client("cli-a")
    loaded = await provider.load_refresh_token(sdk_client, "rt-a")
    assert loaded is not None and loaded.unused_successor == sha("rt-s")
    used = await store.service.rotate_refresh_token("rt-s")
    with pytest.raises(TokenError) as raised:
        await provider.exchange_refresh_token(sdk_client, loaded, [])
    assert raised.value.error == "invalid_grant"
    assert active(store) == {sha(used.refresh_token)}


async def test_a_token_loaded_active_and_rotated_before_its_exchange_is_not_recovered(store):
    # A concurrent exchange: the SDK's load saw the token active, so its exchange rotates and loses the claim.
    await store.repo.save_client(client("cli-a"))
    await store.repo.save_refresh_token(refresh())
    provider = MCPSdkOAuthProvider(store.service)
    sdk_client = await provider.get_client("cli-a")
    loaded = await provider.load_refresh_token(sdk_client, "rt-a")
    assert loaded.unused_successor is None
    won = await store.service.rotate_refresh_token("rt-a")
    with pytest.raises(TokenError):
        await provider.exchange_refresh_token(sdk_client, loaded, [])
    assert active(store) == {sha(won.refresh_token)}


async def test_a_stale_load_after_another_recovery_is_refused(store):
    await lost_rotation(store)
    provider = MCPSdkOAuthProvider(store.service)
    sdk_client = await provider.get_client("cli-a")
    first = await provider.load_refresh_token(sdk_client, "rt-a")
    second = await provider.load_refresh_token(sdk_client, "rt-a")
    recovered = await provider.exchange_refresh_token(sdk_client, first, [])
    with pytest.raises(TokenError):
        await provider.exchange_refresh_token(sdk_client, second, [])
    assert active(store) == {sha(recovered.refresh_token)}


@pytest.mark.h1_only("interfere_on_txn_read: the successor is used between the service's check and the transaction")
async def test_a_successor_used_inside_the_recovery_window_is_refused_by_the_transaction(store):
    await lost_rotation(store)
    store.db.interfere_on_txn_read(REFRESH, sha("rt-s"), {"revoked_at": NOW, "replaced_by": sha("rt-t"),
                                                          "revoked_reason": "rotated"})
    with pytest.raises(MCPInvalidGrant):
        await store.service.recover_refresh_token("rt-a", sha("rt-s"))
    assert store.docs(REFRESH)[sha("rt-a")]["replaced_by"] == sha("rt-s") and len(store.docs(REFRESH)) == 2


async def test_a_recovery_with_a_successor_the_token_does_not_name_is_refused(store):
    await lost_rotation(store)
    with pytest.raises(MCPInvalidGrant):
        await store.service.recover_refresh_token("rt-a", sha("rt-other"))
    with pytest.raises(MCPInvalidGrant):
        await store.service.recover_refresh_token("rt-unknown", sha("rt-s"))
    assert active(store) == {sha("rt-s")}


async def test_a_rotation_never_recovers_a_revoked_token(store):
    await lost_rotation(store)
    with pytest.raises(MCPInvalidGrant):
        await store.service.rotate_refresh_token("rt-a")
    assert active(store) == {sha("rt-s")}


async def test_the_recovery_transaction_writes_all_or_nothing(store):
    await lost_rotation(store)
    new = refresh("rt-n", grant_id="grant-a")
    assert await store.repo.recover_refresh_token(sha("rt-a"), sha("rt-other"), new, NOW) is False
    assert await store.repo.recover_refresh_token(sha("rt-unknown"), sha("rt-s"), new, NOW) is False
    assert await store.repo.recover_refresh_token(sha("rt-a"), sha("rt-s"), new, NOW + timedelta(days=31)) is False
    assert sha("rt-n") not in store.docs(REFRESH) and active(store) == {sha("rt-s")}
    assert await store.repo.recover_refresh_token(sha("rt-a"), sha("rt-s"), new, NOW) is True
    docs = store.docs(REFRESH)
    assert docs[sha("rt-n")] == FirestoreMCPClientRepository._refresh_to_fs(new)
    assert (docs[sha("rt-s")]["revoked_at"], docs[sha("rt-s")]["replaced_by"], docs[sha("rt-s")]["revoked_reason"]) == (
        NOW, None, "superseded_by_recovery")
    assert docs[sha("rt-a")]["replaced_by"] == sha("rt-n")
    got = await store.repo.get_refresh_token(sha("rt-s"))
    assert got.revoked_reason == RefreshRevocation.SUPERSEDED_BY_RECOVERY


async def test_of_concurrent_recoveries_of_one_token_exactly_one_commits(store):
    await lost_rotation(store)
    store.db.collection(REFRESH).yield_on_get = True      # both read R and S before either commits
    results = await asyncio.gather(
        store.repo.recover_refresh_token(sha("rt-a"), sha("rt-s"), refresh("rt-n1", grant_id="grant-a"), NOW),
        store.repo.recover_refresh_token(sha("rt-a"), sha("rt-s"), refresh("rt-n2", grant_id="grant-a"), NOW))
    assert sorted(results) == [False, True]
    winner = sha("rt-n1") if results[0] else sha("rt-n2")
    assert active(store) == {winner} and store.docs(REFRESH)[sha("rt-a")]["replaced_by"] == winner
    assert len(store.docs(REFRESH)) == 3


async def test_a_claim_whose_successor_was_never_saved_is_not_recoverable(store):
    # A crash between rotation's claim and its save leaves R naming a successor that does not exist.
    await store.repo.save_client(client("cli-a"))
    await store.repo.save_refresh_token(refresh())
    assert await store.repo.revoke_refresh_token(sha("rt-a"), replaced_by=sha("rt-never-saved")) is True
    status, body = await store.exchange_refresh("cli-a", "rt-a")
    assert (status, body["error"]) == (400, "invalid_grant")
    assert list(store.docs(REFRESH)) == [sha("rt-a")] and active(store) == set()


async def test_a_rotation_write_replayed_after_a_recovery_cannot_bring_back_the_revoked_successor(store):
    # A rotation's commit retried after it was applied: the claim re-reads the old token, finds it revoked and writes
    # nothing, so the successor a recovery revoked in between stays revoked.
    await store.repo.save_refresh_token(refresh(grant_id="grant-a"))
    successor = refresh("rt-s", grant_id="grant-a")
    assert await store.repo.rotate_refresh_token_record(sha("rt-a"), successor) is True
    assert await store.repo.recover_refresh_token(sha("rt-a"), sha("rt-s"), refresh("rt-n", grant_id="grant-a"),
                                                  NOW) is True
    revoked_successor = dict(store.docs(REFRESH)[sha("rt-s")])
    assert await store.repo.rotate_refresh_token_record(sha("rt-a"), successor) is False
    assert store.docs(REFRESH)[sha("rt-s")] == revoked_successor
    assert active(store) == {sha("rt-n")} and store.docs(REFRESH)[sha("rt-a")]["replaced_by"] == sha("rt-n")


async def test_the_claim_and_the_successor_save_are_one_commit(store):
    # The successor is created, never set: a document already under its hash fails the whole commit, so the old
    # token is not claimed either and nothing is overwritten.
    await store.repo.save_refresh_token(refresh())
    await store.repo.save_refresh_token(refresh("rt-s", revoked_at=PAST))
    before = {h: dict(doc) for h, doc in store.docs(REFRESH).items()}
    with pytest.raises(AlreadyExists):
        await store.repo.rotate_refresh_token_record(sha("rt-a"), refresh("rt-s"))
    assert store.docs(REFRESH) == before


async def test_a_rotation_record_on_an_absent_or_revoked_token_writes_nothing(store):
    await store.repo.save_refresh_token(rotated())
    before = {h: dict(doc) for h, doc in store.docs(REFRESH).items()}
    assert await store.repo.rotate_refresh_token_record(sha("rt-a"), refresh("rt-other")) is False
    assert await store.repo.rotate_refresh_token_record(sha("rt-unknown"), refresh("rt-other")) is False
    assert store.docs(REFRESH) == before


async def test_a_recovery_never_grants_more_scopes_than_the_unused_successor(store):
    # The client's retry carries no scope, so the SDK asks for the old token's scopes; the lost rotation had
    # narrowed them. The new token gets the successor's.
    await lost_rotation(store, r_over={"scopes": ["user_context", "drive_read"]})
    status, body = await store.exchange_refresh("cli-a", "rt-a")
    assert status == 200 and body["scope"] == "user_context"
    assert store.docs(REFRESH)[sha(body["refresh_token"])]["scopes"] == ["user_context"]


async def test_a_recovery_whose_scopes_do_not_bind_to_the_resource_is_refused(store):
    # Rotation binds scopes to the resource; a stored pair that does not bind (a mixed set) is refused at recovery too.
    mixed = {"scopes": ["user_context", "drive_read"]}
    await lost_rotation(store, r_over=mixed, s_over=mixed)
    before = {h: dict(doc) for h, doc in store.docs(REFRESH).items()}
    status, body = await store.exchange_refresh("cli-a", "rt-a")
    assert (status, body["error"]) == (400, "invalid_grant") and "scope" in body["error_description"]
    assert store.docs(REFRESH) == before
