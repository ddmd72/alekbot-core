"""The voice MCP token kind at both MCP resources (LELIK_VOICE_MCP_RFC §5.3-§5.4, §8 "Result cap", §11 S1).

- Routing: the facts provider (`MCPSdkOAuthProvider.load_access_token`) and the drive verifier
  (`DriveTokenVerifier.verify_token`) send a `voice-mcp` kid to the voice verifier only and anything else to the OAuth
  verifier only; each rejects the other's tokens, on key, type and audience, and a forged kid. The facts resource has
  no voice token since the RFC §2 amendment (2026-11-10): every voice token is refused there.
- The facts tool over HTTP: every voice token gets 401; an OAuth call logs as before.
- The drive tools over HTTP on the production drive services (`drive_mcp_access_world`): the tools claim (neutral
  refusal, no read), the audience left unset (connector access "Nothing" still sees chat's view), the voice cap.

Real services throughout (`tests/support/voice_mcp_kit.py`); the memory search agent is a recording fake.
"""
import json
import logging
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any, List

import httpx
import pytest

from src.adapters.firestore_mcp_client_repository import FirestoreMCPClientRepository
from src.composition import drive_mcp_setup
from src.composition.drive_mcp_setup import DriveTokenVerifier, build_drive_mcp_app
from src.composition.mcp_sdk_oauth_provider import MCPSdkOAuthProvider
from src.composition.mcp_setup import SCOPE_OF, build_mcp_components
from src.domain import drive_connector_contract as c
from src.domain.drive_connector_access import ConnectorAccess
from src.domain.mcp import MCPRefreshToken
from src.domain.mcp_resource import MCPResource
from src.domain.entities import FactEntity, FactType
from src.domain.fact_search_result import PhraseSearchResult
from src.domain.voice_mcp_token import VOICE_MCP_KID, VOICE_RESULT_MAX_CHARS, McpTokenKind
from tests.support.aes_gcm_cipher import AesGcmTestCipher
from tests.support.drive_connector_texts import marker
from tests.support.firestore_eval import EvalDb
from tests.support.voice_mcp_kit import (
    ACCOUNT,
    AUTH_CONFIG,
    DRIVE_URI,
    FACTS_URI,
    OAUTH_SECRET,
    TICKET,
    USER,
    VOICE_KEY,
    Kit,
    resign,
)

from .drive_mcp_access_world import NEUTRAL, PLAN_TEXT, World
from tests.support.effective_config import resolving

MCP_HEADERS = {"Accept": "application/json, text/event-stream"}
QUERY = "gate remotes"
FACT = "Garage space 14 behind 12 Oak Street"
NEED = "Which gate remotes the user has"


@pytest.fixture
async def kit() -> Kit:
    return Kit()


@pytest.fixture
async def tokens(kit):
    return await kit.voice.mint(TICKET, USER, ACCOUNT)


def _facts_provider(kit: Kit, voice: Any = "kit") -> MCPSdkOAuthProvider:
    return MCPSdkOAuthProvider(kit.oauth, kit.voice if voice == "kit" else voice)


def _drive_verifier(kit: Kit, voice: Any = "kit") -> DriveTokenVerifier:
    return DriveTokenVerifier(kit.oauth, DRIVE_URI, kit.voice if voice == "kit" else voice)


# ----------------------------------------------------------------------------- routing and cross-rejection


def _aimed_at_facts(tokens) -> str:
    """The call's voice token re-signed with the voice key for the facts audience, scope and tool: the shape a facts
    voice token had before the RFC §2 amendment (2026-11-10)."""
    return resign(tokens.drive, VOICE_KEY, aud=f"voice:{FACTS_URI}", scope="user_context", tools=["get_user_context"])


class TestFactsResourceRouting:
    async def test_no_voice_token_loads_here_even_one_aimed_at_the_facts_audience(self, kit, tokens):
        assert await _facts_provider(kit).load_access_token(_aimed_at_facts(tokens)) is None

    async def test_an_oauth_token_loads_as_the_oauth_kind_and_reads_no_record(self, kit):
        loaded = await _facts_provider(kit).load_access_token(kit.oauth_token(MCPResource.FACTS))
        assert (loaded.kind, loaded.tools, loaded.user_id) == (McpTokenKind.OAUTH, None, USER)
        assert kit.store.reads == []

    async def test_the_drive_voice_token_is_refused_here(self, kit, tokens):
        assert await _facts_provider(kit).load_access_token(tokens.drive) is None

    async def test_a_voice_signed_token_shaped_as_oauth_is_refused(self, kit, tokens):
        """No voice kid, OAuth type and audience: it reaches the OAuth verifier, which refuses the key."""
        disguised = resign(tokens.drive, VOICE_KEY, header={}, type="mcp_access", aud=FACTS_URI, client_id="c")
        assert await _facts_provider(kit).load_access_token(disguised) is None

    async def test_an_oauth_token_with_a_forged_voice_kid_is_refused(self, kit):
        forged = resign(kit.oauth_token(MCPResource.FACTS), OAUTH_SECRET, header={"kid": VOICE_MCP_KID})
        assert await _facts_provider(kit).load_access_token(forged) is None

    async def test_an_oauth_signed_token_shaped_as_voice_is_refused(self, kit, tokens):
        disguised = resign(_aimed_at_facts(tokens), OAUTH_SECRET)
        assert await _facts_provider(kit).load_access_token(disguised) is None

    async def test_a_voice_token_with_the_voice_kid_removed_is_refused_by_the_oauth_verifier(self, kit, tokens):
        stripped = resign(_aimed_at_facts(tokens), VOICE_KEY, header={})
        assert await _facts_provider(kit).load_access_token(stripped) is None

    async def test_without_a_voice_service_every_voice_token_is_refused(self, kit, tokens):
        assert await _facts_provider(kit, voice=None).load_access_token(_aimed_at_facts(tokens)) is None


class TestDriveResourceRouting:
    async def test_a_voice_token_verifies_as_the_voice_kind(self, kit, tokens):
        loaded = await _drive_verifier(kit).verify_token(tokens.drive)
        assert (loaded.kind, loaded.tools) == (McpTokenKind.VOICE, ["search_drive", "find_passages", "read_passages"])

    async def test_an_oauth_token_verifies_as_the_oauth_kind_and_reads_no_record(self, kit):
        loaded = await _drive_verifier(kit).verify_token(kit.oauth_token(MCPResource.DRIVE))
        assert (loaded.kind, loaded.tools, loaded.grant_id) == (McpTokenKind.OAUTH, None, "g-1")
        assert kit.store.reads == []

    async def test_a_voice_token_aimed_at_the_facts_audience_is_refused_here(self, kit, tokens):
        assert await _drive_verifier(kit).verify_token(_aimed_at_facts(tokens)) is None

    async def test_a_voice_signed_token_shaped_as_oauth_is_refused(self, kit, tokens):
        disguised = resign(tokens.drive, VOICE_KEY, header={}, type="mcp_access", aud=DRIVE_URI, client_id="c")
        assert await _drive_verifier(kit).verify_token(disguised) is None

    async def test_an_oauth_token_with_a_forged_voice_kid_is_refused(self, kit):
        forged = resign(kit.oauth_token(MCPResource.DRIVE), OAUTH_SECRET, header={"kid": VOICE_MCP_KID})
        assert await _drive_verifier(kit).verify_token(forged) is None

    async def test_an_oauth_signed_token_shaped_as_voice_is_refused(self, kit, tokens):
        assert await _drive_verifier(kit).verify_token(resign(tokens.drive, OAUTH_SECRET)) is None

    async def test_without_a_voice_service_every_voice_token_is_refused(self, kit, tokens):
        assert await _drive_verifier(kit, voice=None).verify_token(tokens.drive) is None

    async def test_after_revoke_the_token_is_refused(self, kit, tokens):
        await kit.voice.revoke(TICKET)
        assert await _drive_verifier(kit).verify_token(tokens.drive) is None


# ----------------------------------------------------------------------------- the facts tool over HTTP


class RecordingSearch:
    """The user's memory search agent: serves the kit's account, answers `facts`, records every phrase it was asked."""

    account_id = ACCOUNT

    def __init__(self, facts: List[FactEntity]) -> None:
        self.facts = facts
        self.queries: List[str] = []

    async def search_facts(self, queries: List[str], *, path: str, need: str = "") -> PhraseSearchResult:
        self.queries.extend(queries)
        return PhraseSearchResult(tuple(self.facts), tuple(() for _ in self.facts))


FACTS_AUTH = SimpleNamespace(mcp_resource_uri=FACTS_URI, oauth_session_secret=OAUTH_SECRET, mcp_access_token_ttl=3600,
                             mcp_refresh_token_ttl=2592000, mcp_auth_code_ttl=600, mcp_consent_request_ttl=600)
ENV = SimpleNamespace(mcp_oauth_clients_collection="c", mcp_auth_codes_collection="a", mcp_refresh_tokens_collection="r")


class FactsApp:
    def __init__(self, kit: Kit, facts: List[FactEntity]) -> None:
        self.search = RecordingSearch(facts)

        async def memory_search(user_id: str) -> RecordingSearch:
            return self.search

        self.db = EvalDb()
        components = build_mcp_components(
            db_client=self.db, env_config=ENV, auth_config=FACTS_AUTH, memory_search=memory_search,
            cipher=AesGcmTestCipher(), digest_key=bytes(range(32)), user_repo=kit.user_repo,
            whitelist_repo=kit.whitelist_repo, effective_config=resolving(kit.user_repo))
        # the components' own authorization service signs with the same OAuth secret as the kit's
        self.app = components.fastmcp

    async def grant(self, grant_id: str = "g-1") -> None:
        """Stores the active refresh token of the kit's OAuth grant: the facts tool re-checks the grant on every call."""
        repo = FirestoreMCPClientRepository(self.db, ENV, cipher=AesGcmTestCipher(), digest_key=bytes(range(32)))
        await repo.save_refresh_token(MCPRefreshToken(
            token_hash="h-1", client_id="client-1", user_id=USER, account_id=ACCOUNT, scopes=[SCOPE_OF[MCPResource.FACTS]],
            resource=FACTS_URI, expires_at=datetime.now(timezone.utc) + timedelta(days=1), grant_id=grant_id))

    async def call(self, token: str) -> httpx.Response:
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {"name": "get_user_context", "arguments": {"queries": [QUERY], "need": NEED}}}
        transport = httpx.ASGITransport(app=self.app.streamable_http_app(), raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="https://mcp.example.test") as http:
            async with self.app.session_manager.run():
                return await http.post("/mcp", json=body, headers={**MCP_HEADERS, "Authorization": f"Bearer {token}"})


def _text(resp: httpx.Response) -> str:
    assert resp.status_code == 200, resp.text
    data = next(line[len("data: "):] for line in resp.text.splitlines() if line.startswith("data: ")) \
        if resp.headers["content-type"].startswith("text/event-stream") else resp.text
    return json.loads(data)["result"]["content"][0]["text"]


def _fact(i: int, content: str = FACT) -> FactEntity:
    return FactEntity(id=f"f{i}", account_id=ACCOUNT, created_by_user_id=USER, lineage_id=f"l{i}", text=content,
                      type=FactType.STATE, primary_domain="home")


class TestFactsTool:
    async def test_the_drive_voice_token_gets_401(self, kit, tokens):
        app = FactsApp(kit, [_fact(1)])
        assert (await app.call(tokens.drive)).status_code == 401
        assert app.search.queries == []

    async def test_a_voice_token_aimed_at_the_facts_audience_gets_401(self, kit, tokens):
        app = FactsApp(kit, [_fact(1)])
        assert (await app.call(_aimed_at_facts(tokens))).status_code == 401
        assert app.search.queries == []

    async def test_an_oauth_call_logs_as_before(self, kit, caplog):
        caplog.set_level(logging.DEBUG)
        app = FactsApp(kit, [_fact(1)])
        await app.grant()
        await app.call(kit.oauth_token(MCPResource.FACTS))
        lines = [r.getMessage() for r in caplog.records if "MCP get_user_context" in r.getMessage()]
        assert f"queries=1 lengths=[{len(QUERY)}]" in lines[0] and not any("client=voice" in line for line in lines)


# ----------------------------------------------------------------------------- the drive tools over HTTP


async def _drive_call(w: World, kit: Kit, token: str, name: str, **arguments: Any) -> str:
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}}
    app = build_drive_mcp_app(authorization_service=kit.oauth, auth_config=AUTH_CONFIG, tools=w.tools,
                              voice_tokens=kit.voice)
    transport = httpx.ASGITransport(app=app.streamable_http_app(), raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="https://mcp.example.test") as http:
        async with app.session_manager.run():
            resp = await http.post("/drive-mcp", json=body, headers={**MCP_HEADERS, "Authorization": f"Bearer {token}"})
    return _text(resp)


@pytest.fixture
async def drive_world():
    """The access world's drive (user `u`) with connector access "Nothing", and a kit that allows `u`."""
    w = await World().build(connector=None)
    kit = Kit(users=("u",))
    tokens = await kit.voice.mint(TICKET, "u", "acc-1")
    return w, kit, tokens


class TestDriveTools:
    async def test_a_voice_token_sees_what_chat_sees_with_connector_access_nothing(self, drive_world):
        w, kit, tokens = drive_world
        search = await _drive_call(w, kit, tokens.drive, "search_drive", query="Tom's plan")
        passages = await _drive_call(w, kit, tokens.drive, "find_passages", question="What happens after the review?")
        read = await _drive_call(w, kit, tokens.drive, "read_passages", file_ref=w.ref(w.plan), passages="from 1")
        assert w.plan_path in search
        assert PLAN_TEXT in passages and PLAN_TEXT in read

    async def test_an_oauth_token_runs_under_the_connector_audience(self, drive_world):
        w, kit, _ = drive_world
        token = kit.oauth_token(MCPResource.DRIVE, user_id="u")
        search = await _drive_call(w, kit, token, "search_drive", query="Tom's plan")
        read = await _drive_call(w, kit, token, "read_passages", file_ref=w.ref(w.plan), passages="from 1")
        note = await _drive_call(w, kit, token, "get_note", item_ref=w.ref(w.plan))
        assert w.plan_path not in search and PLAN_TEXT not in read
        assert read.split("\n") == NEUTRAL and note.split("\n") == NEUTRAL
        assert w.notes.audiences == []          # refused by the connector's access before the note store

    @pytest.mark.parametrize("name, arguments", [
        pytest.param("open_drive_file", {"file_ref": "drive:a1:x"}, id="open"),
        pytest.param("list_folder", {"folder": "/"}, id="list"),
        pytest.param("get_note", {"item_ref": "drive:a1:x"}, id="note"),
        pytest.param("get_download_link", {"file_ref": "drive:a1:x"}, id="link"),
    ])
    async def test_a_tool_outside_the_claim_is_the_neutral_refusal_with_no_read(self, drive_world, name, arguments):
        w, kit, tokens = drive_world
        if "file_ref" in arguments or "item_ref" in arguments:
            arguments = {k: w.ref(w.plan) for k in arguments}
        text = await _drive_call(w, kit, tokens.drive, name, **arguments)
        assert text.split("\n") == NEUTRAL
        assert w.conversion.opened == [] and w.notes.reads == []

    async def test_a_voice_token_aimed_at_the_facts_audience_gets_401_on_the_drive(self, drive_world):
        w, kit, tokens = drive_world
        app = build_drive_mcp_app(authorization_service=kit.oauth, auth_config=AUTH_CONFIG, tools=w.tools,
                                  voice_tokens=kit.voice)
        transport = httpx.ASGITransport(app=app.streamable_http_app(), raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="https://mcp.example.test") as http:
            async with app.session_manager.run():
                resp = await http.post("/drive-mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                                       headers={**MCP_HEADERS, "Authorization": f"Bearer {_aimed_at_facts(tokens)}"})
        assert resp.status_code == 401

    async def test_a_voice_result_is_cut_at_the_voice_cap_by_token_kind(self, drive_world, monkeypatch):
        w, kit, tokens = drive_world
        whole = await World().build(connector=ConnectorAccess.whole_drive())
        oauth_token = kit.oauth_token(MCPResource.DRIVE, user_id="u")
        args = {"file_ref": w.ref(w.plan), "passages": "from 1"}
        uncut = await _drive_call(w, kit, tokens.drive, "read_passages", **args)
        assert len(uncut) > 120 and not uncut.endswith(marker(c.OVER_SIZE))
        monkeypatch.setattr(drive_mcp_setup, "VOICE_RESULT_MAX_CHARS", 120)
        voice = await _drive_call(w, kit, tokens.drive, "read_passages", **args)
        oauth = await _drive_call(whole, kit, oauth_token, "read_passages", file_ref=whole.ref(whole.plan),
                                  passages="from 1")
        assert len(voice) <= 120 and voice.endswith(marker(c.OVER_SIZE))
        assert PLAN_TEXT in oauth and len(oauth) > 120 and not oauth.endswith(marker(c.OVER_SIZE))

    async def test_a_voice_call_logs_client_voice_and_no_token(self, drive_world, caplog):
        w, kit, tokens = drive_world
        caplog.set_level(logging.DEBUG)
        await _drive_call(w, kit, tokens.drive, "search_drive", query="Tom's plan")
        lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("[DriveMCP] tool=search_drive")]
        assert len(lines) == 1 and lines[0].endswith(" client=voice")
        everything = "\n".join(r.getMessage() for r in caplog.records)
        assert tokens.drive not in everything and tokens.drive.split(".")[2] not in everything
        assert "Tom's plan" not in everything


def test_the_voice_cap_is_the_rfc_starting_point():
    assert VOICE_RESULT_MAX_CHARS == 8000 and drive_mcp_setup.RESULT_MAX_CHARS == 100_000



class TestGrantRecheckSkipsVoice:
    """The drive's grant re-check covers OAuth tokens only: a voice token has its own lifetime and revocation."""

    async def test_a_revoked_oauth_grant_is_refused_while_a_voice_call_reads(self, drive_world):
        w, kit, tokens = drive_world

        async def revoked(user_id, grant_id):
            return False

        kit.oauth.grant_allowed = revoked
        oauth = await _drive_call(w, kit, kit.oauth_token(MCPResource.DRIVE, user_id="u"), "search_drive",
                                  query="Tom's plan")
        voice = await _drive_call(w, kit, tokens.drive, "search_drive", query="Tom's plan")
        assert oauth.split("\n") == NEUTRAL and w.plan_path not in oauth
        assert w.plan_path in voice
