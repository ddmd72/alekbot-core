"""The claude.ai / voice connector tool `get_user_context` on `queries` (fact profile RFC §5.4, §6 row 10).

The tool takes one to four English phrases and answers through the user's memory search agent. The agent here is a
fake that records what it was asked; its own search is tested with the agent.
"""

import json
from datetime import datetime, timezone
from typing import Any, List, Optional

import pytest
from mcp.server.fastmcp.exceptions import ToolError
from unittest.mock import MagicMock

from src.domain.fact_search_result import PhraseSearchResult
from src.composition.mcp_sdk_oauth_provider import AlekAccessToken
from src.composition.mcp_setup import build_mcp_components
from src.domain.entities import FactEntity, FactType
from src.domain.memory_search_format import RESULT_EXPLANATION
from src.domain.memory_search_texts import QUERIES_FIELD_TEXT
from src.composition.mcp_setup import FACTS_TOOL
from src.domain.mcp_resource import MCPResource
from src.domain.voice_mcp_token import McpTokenKind
from tests.support.aes_gcm_cipher import AesGcmTestCipher
from tests.support.mcp_gate_fakes import allowing_repos
from tests.support.effective_config import resolving

_RESOURCE_URI = "https://mcp.example.test/mcp"
_NO_QUERIES = "No search phrases supplied. Pass one to four English phrases as queries, most important first."


def _fact(content: str, *, primary: Optional[str] = None, points: Optional[list] = None, account: str = "acc-1",
          **stored: Any) -> FactEntity:
    """`stored` holds extra keys of the stored document (e.g. the old `domain`), loaded as a stored document is."""
    return FactEntity(
        id=f"f-{abs(hash(content)) % 10_000}", account_id=account, created_by_user_id="user-1", lineage_id="l",
        text=content, type=FactType.EVENT, primary_domain=primary, time_points=points, **stored,
    )


class FakeMemoryAgent:
    """What the connector needs of a FactsMemoryAgent: a tenant and `search_facts`."""

    def __init__(self, facts: List[FactEntity], account_id: str = "acc-1"):
        self.facts = facts
        self.account_id = account_id
        self.calls: list = []

    async def search_facts(self, queries, *, path, need=""):
        self.calls.append((list(queries), path))
        return PhraseSearchResult(tuple(self.facts), tuple(() for _ in self.facts))


class Resolver:
    """The `memory_search` callable: records the user it was asked for."""

    def __init__(self, agent):
        self.agent = agent
        self.users: list = []

    async def __call__(self, user_id):
        self.users.append(user_id)
        return self.agent


async def _granted(user_id, grant_id):
    return True


def _components(resolver):
    components = _build_components(resolver)
    components.authorization_service.grant_allowed = _granted   # the grant re-check is tested on its own
    return components


def _build_components(resolver):
    return build_mcp_components(
        db_client=MagicMock(), env_config=MagicMock(), auth_config=_auth_config(), memory_search=resolver,
        cipher=AesGcmTestCipher(), digest_key=bytes(range(32)),
        user_repo=allowing_repos("u1")[0], whitelist_repo=allowing_repos("u1")[1],
        effective_config=resolving(allowing_repos("u1")[0]),
    )


def _auth_config() -> MagicMock:
    cfg = MagicMock()
    cfg.mcp_resource_uri = _RESOURCE_URI
    cfg.oauth_session_secret = "x" * 48
    cfg.mcp_access_token_ttl = 3600
    cfg.mcp_refresh_token_ttl = 2592000
    cfg.mcp_auth_code_ttl = 600
    cfg.mcp_consent_request_ttl = 600
    return cfg


def _ctx(kind=McpTokenKind.OAUTH, tools=None, user="user-1", account="acc-1"):
    token = AlekAccessToken(
        token="jwt", client_id="mcp-test", scopes=["user_context"], expires_at=4102444800, resource=_RESOURCE_URI,
        user_id=user, account_id=account, kind=kind, tools=tools,
    )
    ctx = MagicMock()
    ctx.request_context.request.user.access_token = token
    return ctx


def _setup(facts=(), agent_account="acc-1"):
    agent = FakeMemoryAgent(list(facts), account_id=agent_account)
    resolver = Resolver(agent)
    components = _components(resolver)
    return components.fastmcp._tool_manager.get_tool(FACTS_TOOL), agent, resolver, components


class TestSchema:
    async def test_exactly_two_parameters_queries_with_the_shared_text_and_need_with_its_own(self):
        from src.composition.facts_tool_setup import NEED_FIELD_TEXT
        _, _, _, components = _setup()
        tool = next(t for t in await components.fastmcp.list_tools() if t.name == FACTS_TOOL)
        props = tool.inputSchema["properties"]
        assert list(props) == ["queries", "need"]
        assert props["queries"]["type"] == "array"
        assert props["queries"]["items"] == {"type": "string"}
        assert props["queries"]["description"] == QUERIES_FIELD_TEXT
        assert props["need"]["type"] == "string"
        assert props["need"]["description"] == NEED_FIELD_TEXT
        assert tool.inputSchema["required"] == ["queries", "need"]
        assert "anyOf" not in json.dumps(tool.inputSchema)


class TestInput:
    async def test_a_json_encoded_array_is_accepted(self):
        tool, agent, _, _ = _setup()
        await tool.run({"need": "What Alex's 2015 Skoda Fabia needs next", "queries": json.dumps(["Clara Moreira passport expiry", "Alex passport"])}, context=_ctx())
        assert agent.calls == [(["Clara Moreira passport expiry", "Alex passport"], "connector")]

    async def test_a_single_string_is_accepted(self):
        tool, agent, _, _ = _setup()
        await tool.run({"need": "What Alex's 2015 Skoda Fabia needs next", "queries": "Alex owns a 2015 Skoda Fabia"}, context=_ctx())
        assert agent.calls == [(["Alex owns a 2015 Skoda Fabia"], "connector")]

    async def test_five_phrases_search_four_and_log_the_dropped_one(self, monkeypatch):
        tool, agent, _, _ = _setup()
        lines: list = []
        monkeypatch.setattr("src.composition.mcp_setup.logger.info", lambda m, *a, **k: lines.append(m))
        await tool.run({"need": "What Alex's 2015 Skoda Fabia needs next", "queries": ["a1", "b2", "c3", "d4", "e5"]}, context=_ctx())
        assert agent.calls[0][0] == ["a1", "b2", "c3", "d4"]
        search_line = next(m for m in lines if "queries=" in m)
        assert "dropped=1" in search_line and "queries=4 lengths=[2, 2, 2, 2]" in search_line

    async def test_nothing_usable_is_the_one_rejection_and_nothing_is_searched(self):
        tool, agent, resolver, _ = _setup()
        for empty in ([], ["", "  "], None, ""):
            with pytest.raises(ToolError) as err:
                await tool.run({"need": "What Alex's 2015 Skoda Fabia needs next", "queries": empty}, context=_ctx())
            assert _NO_QUERIES in str(err.value)
        assert agent.calls == [] and resolver.users == []


class TestAgentCall:
    async def test_the_agent_is_asked_for_the_tokens_user_with_the_phrases_in_order(self):
        tool, agent, resolver, _ = _setup()
        await tool.run({"need": "What Alex's 2015 Skoda Fabia needs next", "queries": ["car service date", "Alex car"]}, context=_ctx(user="user-7"))
        assert resolver.users == ["user-7"]
        assert agent.calls == [(["car service date", "Alex car"], "connector")]

    async def test_another_tenants_agent_is_refused_and_logged(self, monkeypatch):
        tool, agent, _, _ = _setup(facts=[_fact("secret", account="acc-2")], agent_account="acc-2")
        warnings: list = []
        monkeypatch.setattr("src.composition.mcp_setup.logger.warning", lambda m, *a, **k: warnings.append(m))
        with pytest.raises(ToolError) as err:
            await tool.run({"need": "What Alex's 2015 Skoda Fabia needs next", "queries": ["car"]}, context=_ctx(account="acc-1"))
        assert "not available for this account" in str(err.value)
        assert agent.calls == []
        assert any("another account" in w for w in warnings)

    async def test_no_agent_for_the_user_is_refused(self):
        tool, _, resolver, _ = _setup()
        resolver.agent = None
        with pytest.raises(ToolError) as err:
            await tool.run({"need": "What Alex's 2015 Skoda Fabia needs next", "queries": ["car"]}, context=_ctx())
        assert "Memory search is not available for this account." in str(err.value)


class TestResult:
    async def test_facts_are_flat_in_fused_order_each_headed_by_the_english_label_of_its_primary_domain_with_when(
            self):
        # One result format for the connector and the memory agent (owner, 2026-11-10): no domain sections, the
        # agent's fused order kept, the domain label and the `when` part on each fact's first line.
        recorded = datetime(2026, 11, 6, 9, 0, tzinfo=timezone.utc)
        facts = [
            _fact("Alex owns a 2015 Skoda Fabia", primary="transport"),
            _fact("Clara Moreira's passport is valid until 2026-12-09", primary="state_law",
                  points=[{"from": "2026-12-09"}]),
            _fact("Car service on 2026-11-05", primary="transport", points=[{"from": "2026-11-05"}]),
        ]
        facts = [f.model_copy(update={"reported_date": recorded}) for f in facts]
        tool, _, _, _ = _setup(facts)
        out = await tool.run({"need": "What Alex's 2015 Skoda Fabia needs next", "queries": ["passport", "car"]}, context=_ctx())
        assert out == (
            f"{RESULT_EXPLANATION}\n"
            'q1 "passport": 0 found\n'
            'q2 "car": 0 found\n'
            "\n"
            "Transport | recorded 2026-11-06\n"
            "Alex owns a 2015 Skoda Fabia\n"
            "---\n"
            "State & law | when: 2026-12-09 | recorded 2026-11-06\n"
            "Clara Moreira's passport is valid until 2026-12-09\n"
            "---\n"
            "Transport | when: 2026-11-05 | recorded 2026-11-06\n"
            "Car service on 2026-11-05"
        )
        assert "## " not in out

    async def test_a_fact_without_a_primary_domain_is_general_even_with_an_old_domain_stored(self):
        # Reviewer edit (fact profile PR 13): was ..._falls_back_to_its_old_domain_then_general; the connector's fallback
        # to the old domain is gone, so a fact still carrying one in its document shows as general like any unprofiled
        # fact.
        facts = [_fact("Alex owns a 2015 Skoda Fabia", domain="possession"), _fact("Car service on 2026-11-05")]
        tool, _, _, _ = _setup(facts)
        out = await tool.run({"need": "What Alex's 2015 Skoda Fabia needs next", "queries": ["car"]}, context=_ctx())
        blocks = out.split("\n\n", 1)[1].split("\n---\n")
        assert [b.splitlines()[0].split(" | ")[0] for b in blocks] == ["general", "general"]
        assert [b.splitlines()[1] for b in blocks] == ["Alex owns a 2015 Skoda Fabia", "Car service on 2026-11-05"]
        assert "score" not in out

    async def test_an_empty_result_says_no_records_matched(self):
        tool, _, _, _ = _setup([])
        assert await tool.run({"need": "What Alex's 2015 Skoda Fabia needs next", "queries": ["car"]}, context=_ctx()) == "No records matched."


class TestAccountLock:
    """An access token issued before the account lock (CABINET_DEVICE_SESSIONS_RFC §7.8) still verifies; the stored user,
    read fresh at the call, refuses it with the tool error, and nothing is searched."""

    async def _tool(self):
        from tests.support.locked_user import AlexStore
        from tests.support.mcp_gate_fakes import FakeWhitelistRepo
        store = await AlexStore().seed()
        agent = FakeMemoryAgent([_fact("Alex owns a 2015 Skoda Fabia")], account_id="acct-alex")
        resolver = Resolver(agent)
        components = build_mcp_components(
            db_client=MagicMock(), env_config=MagicMock(), auth_config=_auth_config(), memory_search=resolver,
            cipher=AesGcmTestCipher(), digest_key=bytes(range(32)), user_repo=store.users,
            whitelist_repo=FakeWhitelistRepo(), effective_config=resolving(store.users))
        components.authorization_service.grant_allowed = _granted   # the grant re-check is tested on its own
        return components.fastmcp._tool_manager.get_tool(FACTS_TOOL), agent, store

    async def test_a_locked_users_call_is_the_lock_tool_error_and_searches_nothing(self):
        from src.domain.mcp import ACCOUNT_LOCKED_TOOL_ERROR
        tool, agent, store = await self._tool()
        ctx = _ctx(user="user-alex", account="acct-alex")
        await tool.run({"need": "What Alex's 2015 Skoda Fabia needs next", "queries": ["car"]}, context=ctx)
        assert len(agent.calls) == 1

        await store.lock()

        with pytest.raises(ToolError) as err:
            await tool.run({"need": "What Alex's 2015 Skoda Fabia needs next", "queries": ["car"]}, context=ctx)
        assert ACCOUNT_LOCKED_TOOL_ERROR in str(err.value)
        assert len(agent.calls) == 1


def _ctx_with_grant(grant_id, kind=McpTokenKind.OAUTH, tools=None):
    ctx = _ctx(kind=kind, tools=tools)
    ctx.request_context.request.user.access_token.grant_id = grant_id
    return ctx


class TestGrantRecheck:
    """The grant is re-checked on every call, as the tasks and inbox apps do: a grant revoked in the Cabinet is refused
    while its access token has not expired. A voice token is no OAuth grant and is not checked."""

    @staticmethod
    def _deny(components, asked=None):
        async def denied(user_id, grant_id):
            if asked is not None:
                asked.append((user_id, grant_id))
            return False

        components.authorization_service.grant_allowed = denied

    async def test_a_revoked_grant_is_refused_and_nothing_is_searched(self):
        from src.domain.mcp import GRANT_REFUSED_TOOL_ERROR
        tool, agent, resolver, components = _setup()
        asked: list = []
        self._deny(components, asked)
        with pytest.raises(ToolError) as err:
            await tool.run({"need": "What Alex's 2015 Skoda Fabia needs next", "queries": ["car"]}, context=_ctx_with_grant("grant-1"))
        assert GRANT_REFUSED_TOOL_ERROR in str(err.value)
        assert asked == [("user-1", "grant-1")]
        assert agent.calls == [] and resolver.users == []

    async def test_an_allowed_grant_searches(self):
        tool, agent, _, components = _setup()
        asked: list = []

        async def allowed(user_id, grant_id):
            asked.append((user_id, grant_id))
            return True

        components.authorization_service.grant_allowed = allowed
        await tool.run({"need": "What Alex's 2015 Skoda Fabia needs next", "queries": ["car"]}, context=_ctx_with_grant("grant-1"))
        assert asked == [("user-1", "grant-1")] and len(agent.calls) == 1

    async def test_a_voice_token_is_not_checked_against_a_grant(self):
        tool, agent, _, components = _setup()
        self._deny(components)
        await tool.run({"need": "What Alex's 2015 Skoda Fabia needs next", "queries": ["car"]}, context=_ctx_with_grant(None, kind=McpTokenKind.VOICE, tools=[FACTS_TOOL]))
        assert len(agent.calls) == 1

    async def test_the_verified_oauth_token_carries_its_grant_id(self):
        from src.composition.mcp_sdk_oauth_provider import MCPSdkOAuthProvider
        from tests.support.voice_mcp_kit import Kit
        kit = Kit()
        token = kit.oauth.verify_access_token(
            kit.oauth_token(MCPResource.FACTS), resource=None)
        assert token is not None and token.grant_id == "g-1"
        loaded = await MCPSdkOAuthProvider(kit.oauth, kit.voice).load_access_token(kit.oauth_token(MCPResource.FACTS))
        assert loaded is not None and loaded.grant_id == "g-1"


class TestTypeOnlyFailures:
    async def test_a_failing_search_answers_the_type_only(self):
        words = "Alex owns a 2015 Skoda Fabia"

        async def boom(user_id):
            raise RuntimeError(f"store down while reading {words}")

        tool = _components(boom).fastmcp._tool_manager.get_tool(FACTS_TOOL)
        with pytest.raises(ToolError) as err:
            await tool.run({"need": "What Alex's 2015 Skoda Fabia needs next", "queries": [words]}, context=_ctx())
        assert "RuntimeError" in str(err.value) and words not in str(err.value)

    async def test_a_failing_grant_check_answers_the_type_only(self):
        tool, agent, _, components = _setup()
        words = "Alex owns a 2015 Skoda Fabia"

        async def boom(user_id, grant_id):
            raise RuntimeError(f"store down while reading {words}")

        components.authorization_service.grant_allowed = boom
        with pytest.raises(ToolError) as err:
            await tool.run({"need": "What Alex's 2015 Skoda Fabia needs next", "queries": [words]}, context=_ctx_with_grant("grant-1"))
        assert "RuntimeError" in str(err.value) and words not in str(err.value)
        assert agent.calls == []


class TestLog:
    async def test_the_search_line_carries_counts_and_lengths_never_the_phrases(self, caplog):
        import logging
        caplog.set_level(logging.DEBUG)
        words = "Alex owns a 2015 Skoda Fabia"
        tool, _, _, _ = _setup()
        await tool.run({"need": "What Alex's 2015 Skoda Fabia needs next", "queries": [words, "car"]}, context=_ctx())
        line = next(r.getMessage() for r in caplog.records if r.getMessage().startswith("🔎 MCP get_user_context"))
        assert "queries=2" in line and f"lengths={[len(words), 3]}" in line
        assert words not in "\n".join(r.getMessage() for r in caplog.records)


# ------------------------------------------------------------------------------------------------ the need
# (MEMORY_SEARCH_RANKING_RFC §3.5) The need orders the result; a call without one is refused (no compatibility).

NEED = "When the next inspection of Alex's 2015 Skoda Fabia is due"


class NeedRecordingAgent(FakeMemoryAgent):
    async def search_facts(self, queries, *, path, need=""):
        self.calls.append((list(queries), path, need))
        return PhraseSearchResult((), ())


def _need_setup():
    agent = NeedRecordingAgent([])
    resolver = Resolver(agent)
    return _components(resolver).fastmcp._tool_manager.get_tool(FACTS_TOOL), agent, resolver


class TestNeed:
    async def test_need_is_a_required_plain_string_with_the_field_text(self):
        from src.composition.facts_tool_setup import NEED_FIELD_TEXT
        _, _, _, components = _setup()
        tool = next(t for t in await components.fastmcp.list_tools() if t.name == FACTS_TOOL)
        assert "need" in tool.inputSchema["required"]
        assert tool.inputSchema["properties"]["need"] == {"description": NEED_FIELD_TEXT, "title": "Need",
                                                          "type": "string"}
        assert NEED_FIELD_TEXT == (
            "The user's question or the task this search serves, in one sentence, in the user's own words where you "
            "have them. The queries find candidate facts; this sentence decides their order, so the facts that answer "
            "it come first and the facts on its subject follow. Cover every subject your queries search for. Make it "
            "self-contained: the ranking does not see your conversation, so name what 'it', 'he' or 'there' stands for.")

    async def test_the_need_reaches_the_agent_with_the_phrases(self):
        tool, agent, _ = _need_setup()
        await tool.run({"queries": ["Skoda Fabia inspection at Centro de Inspeção Exemplo"], "need": NEED}, context=_ctx())
        assert agent.calls == [(["Skoda Fabia inspection at Centro de Inspeção Exemplo"], "connector", NEED)]

    @pytest.mark.parametrize("blank", ["", "   ", "\n"])
    async def test_a_blank_need_is_refused_in_one_line_and_nothing_is_searched(self, blank):
        tool, agent, resolver = _need_setup()
        with pytest.raises(ToolError) as err:
            await tool.run({"queries": ["Skoda Fabia inspection"], "need": blank}, context=_ctx())
        assert "No need supplied" in str(err.value) and "\n" not in str(err.value)
        assert agent.calls == [] and resolver.users == []

    async def test_a_call_without_a_need_is_refused_and_nothing_is_searched(self):
        tool, agent, resolver = _need_setup()
        with pytest.raises(ToolError, match="need"):
            await tool.run({"queries": ["Skoda Fabia inspection"]}, context=_ctx())
        assert agent.calls == [] and resolver.users == []
