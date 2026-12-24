"""ProjectKeepaliveAgent (decisions/project_cache_keepalive.md): the ping re-sends the last owner turn's request up to and
including its own words, byte for byte as the next owner turn sends them, on the provider's wire too; refusals with no
call; the call billed and recorded under its own agent type; the production factory.

The world is real below the model: `FirestoreProjectStore` on the evaluating Firestore fake, `ProjectSessionService`,
`ProjectPromptService` and the history reader Smart reads through, the store's clock pinned far from the live clock (so
only the stored instant makes the stamps match). Owner turns are a real Smart over a scripted model and are stored as
the chat handler stores them (the turn with its live instant, then its stamped frame); the ping is a real
`ProjectKeepaliveAgent` over another. Both resolve their provider through one fake context builder that hands out the
scripted model behind the real `CachingLLMProxy` and `PromptCacheStrategy`, so every recorded request carries the cache
configuration production sends. The wire comparison replays the recorded requests through the real adapters at their
SDK boundary (the real Anthropic SDK over a mock transport; OpenAI's `responses.create`)."""
import json
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

import pytest

import src.services.project_session_service as session_module
from src.adapters.claude_adapter import ClaudeAdapter
from src.adapters.firestore_project_store import FirestoreProjectStore
from src.adapters.in_memory_provider_resilience import InMemoryProviderResilience
from src.adapters.openai_adapter import OpenAIAdapter
from src.agents.agent_runtime import AgentRuntime
from src.agents.project_keepalive_agent import AGENT_TYPE, create_project_keepalive_agent, keepalive_message
from src.composition.project_history_reader import ProjectHistoryReader
from src.domain.agent import AgentStatus
from src.domain.llm import USER_TURN_SYSTEM_ANCHOR, CacheLifetime, LLMRequest, LLMResponse, UsageMetadata
from src.domain.project import (
    HISTORY_SESSION_ID_KEY, HISTORY_WINDOW_FULL, HISTORY_WINDOW_KEY, ProjectExecutionSetting, TurnKind,
    message_instant, project_session_id,
)
from src.domain.project_spend import ProjectSpendKind
from src.domain.project_thread_note import render_thread_note
from src.domain.project_keepalive import (
    KEEPALIVE_NO_FRAME, KEEPALIVE_NO_PROJECT, KEEPALIVE_STALE_FRAME, KEEPALIVE_TURN_MISSING,
)
from src.domain.project_turn_keys import (
    NATIVE_ITEMS_METADATA_KEY, PROJECT_EXECUTION_KEY, REQUEST_FRAME_METADATA_KEY, TOOL_ACTIVITY_METADATA_KEY,
    USER_MESSAGE_AT_METADATA_KEY,
)
from src.domain.user import PerformanceTier
from src.infrastructure.agent_config import PROJECT_KEEPALIVE
from src.ports.llm_port import AgentExecutionContext, ProviderCapabilities
from src.ports.prompt_content_store import PromptContentStore
from src.ports.quota_service import QuotaService
from src.services.agent_context_builder import no_type_model
from src.services.caching_llm_proxy import CachingLLMProxy
from src.services.project_prompt_service import ProjectPromptService
from src.services.project_session_service import ProjectSessionService
from src.services.prompt_cache_strategy import PromptCacheStrategy
from tests.support.clock_instants import pin_datetime
from tests.support.firestore_eval import EvalDb
from tests.support.prod_graph import prod_graph  # noqa: F401 — fixture
from tests.support.scripted_llm import ScriptedLLM, tools
from tests.support.tool_e2e import EmptySessions, smart_message, smart_rig
from tests.unit.adapters.test_cache_keepalive_wire import _claude, _openai
from tests.unit.adapters.test_openai_native_turns_wire import (
    _breakpoints as _wire_breakpoints, _call, _message, _reasoning, _sdk_response, _send as _wire, _strip_breakpoints,
)
from tests.unit.agents.core.turn_key_world import KEY, ProjectPromptBuilder
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

from datetime import datetime, timezone

USER, ACCOUNT, SLUG, CHANNEL = "usr-1", "acc-1", "garden-shed", "usr-1:C0SHED"
STORE_CLOCK = datetime(2026, 11, 2, 10, 0, 30, tzinfo=timezone.utc)   # never the live minute
ZONE = "Europe/Lisbon"
OWN = ("Alex wants a plan for the garden shed at 12 Oak Street in Springfield",
       "Alex wants the shed roof fixed before the rain",
       "Alex wants the roofing felt ordered for the shed")
PARTS = (["active_reminders { shed check }"], ["query_specific_context: '''roof'''"], ["active_reminders { felt }"])
HIT = UsageMetadata(prompt_tokens=12, cache_read_tokens=41_000, cache_creation_tokens=40, completion_tokens=0,
                    total_tokens=41_052)
PROVIDERS = {
    "claude": ("claude-opus-5-5", ClaudeAdapter(api_key="x").get_capabilities()),
    "openai": ("gpt-6.1-sol", OpenAIAdapter(api_key="x").get_capabilities()),
}


class Resolver:
    """Smart's resolver as the project path uses it: `context_builder.resolve_for_task` hands out `llm` behind the real
    caching proxy, under the given provider and model, with the lifetime asked for."""

    def __init__(self, llm, provider: str, model: str, capabilities: ProviderCapabilities) -> None:
        self.seen: List[Dict[str, Any]] = []

        def resolve_for_task(agent_type, config, settings, cache_lifetime=CacheLifetime.STANDARD, apply_model_pin=True,
                             project=False):
            self.seen.append({"agent_type": agent_type, "settings": settings, "cache_lifetime": cache_lifetime})
            cache = PromptCacheStrategy().resolve(agent_type, capabilities, cache_lifetime)
            return AgentExecutionContext(
                agent_type=agent_type, provider=CachingLLMProxy(llm, cache) if cache else llm, model_name=model,
                tier=PerformanceTier.PERFORMANCE, capabilities=capabilities,
                resilience_port=InMemoryProviderResilience(), provider_name=provider, cache_lifetime=cache_lifetime)

        self.context_builder = SimpleNamespace(resolve_for_task=resolve_for_task, type_model=no_type_model)

    def resolve(self, *a, **kw):
        return None

    def next_provider_override(self, *a, **kw):
        return None


class _Quota(QuotaService):
    def __init__(self) -> None:
        self.usage: List[Tuple[str, int]] = []

    async def record_usage(self, account_id: str, model: str, tokens: int, cost: float) -> None:
        self.usage.append((account_id, tokens))


class _Rows(PromptContentStore):
    def __init__(self) -> None:
        self.rows: List[Dict[str, Any]] = []

    async def record_turn(self, *, request, response, agent_id, agent_type, account_id, turn, latency_ms,
                          provider="") -> None:
        self.rows.append({"agent_id": agent_id, "agent_type": agent_type, "account_id": account_id})

    async def record_dr_result(self, **kwargs) -> None:  # pragma: no cover
        raise NotImplementedError

    async def flush(self, timeout_s: float = 10.0) -> None:  # pragma: no cover
        return None


class World:
    def __init__(self, monkeypatch, provider: str = "claude") -> None:
        self.provider = provider
        self.model, self.capabilities = PROVIDERS[provider]
        self.setting = ProjectExecutionSetting(provider=provider, tier=PerformanceTier.PERFORMANCE,
                                               thinking_effort="high")
        self.store = FirestoreProjectStore(EvalDb(), "eval_projects")
        self.sessions = ProjectSessionService(self.store, draw_key=lambda: KEY)
        self.prompts = ProjectPromptService(self.store, InMemoryWorkspaceStore(), nonce_key=b"k" * 32)
        self.reader = ProjectHistoryReader(EmptySessions(), self.sessions)   # type: ignore[arg-type]
        self.seq = 0
        pin_datetime(monkeypatch, session_module, STORE_CLOCK)

    def resolver(self, llm, model: Optional[str] = None) -> Resolver:
        return Resolver(llm, self.provider, model or self.model, self.capabilities)

    async def create(self) -> None:
        await self.sessions.create_project(USER, SLUG, "demo-template", self.setting, state_snapshot="Roof: open")

    async def owner_turn(self, own: str, parts) -> LLMRequest:
        """One owner turn through Smart, stored as the chat handler stores it (the turn with its live instant, then the
        frame stamped with its seq); returns the turn's first request."""
        llm = ScriptedLLM([tools(("deliver_response", {"response": "Roof first, then the door."}))])
        agent = smart_rig(llm, user_id=USER, prompt_builder=ProjectPromptBuilder(parts), session_store=self.reader,
                          resolver=self.resolver(llm), user_timezone=ZONE, project_prompts=self.prompts)
        response = await agent.execute(smart_message(
            own, user_id=USER, account_id=ACCOUNT, session_id=CHANNEL,
            **{HISTORY_SESSION_ID_KEY: project_session_id(USER, SLUG), HISTORY_WINDOW_KEY: HISTORY_WINDOW_FULL,
               PROJECT_EXECUTION_KEY: self.setting.model_dump(mode="json")}))
        assert response.status == AgentStatus.SUCCESS and llm.pending() == 0
        self.seq += 1
        meta = response.metadata
        turn = await self.sessions.append_owner_turn(
            USER, SLUG, turn_id=f"C0SHED:{self.seq}", started_at=STORE_CLOCK, text=own,
            tool_activity=meta.get(TOOL_ACTIVITY_METADATA_KEY) or "", answer=response.result.text,
            prompt_tokens=None, message_at=message_instant(meta[USER_MESSAGE_AT_METADATA_KEY]))
        assert turn is not None
        frame = meta[REQUEST_FRAME_METADATA_KEY]
        assert await self.sessions.save_request_frame(USER, SLUG, frame.model_copy(update={"owner_seq": turn.seq}))
        return llm.requests[0]

    def agent(self, llm, model: Optional[str] = None):
        resolver = self.resolver(llm, model)
        ctx = resolver.context_builder.resolve_for_task("smart", None, SimpleNamespace(tier=None, provider_override=None))
        return create_project_keepalive_agent(user_id=USER, execution_context=ctx, resolver=resolver,  # type: ignore[arg-type]
                                              user_config=None, sessions=self.sessions,  # type: ignore[arg-type]
                                              user_timezone=ZONE)

    async def ping(self, seq: Optional[int] = None, generation: int = 0, model: Optional[str] = None,
                   answer: Any = None):
        llm = ScriptedLLM([answer if answer is not None else LLMResponse(text="", usage_metadata=HIT)])
        agent = self.agent(llm, model)
        response = await agent.process(keepalive_message(USER, ACCOUNT, SLUG, self.seq if seq is None else seq,
                                                         generation))
        return response, llm


@pytest.fixture
async def world(monkeypatch):
    w = World(monkeypatch)
    await w.create()
    return w


def _texts(message) -> List[str]:
    return [p.text for p in message.parts]


def _own(message) -> List[str]:
    return [p.text for p in message.parts if not p.turn_local]


def _without(blocks: List[Dict[str, Any]], key: str) -> List[Dict[str, Any]]:
    return [{k: v for k, v in b.items() if k != key} for b in blocks]


class TestThePingIsTheNextTurnsPrefix:
    """Turn N, the ping after it, turn N+1: the ping's request up to and including turn N's own words is turn N+1's,
    byte for byte, as the model request and on each provider's wire."""

    @pytest.mark.parametrize("provider", ["claude", "openai"])
    async def test_the_ping_resends_the_next_turns_prefix_byte_for_byte(self, monkeypatch, provider):
        world = World(monkeypatch, provider)
        await world.create()
        await world.owner_turn(OWN[0], PARTS[0])
        await world.owner_turn(OWN[1], PARTS[1])
        response, llm = await world.ping()
        assert response.status == AgentStatus.SUCCESS and response.result == HIT
        [ping] = llm.requests
        nxt = await world.owner_turn(OWN[2], PARTS[2])

        # The model request: everything the cache keys on is the next turn's; the ping only prefills.
        same = ("model_name", "system_instruction", "tools", "response_schema", "thinking", "turn_key",
                "cache_config", "force_tool_use", "use_grounding", "response_mime_type")
        assert {f: getattr(ping, f) for f in same} == {f: getattr(nxt, f) for f in same}
        assert ping.cache_config is not None and ping.cache_config.lifetime == CacheLifetime.LONG
        assert ping.prefill_only and not nxt.prefill_only and ping.thinking == "high" and ping.turn_key == KEY
        cut = len(ping.messages) - 1
        assert cut == 2 and len(nxt.messages) == 5
        assert [(m.role, _texts(m)) for m in ping.messages[:cut]] == [(m.role, _texts(m)) for m in nxt.messages[:cut]]
        assert not any(p.turn_local for m in ping.messages[:cut] for p in m.parts)
        assert nxt.messages[cut].role == "user" and _own(ping.messages[cut]) == _texts(nxt.messages[cut])
        assert _own(ping.messages[cut])[0].endswith(OWN[1])
        assert [p.text for p in ping.messages[cut].parts if p.turn_local] == [USER_TURN_SYSTEM_ANCHOR]

        if provider == "claude":
            [ping_wire], _ = await _claude(ping, [])
            [next_wire], _ = await _claude(nxt, [])
            for field in ("model", "system", "tools", "thinking", "output_config", "tool_choice"):
                assert ping_wire.get(field) == next_wire.get(field), field
            assert ping_wire["max_tokens"] == 1 and ping_wire["stream"] is True
            pm, nm = ping_wire["messages"], next_wire["messages"]
            assert [{**m, "content": _without(m["content"], "cache_control")} for m in pm[:cut]] == [
                {**m, "content": _without(m["content"], "cache_control")} for m in nm[:cut]]
            own_blocks = len(nm[cut]["content"])
            assert _without(pm[cut]["content"][:own_blocks], "cache_control") == _without(nm[cut]["content"],
                                                                                          "cache_control")
            # The ping's own-words breakpoint is the next turn's previous-user breakpoint: one entry, one TTL.
            assert pm[cut]["content"][own_blocks - 1]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
            assert nm[cut]["content"][-1]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
            assert USER_TURN_SYSTEM_ANCHOR in pm[cut]["content"][own_blocks]["text"]
        else:
            ping_wire, next_wire = await _openai(ping), await _openai(nxt)
            for field in ("model", "instructions", "tools", "reasoning", "text", "prompt_cache_key"):
                assert ping_wire.get(field) == next_wire.get(field), field
            assert ping_wire["max_output_tokens"] == 16
            pi, ni = ping_wire["input"], next_wire["input"]
            assert pi[0] == ni[0] and pi[0]["role"] == "developer"        # the anchor and the persona, lifted
            assert len(pi) == cut + 2                                       # nothing after the own words
            strip = [{**i, "content": _without(i["content"], "prompt_cache_breakpoint")}
                     if isinstance(i.get("content"), list) else i for i in pi]
            nstrip = [{**i, "content": _without(i["content"], "prompt_cache_breakpoint")}
                      if isinstance(i.get("content"), list) else i for i in ni]
            assert strip == nstrip[:len(strip)]
            assert pi[-1]["content"][-1]["prompt_cache_breakpoint"] == {"mode": "explicit"}
            assert ni[len(pi) - 1]["content"][-1]["prompt_cache_breakpoint"] == {"mode": "explicit"}
        assert llm.unanswered == 0 and llm.pending() == 0

    async def test_the_provider_is_resolved_like_smarts_project_turn(self, world):
        await world.owner_turn(OWN[0], PARTS[0])
        llm = ScriptedLLM([LLMResponse(text="", usage_metadata=HIT)])
        agent = world.agent(llm)
        await agent.process(keepalive_message(USER, ACCOUNT, SLUG, 1, 0))
        seen = agent._resolver.seen[-1]
        assert seen["agent_type"] == "smart" and seen["cache_lifetime"] == CacheLifetime.LONG
        assert (seen["settings"].tier, seen["settings"].provider_override) == (PerformanceTier.PERFORMANCE, "claude")
        assert llm.requests[0].max_tokens == PROJECT_KEEPALIVE.max_tokens


class TestRefusals:
    """A ping that cannot read the cache is refused before any call; the error starts with its code."""

    async def test_no_frame(self, world):
        response, llm = await world.ping(seq=1)
        assert response.status == AgentStatus.FAILED and response.error.startswith(KEEPALIVE_NO_FRAME)
        assert llm.requests == []

    async def test_a_frame_of_another_turn_or_generation(self, world):
        await world.owner_turn(OWN[0], PARTS[0])
        for seq, generation in ((2, 0), (1, 1)):
            response, llm = await world.ping(seq=seq, generation=generation)
            assert response.error.startswith(KEEPALIVE_NO_FRAME) and llm.requests == []

    async def test_a_model_changed_since_the_frame(self, world):
        await world.owner_turn(OWN[0], PARTS[0])
        response, llm = await world.ping(model="claude-sonnet-5-5")
        assert response.error.startswith(KEEPALIVE_STALE_FRAME) and llm.requests == []

    async def test_a_frame_without_its_key(self, world, monkeypatch):
        await world.owner_turn(OWN[0], PARTS[0])
        frame = await world.sessions.get_request_frame(USER, SLUG)

        async def keyless(user_id, slug):   # a frame stored before the key was kept with it
            return frame.model_copy(update={"generation_key": ""})

        monkeypatch.setattr(world.sessions, "get_request_frame", keyless)
        response, llm = await world.ping()
        assert response.error.startswith(KEEPALIVE_STALE_FRAME) and llm.requests == []

    async def test_a_turn_no_longer_in_the_session(self, world, monkeypatch):
        await world.owner_turn(OWN[0], PARTS[0])
        real = world.sessions.load_session

        async def without_turns(user_id, slug):
            session = await real(user_id, slug)
            return session.model_copy(update={"turns": []})

        monkeypatch.setattr(world.sessions, "load_session", without_turns)
        response, llm = await world.ping()
        assert response.error.startswith(KEEPALIVE_TURN_MISSING) and llm.requests == []

    async def test_a_project_gone_between_the_frame_and_the_session(self, world, monkeypatch):
        await world.owner_turn(OWN[0], PARTS[0])

        async def gone(user_id, slug):
            return None

        monkeypatch.setattr(world.sessions, "load_session", gone)
        response, llm = await world.ping()
        assert response.error.startswith(KEEPALIVE_NO_PROJECT) and llm.requests == []


class TestBillingAndLabel:
    async def test_the_call_is_billed_to_the_account_and_recorded_under_its_own_agent_type(self, world):
        await world.owner_turn(OWN[0], PARTS[0])
        llm = ScriptedLLM([LLMResponse(text="", usage_metadata=HIT)])
        agent = world.agent(llm)
        quota, rows = _Quota(), _Rows()
        agent.bind_runtime(AgentRuntime(coordinator=None, prompt_content_store=rows, quota_service=quota))
        response = await agent.process(keepalive_message(USER, ACCOUNT, SLUG, 1, 0))
        assert response.status == AgentStatus.SUCCESS
        assert rows.rows == [{"agent_id": f"{AGENT_TYPE}_agent_{USER}", "agent_type": "project_keepalive",
                              "account_id": ACCOUNT}]
        assert quota.usage == [(ACCOUNT, HIT.total_tokens)]

    async def test_the_ping_is_recorded_as_its_projects_keepalive_spend(self, world):
        await world.owner_turn(OWN[0], PARTS[0])
        llm = ScriptedLLM([LLMResponse(text="", usage_metadata=HIT)])
        agent = world.agent(llm)
        agent.bind_runtime(AgentRuntime(project_spend=world.store))
        response = await agent.process(keepalive_message(USER, ACCOUNT, SLUG, 1, 0))
        assert response.status == AgentStatus.SUCCESS
        [(day, spend)] = (await world.store.get_spend(USER, SLUG)).items()
        assert spend.total > 0 and dict(spend.by_kind) == {ProjectSpendKind.KEEPALIVE: spend.total}

    async def test_nothing_is_stored_by_a_ping(self, world):
        await world.owner_turn(OWN[0], PARTS[0])
        before = await world.sessions.load_session(USER, SLUG)
        frame = await world.sessions.get_request_frame(USER, SLUG)
        await world.ping()
        assert await world.sessions.load_session(USER, SLUG) == before
        assert await world.sessions.get_request_frame(USER, SLUG) == frame


THREAD = "Alex asked how to fix the shed roof; the bot proposed felt. Whether to order it is open."


class TestAGenerationOpenedByItsNote:
    """A generation whose cut stored a thread: every Smart request of it opens with the note, the same bytes each time,
    and the ping re-sends it as the next turn does. The note is no turn: the owner's seq marks and the own-words
    breakpoint stay on his own messages."""

    async def test_every_request_and_the_ping_open_with_the_same_note(self, world):
        record = world.store._db.collection("eval_projects").docs[f"{USER}:{SLUG}"]
        record["session"] = {**record["session"], "thread": THREAD}
        firsts = [await world.owner_turn(OWN[0], PARTS[0]), await world.owner_turn(OWN[1], PARTS[1])]
        response, llm = await world.ping()
        assert response.status == AgentStatus.SUCCESS
        [ping] = llm.requests
        firsts.append(await world.owner_turn(OWN[2], PARTS[2]))
        nxt = firsts[-1]

        # The note is a user message before the owner's first one, so the history hygiene joins the two (as it joins
        # a member's message to the owner's): one user message whose first part is the note, never turn-local.
        note = render_thread_note(THREAD)
        for request in (*firsts, ping):
            first = request.messages[0]
            assert first.role == "user" and first.parts[0].text == note and not first.parts[0].turn_local
            assert _own(first)[1].endswith(OWN[0])
        assert [len(r.messages) for r in firsts] == [1, 3, 5]
        cut = len(ping.messages) - 1
        assert cut == 2
        assert [(m.role, _texts(m)) for m in ping.messages[:cut]] == [(m.role, _texts(m)) for m in nxt.messages[:cut]]
        assert _own(ping.messages[cut])[0].endswith(OWN[1]) and _own(ping.messages[cut]) == _texts(nxt.messages[cut])

        session = await world.sessions.load_session(USER, SLUG)       # the note took no seq: three owner turns
        assert [(t.seq, t.kind, t.text) for t in session.turns] == [(n, TurnKind.OWNER, OWN[n - 1]) for n in (1, 2, 3)]
        assert session.project.session.current_seqs() == [1, 2, 3] and session.project.session.next_seq == 4

        [ping_wire], _ = await _claude(ping, [])
        [next_wire], _ = await _claude(nxt, [])
        pm, nm = ping_wire["messages"], next_wire["messages"]
        assert _without(pm[0]["content"], "cache_control") == _without(nm[0]["content"], "cache_control")
        assert "cache_control" not in pm[0]["content"][0] and "cache_control" not in nm[0]["content"][0]
        own_blocks = len(nm[cut]["content"])
        assert pm[cut]["content"][own_blocks - 1]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
        assert llm.unanswered == 0 and llm.pending() == 0


class TestProductionWiring:
    """`UserAgentFactory.build_project_keepalive_agent` and the keep-alive's wiring in the production graph."""

    pytestmark = pytest.mark.slow

    async def test_the_factory_builds_a_bound_unrouted_agent_over_the_project_sessions(self, prod_graph):
        from tests.support.prod_graph import USER_ID

        app = prod_graph.app
        agent = await app.agent_factory.build_project_keepalive_agent(USER_ID, app.projects.sessions)
        assert agent.agent_id == f"project_keepalive_agent_{USER_ID}" and agent.agent_type == AGENT_TYPE
        assert agent._sessions is app.projects.sessions
        assert agent._quota_service is not None and agent.coordinator is app.coordinator
        assert app.coordinator.get_agent(agent.agent_id) is None             # never routed
        assert agent.config.timeout_ms == PROJECT_KEEPALIVE.timeout_ms

    async def test_an_unknown_user_gets_no_agent(self, prod_graph):
        with pytest.raises(ValueError):
            await prod_graph.app.agent_factory.build_project_keepalive_agent("nobody", prod_graph.app.projects.sessions)

    async def test_one_scheduler_serves_the_chat_handler_and_the_worker_task(self, prod_graph):
        from src.services.project_keepalive_task import ProjectKeepaliveTask

        app = prod_graph.app
        scheduler = app.projects.keepalive_scheduler
        assert scheduler is not None and app.slack_adapter is not None
        handler = app.slack_adapter.conversation_handler
        assert handler._project_keepalive is scheduler
        task = app.worker_handler._tasks["project_keepalive"]
        assert isinstance(task, ProjectKeepaliveTask)
        assert task._scheduler is scheduler and task._store is app.projects.store
        assert task._long_turns is app.agent_factory.long_turn_registry


class _NativeModel(ScriptedLLM):
    """A scripted GPT-6.2 Sol: each answer is a list of real Responses output items, parsed by the real adapter, and
    the turn's native items are the real adapter's (`native_items`)."""

    def __init__(self, script) -> None:
        self._adapter = OpenAIAdapter(api_key="x")
        super().__init__([self._adapter._parse_response(_sdk_response(items)) for items in script])

    async def native_items(self, run, model_name):
        return await self._adapter.native_items(run, model_name)


class TestNativeTurnsOnGpt62:
    """NATIVE_TURN_HISTORY_RFC §4.3: after turns stored with their native items, Smart's next request replays them,
    and the keep-alive built from the same session sends the same input items up to the pinged turn's last tool output
    (the input of that turn's last call)."""

    SOL = "gpt-6.2-sol"

    @staticmethod
    def _answer(n: int, text: str) -> list:
        body = {"full_response": text, "response_summary": text, "rich_content": None, "link_list": []}
        return [_reasoning(10 * n + 2), _message(10 * n + 2, json.dumps(body))]

    @staticmethod
    def _tool_call(n: int) -> list:
        return [_reasoning(10 * n + 1), _call(10 * n + 1, "budget")]

    async def _turn(self, world: World, n: int, own: str, parts, requests_out: Optional[list] = None,
                    llm: Optional[ScriptedLLM] = None) -> Tuple[LLMRequest, Any]:
        llm = llm or _NativeModel([self._tool_call(n), self._answer(n, f"Answer {n}.")])
        agent = smart_rig(llm, user_id=USER, prompt_builder=ProjectPromptBuilder(parts), session_store=world.reader,
                          resolver=world.resolver(llm), user_timezone=ZONE, project_prompts=world.prompts)
        response = await agent.execute(smart_message(
            own, user_id=USER, account_id=ACCOUNT, session_id=CHANNEL,
            **{HISTORY_SESSION_ID_KEY: project_session_id(USER, SLUG), HISTORY_WINDOW_KEY: HISTORY_WINDOW_FULL,
               PROJECT_EXECUTION_KEY: world.setting.model_dump(mode="json")}))
        assert response.status == AgentStatus.SUCCESS and llm.pending() == 0 and llm.unanswered == 0
        world.seq += 1
        meta = response.metadata
        native = meta.get(NATIVE_ITEMS_METADATA_KEY)
        turn = await world.sessions.append_owner_turn(
            USER, SLUG, turn_id=f"C0SHED:{world.seq}", started_at=STORE_CLOCK, text=own,
            tool_activity=meta.get(TOOL_ACTIVITY_METADATA_KEY) or "", answer=response.result.text,
            prompt_tokens=None, message_at=message_instant(meta[USER_MESSAGE_AT_METADATA_KEY]), native=native)
        assert turn is not None
        frame = meta[REQUEST_FRAME_METADATA_KEY]
        assert await world.sessions.save_request_frame(USER, SLUG, frame.model_copy(update={"owner_seq": turn.seq}))
        if requests_out is not None:
            requests_out.extend(llm.requests)
        return llm.requests[0], native

    async def test_the_ping_after_a_native_turn_is_the_next_turns_input_up_to_that_turns_last_tool_output(
            self, monkeypatch):
        world = World(monkeypatch, "openai")
        world.model = self.SOL
        await world.create()
        _, native_1 = await self._turn(world, 1, OWN[0], PARTS[0])
        turn_2: list = []
        _, native_2 = await self._turn(world, 2, OWN[1], PARTS[1], requests_out=turn_2)
        assert native_1 is not None and native_1.model == self.SOL and native_1.provider == "openai"
        assert [i["type"] for i in native_1.items] == [
            "reasoning", "function_call", "function_call_output", "reasoning", "message"]
        assert [i["type"] for i in native_2.items] == [
            "reasoning", "function_call", "function_call_output", "reasoning", "message"]
        response, llm = await world.ping()
        assert response.status == AgentStatus.SUCCESS
        [ping] = llm.requests
        nxt, _ = await self._turn(world, 3, OWN[2], PARTS[2])

        assert ping.project_layout and nxt.project_layout
        ping_wire, next_wire, last_call_wire = await _wire(ping), await _wire(nxt), await _wire(turn_2[-1])
        # The ping re-sends the input of turn 2's last call (the entry the next turn reads): turn 2's native items
        # through their function_call_output, never the answer's items, which no request sent as input.
        assert _strip_breakpoints(ping_wire["input"]) == _strip_breakpoints(last_call_wire["input"])
        assert ping_wire["input"][-1]["type"] == "function_call_output"
        n = len(ping_wire["input"])
        assert ping_wire["input"][n - 3:] == native_2.items[:3]
        # A prefix of the next turn up to that output; the markers sit at each request's own positions (the ping's
        # previous-user marker is on turn 1, the next turn's on turn 2), and the ping's last one, on turn 2's own words,
        # is in the next turn too.
        assert _strip_breakpoints(ping_wire["input"]) == _strip_breakpoints(next_wire["input"][:n])
        assert ping_wire["input"][-1] == next_wire["input"][n - 1]
        own_2 = n - 4
        assert ping_wire["input"][own_2]["content"][-1]["text"].endswith(OWN[1])
        assert ping_wire["input"][own_2] == next_wire["input"][own_2]
        assert _wire_breakpoints(ping_wire)[-1] == _wire_breakpoints(next_wire)[-2]
        assert next_wire["input"][n:n + 2] == native_2.items[3:]   # the rest of turn 2 as its run sent it, then turn 3
        assert native_1.items[0] in ping_wire["input"]                                     # turn 1 replayed in both
        assert USER_TURN_SYSTEM_ANCHOR in ping_wire["instructions"]
        assert USER_TURN_SYSTEM_ANCHOR in next_wire["instructions"]
        assert USER_TURN_SYSTEM_ANCHOR not in json.dumps(next_wire["input"])

    async def test_a_turn_a_fallback_answered_or_a_rotated_run_keeps_no_native_items(self, monkeypatch):
        from src.agents.core.smart_response_agent import SmartResponseAgent, _EffectiveExecution
        world = World(monkeypatch, "openai")
        world.model = self.SOL
        llm = _NativeModel([self._answer(1, "Answer.")])
        ctx = world.resolver(llm).context_builder.resolve_for_task("smart", None, None)
        [answer] = llm.script
        straight = _EffectiveExecution(ctx=ctx, thinking_effort="high")

        assert await SmartResponseAgent._native_items(straight, [], [answer]) is not None
        fallback = answer.model_copy(update={"served_by_fallback": "claude"})
        assert await SmartResponseAgent._native_items(straight, [], [fallback]) is None
        tiers = answer.model_copy(update={"served_by_tier_model": "demo-tier-model"})
        assert await SmartResponseAgent._native_items(straight, [], [answer, tiers]) is None
        rotated = _EffectiveExecution(ctx=ctx, thinking_effort="high", rotated=True)
        assert await SmartResponseAgent._native_items(rotated, [], [answer]) is None

    async def test_the_ping_after_a_native_turn_resends_that_turns_last_call_input(self, monkeypatch):
        """The keep-alive fix: the ping keeps warm the entry the next turn reads, the input of the last turn's last call
        (its native items through the last tool output), not only the prefix up to its own words."""
        world = World(monkeypatch, "openai")
        world.model = self.SOL
        await world.create()
        await self._turn(world, 1, OWN[0], PARTS[0])
        turn_2: list = []
        _, native_2 = await self._turn(world, 2, OWN[1], PARTS[1], requests_out=turn_2)
        response, llm = await world.ping()
        assert response.status == AgentStatus.SUCCESS
        [ping] = llm.requests

        assert ping.prefill_only and ping.messages[-1].role == "model" and ping.messages[-1].native == native_2
        ping_wire, last_call_wire = await _wire(ping), await _wire(turn_2[-1])
        assert len(turn_2) == 2                                   # the tool call, then the answer
        assert ping_wire["input"] == last_call_wire["input"]      # breakpoints included: the same positions
        assert ping_wire["input"][-1]["type"] == "function_call_output"
        assert ping_wire["max_output_tokens"] == 16

    async def test_a_turn_without_native_items_pings_as_before(self, monkeypatch):
        world = World(monkeypatch, "openai")
        world.model = self.SOL
        await world.create()
        text_only = ScriptedLLM([tools(("deliver_response", {"response": "Roof first, then the door."}))])
        _, native = await self._turn(world, 1, OWN[0], PARTS[0], llm=text_only)
        assert native is None
        response, llm = await world.ping()
        assert response.status == AgentStatus.SUCCESS
        [ping] = llm.requests

        assert ping.messages[-1].role == "user" and _own(ping.messages[-1])[0].endswith(OWN[0])
        ping_wire = await _wire(ping)
        assert ping_wire["input"][-1]["role"] == "user"
        assert ping_wire["input"][-1]["content"][-1]["text"].endswith(OWN[0])
        assert not any(i.get("type") or i.get("role") == "assistant" for i in ping_wire["input"][1:])

    async def test_a_failure_to_build_the_native_items_stores_the_turn_as_text_and_the_run_still_answers(
            self, monkeypatch, caplog):
        class _Failing(_NativeModel):
            async def native_items(self, run, model_name):
                raise RuntimeError("the record could not be built")

        world = World(monkeypatch, "openai")
        world.model = self.SOL
        await world.create()
        llm = _Failing([self._tool_call(1), self._answer(1, "Answer 1.")])
        with caplog.at_level("WARNING"):
            _, native = await self._turn(world, 1, OWN[0], PARTS[0], llm=llm)   # asserts the run answered

        assert native is None
        session = await world.sessions.load_session(USER, SLUG)
        assert session is not None and [t.native for t in session.turns] == [None]
        assert session.turns[0].answer == "Answer 1." and "Tool call: lookup_note" in session.turns[0].prompt_text
        [stored] = world.store._db.collection(f"eval_projects/{USER}:{SLUG}/turns").docs.values()
        assert "native" not in stored and "native" not in json.loads(stored["payload"])
        assert len([r for r in caplog.records if "native items not built" in r.getMessage()]) == 1
