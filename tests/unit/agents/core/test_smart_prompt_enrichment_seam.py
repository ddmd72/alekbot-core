"""P13 card F: the prompt and the enrichment through a real Smart and a real Router.

From an entry path (`/worker` through the real `UserNotificationService`, or a chat turn through the real
`ConversationHandler`) via the real coordinator to a **real `SmartResponseAgent`** (and, on a chat turn, a **real
`RouterAgent`**) over scripted models. Real between them: `PromptBuilder` over the snapshot prompts seeded into the
world's Firestore fake (`seed_agent_prompt`), `TaskExecutionResolver` over `AgentContextBuilder` and a `ProviderRegistry`
holding Smart's scripted model under every provider name. The Router's memory prefetch runs on fakes of its query
slots and its fact search; the search answers the account's stored facts from the fact store. The
boundary asserted on is the request each scripted model received: what reached the system prompt (before or after
`PROMPT_CACHE_BOUNDARY`), the model the tier resolved to (`TieredLLM` names it `tier-<tier>`; the execution context's
own model is `scripted-model`, so "no override resolved" and "a tier resolved" differ) and the thinking effort.

Pins P13-D3 (fixed): the daily review asks for `thinking_effort="medium"` and, as the accepted complexity RFC says, that
value wins over the complexity's own `"high"`.
"""
import json
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any, List, Optional, Tuple

import pytest

from src.adapters.firestore_project_store import FirestoreProjectStore
from src.adapters.in_memory_provider_resilience import InMemoryProviderResilience
from src.agents.core.router_agent import RouterAgent, create_router_agent
from src.composition.prompt_assembly_setup import build_prompt_assembly_service
from src.domain.agent import AgentStatus
from src.domain.channel_binding import BINDING_KIND_PROJECT, ChannelBinding
from src.domain.entities import FactEntity
from src.domain.fact_query import FactQuery
from src.domain.messaging import MessageContext
from src.domain.project import (
    HISTORY_SESSION_ID_KEY, HISTORY_WINDOW_FULL, HISTORY_WINDOW_KEY, ProjectExecutionSetting, project_session_id,
)
from src.domain.project_turn_keys import PROJECT_EXECUTION_KEY
from src.domain.task_complexity import TaskComplexity
from src.domain.user import PerformanceTier, UserBotConfig
from src.services import daily_email_review_task
from src.infrastructure.task_execution_resolver import TaskExecutionResolver
from src.domain.llm import Message
from src.ports.fact_search_port import FactSearchPort
from src.ports.llm_port import PROMPT_CACHE_BOUNDARY
from src.handlers.command_services import CommandServices
from src.services.agent_context_builder import AgentContextBuilder, AgentProviderStrategy
from src.services.channel_binding_service import ChannelBindingService
from src.services.prompt_builder import PromptBuilder
from src.services.project_session_service import ProjectSessionService
from src.services.provider_registry import ProviderRegistry
from tests.support.clock_instants import pin_datetime
from tests.support.fact_lifecycle_world import seed_fact
from tests.support.fact_review_world import FakeChannelBindings
from tests.support.fact_store import FactStore
from tests.support.prompt_seed import seed_agent_prompt
from tests.support.redelivery_world import ScriptedReview
from tests.support.scripted_llm import ScriptedLLM, execution_context, text
from tests.support.seam_world import (
    ACCOUNT, OTHER_SLACK, PRIMARY, T0, USER, ChatChannel, SeamWorld, require, slack_turn,
)
from tests.support.tool_e2e import FixedProjectPrompts, smart_message, smart_rig
from tests.support.model_settings import resolved

EMAILS = [
    {"email_id": "m1", "from": "user@example.com", "subject": "Your flight booking AAA→BBB",
     "date": "2026-10-26T18:00:00+00:00", "snippet": "", "body": "", "attachments": []},
    {"email_id": "m2", "from": "user@example.com", "subject": "Example School parents' meeting",
     "date": "2026-10-26T19:00:00+00:00", "snippet": "", "body": "", "attachments": []},
]
SUBJECTS = [e["subject"] for e in EMAILS]
FACT = "Alex's blood type is A Rh+."
QUESTION = "What is my blood type?"


class TieredLLM(ScriptedLLM):
    """`ScriptedLLM` whose tier resolves to a model named after it, so the request names the tier that ran."""

    def get_model_for_tier(self, tier: PerformanceTier) -> str:
        return f"tier-{tier.value}"


def envelope(full: str, summary: str) -> Any:
    """Smart's output envelope (`tests/support/agent_answer_fakes.py:8-17`), as its scripted model answers it."""
    return text(json.dumps({"full_response": full, "response_summary": summary, "rich_content": None,
                            "link_list": []}))


def triage(search_intent: str) -> Any:
    """The Router's triage answer (`TRIAGE_RESPONSE_SCHEMA`, `router_agent.py:139-170`) for the blood-type question."""
    return text(json.dumps({
        "needs_memory_search": True, "reasoning": "personal", "search_intent": search_intent,
        "metadata": {"user_tone": "friendly", "task_complexity": "info_search"},
    }))


class RecordingSlots:
    """The Router's query slots: the turn's last message as the question, every call recorded."""

    def __init__(self) -> None:
        self.calls: List[Tuple[str, Optional[str]]] = []

    async def query_for_messages(self, messages: List[Message], *, path: str, account_id: Optional[str],
                                 user_id: Optional[str]) -> FactQuery:
        self.calls.append((path, account_id))
        last = messages[-1].parts[0].text or ""
        return FactQuery(today=date(2026, 10, 27), subject=last, path=path, message=last)


class StoreSearch(FactSearchPort):
    """The scored fact search, answered from the fact store: the account's current facts outside `exclude`."""

    def __init__(self, store: FactStore) -> None:
        self.store = store
        self.calls: List[Tuple[str, FactQuery]] = []

    async def search(self, account_id: str, query: FactQuery, *, exclude: Any = frozenset(),
                     moment: Any = None) -> List[FactEntity]:
        self.calls.append((account_id, query))
        return [f for f in await self.store.repo.get_active_facts(account_id) if f.id not in exclude]

    async def search_phrases(self, account_id: str, queries: Any, *, moment: Any = None) -> List[FactEntity]:
        raise AssertionError("the Router searches one query")


def resolver_over(llm: TieredLLM) -> TaskExecutionResolver:
    """The real resolver; the registry holds `llm` under every provider Smart's strategy allows
    (`agent_context_builder.py:44-49`), so whichever one `UserBotConfig()` resolves to (`gemini`) is the scripted one."""
    registry: ProviderRegistry = ProviderRegistry()
    for name in AgentProviderStrategy.get_strategy("smart")["allowed_providers"]:
        registry.register(name, llm)
    return TaskExecutionResolver(AgentContextBuilder(registry, InMemoryProviderResilience()))


def split(request: Any) -> Tuple[str, str]:
    """A request's system prompt as (static part, dynamic part) around `PROMPT_CACHE_BOUNDARY`."""
    static, boundary, dynamic = request.system_instruction.partition(PROMPT_CACHE_BOUNDARY)
    require(boundary == PROMPT_CACHE_BOUNDARY, "the system prompt carries the cache boundary")
    return static, dynamic


def scripted_out(llm: ScriptedLLM) -> bool:
    return llm.unanswered == 0 and llm.pending() == 0


async def seam(monkeypatch: Any, *smart_script: Any, router_script: Optional[List[Any]] = None,
               **worker_overrides: Any) -> SimpleNamespace:
    """The seam world with a real Smart (and, given `router_script`, a real Router) registered in its coordinator.
    Primary channel `("slack", "C1")`. The prompt builder's repository is the fact store's; Smart gets no repository,
    so the only way a fact reaches its prompt is the Router's enrichment (`smart_response_agent.py:427-432`)."""
    world = SeamWorld(monkeypatch, **worker_overrides)
    await world.set_primary(*PRIMARY)
    store = FactStore()
    await seed_agent_prompt(world.db, world.env, "smart")
    builder = PromptBuilder(store.repo, assembly_service=build_prompt_assembly_service(world.db, world.env)[0])
    smart_llm = TieredLLM(list(smart_script))
    smart = smart_rig(smart_llm, coordinator=world.coordinator, prompt_builder=builder,
                      resolver=resolver_over(smart_llm), user_config=resolved(UserBotConfig()),
                      session_store=world.sessions)
    world.coordinator.register_agent(smart)
    router_llm: Optional[ScriptedLLM] = None
    slots, search = RecordingSlots(), StoreSearch(store)
    if router_script is not None:
        await seed_agent_prompt(world.db, world.env, "router")
        router_llm = ScriptedLLM(router_script)
        router: RouterAgent = create_router_agent(
            execution_context=execution_context(router_llm, "router"), coordinator=world.coordinator,
            smart_agent_id=f"smart_response_agent_{USER}", user_id=USER, session_store=world.sessions,
            repository=None, fact_search=search, slots=slots, user_location="Springfield, Portugal",
            prompt_builder=builder, notes_port=None,
        )
        world.coordinator.register_agent(router)
    return SimpleNamespace(world=world, store=store, smart_llm=smart_llm, router_llm=router_llm, slots=slots,
                           search=search)


async def _daily_review(monkeypatch: Any) -> SimpleNamespace:
    s = await seam(monkeypatch, envelope("Your inbox review is ready.", "Reviewed the inbox."),
                   email_review=ScriptedReview(EMAILS))
    pin_datetime(monkeypatch, daily_email_review_task, T0)   # the alert's date is read from real time
    s.answer = await s.world.run({"task_type": "daily_email_review", "user_id": USER, "account_id": ACCOUNT})
    return s


# ----------------------------------------------------------------------------- the daily review

async def test_a_daily_review_reaches_smart_s_static_prompt_and_runs_at_the_reasoning_tier(monkeypatch):
    """Guards `email_for_triage` `worker_handler.py:1204` → `ums.py:391` → `smart_response_agent.py:455-462` →
    `prompt_builder.py:220` → `prompt_assembly_service.py:469-470` (before the boundary, `:542`); `task_complexity`
    `worker_handler.py:1203` → `ums.py:390` → `smart_response_agent.py:379` → `task_execution_resolver.py:73-109`
    (PERFORMANCE) → `smart_response_agent.py:547` (`model_name`). Dropping `email_for_triage` leaves the subjects out of
    the prompt; dropping `task_complexity` leaves the model at `scripted-model`."""
    s = await _daily_review(monkeypatch)

    require(not s.world.unscripted(), "every agent call was scripted")
    require(scripted_out(s.smart_llm), "Smart's script was used exactly")
    assert s.answer == ({"status": "ok", "emails": 2}, 200)
    assert [p.value for p in s.world.posts_to(*PRIMARY)] == ["Your inbox review is ready."]
    [request] = s.smart_llm.requests
    static, dynamic = split(request)
    assert "email_for_triage {" in static and all(subject in static for subject in SUBJECTS)
    assert "email_for_triage" not in dynamic and not any(subject in dynamic for subject in SUBJECTS)
    assert request.model_name == "tier-performance"


async def test_a_daily_review_runs_at_the_thinking_effort_it_asks_for(monkeypatch):
    """Pins P13-D3 (fixed). Guards `thinking_effort` `worker_handler.py:1202` → `ums.py:389` →
    `SmartResponseAgent._resolve_effective` (the context's effort wins over the complexity override's) → the request.
    The precondition `model_name == "tier-performance"` shows the override still resolves the tier."""
    s = await _daily_review(monkeypatch)

    require(not s.world.unscripted(), "every agent call was scripted")
    require(scripted_out(s.smart_llm), "Smart's script was used exactly")
    require(s.answer == ({"status": "ok", "emails": 2}, 200), "the review was delivered")
    require(len(s.smart_llm.requests) == 1, "exactly one Smart request")
    [request] = s.smart_llm.requests
    require(request.model_name == "tier-performance", "the deep_reasoning override resolved")
    assert request.thinking == "medium"


async def test_a_reminder_without_an_effort_runs_at_its_complexity_s_effort(monkeypatch):
    """Control for P13-D3: no context effort, so the complexity's own `"high"` is the effort.
    Guards `task_complexity` `worker_handler.py:1014` → `ums.py:390` → `smart_response_agent.py:379` (tier) and `:389`
    → `:552` (the override's effort). Dropping `task_complexity` leaves `scripted-model` and no effort."""
    s = await seam(monkeypatch, envelope("Time to call dad.", "Reminded the user to call dad."))
    note_id = await s.world.seed_note(monkeypatch, due=T0, created_at=T0 - timedelta(days=1),
                                      complexity=TaskComplexity.DEEP_REASONING)

    answer = await s.world.run({"task_type": "execute_reminder", "note_id": note_id, "user_id": USER,
                                "due_at": T0.isoformat()})

    require(not s.world.unscripted(), "every agent call was scripted")
    require(scripted_out(s.smart_llm), "Smart's script was used exactly")
    assert answer == ({"status": "ok"}, 200)
    assert [p.value for p in s.world.posts_to(*PRIMARY)] == ["Time to call dad."]
    [request] = s.smart_llm.requests
    assert request.model_name == "tier-performance"
    assert request.thinking == "high"


# ----------------------------------------------------------------------------- the chat turn

async def test_a_chat_turn_s_enriched_fact_reaches_smart_after_the_cache_boundary(monkeypatch):
    """Guards the memory prefetch (`RouterAgent._finish_prefetch`) only as a whole (the search answers the one fact);
    the routed `enriched_context` → `smart_response_agent.py:419,442-445` → `prompt_builder.py:191-201,213-214` →
    `prompt_assembly_service.py:409-417,540-542` (after the boundary); the routed `task_complexity` `router_agent.py:384`
    → `smart_response_agent.py:379` → resolver (BALANCED). Dropping `enriched_context` loses the fact; putting it with
    the static facts moves it before the boundary; dropping `task_complexity` leaves `scripted-model`."""
    s = await seam(monkeypatch, envelope("Your blood type is A Rh+.", "Told the user their blood type."),
                   router_script=[triage("topic")])
    await seed_fact(s.store.repo, FACT, account=ACCOUNT, created_by_user_id=USER)
    chat = ChatChannel(*OTHER_SLACK)

    await s.world.chat_handler().handle_message(slack_turn(QUESTION), chat)

    require(not s.world.unscripted(), "every agent call was scripted")
    require(scripted_out(s.router_llm) and scripted_out(s.smart_llm), "both scripts were used exactly")
    assert len(s.router_llm.requests) == 1           # triage ran on the scripted model, not the rule-based fallback
    assert [account for account, _ in s.search.calls] == [ACCOUNT]
    assert chat.texts == ["Your blood type is A Rh+."]
    [request] = s.smart_llm.requests
    static, dynamic = split(request)
    assert "query_specific_context" in dynamic and f"- {FACT}" in dynamic.splitlines()
    assert FACT not in static
    assert request.model_name == "tier-balanced"


async def test_a_chat_turn_that_needs_no_search_carries_no_enriched_fact(monkeypatch):
    """Control for the test above: with `search_intent == "none"` the Router drops its prefetch and runs no search,
    and with no repository Smart reads no biographical cache (`smart_response_agent.py:427-432`), so the fact is nowhere
    in Smart's prompt. Makes the enrichment test non-vacuous: the fact reaches the prompt only through enrichment."""
    s = await seam(monkeypatch, envelope("I do not know your blood type.", "Did not know the blood type."),
                   router_script=[triage("none")])
    await seed_fact(s.store.repo, FACT, account=ACCOUNT, created_by_user_id=USER)
    chat = ChatChannel(*OTHER_SLACK)

    await s.world.chat_handler().handle_message(slack_turn(QUESTION), chat)

    require(not s.world.unscripted(), "every agent call was scripted")
    require(scripted_out(s.router_llm) and scripted_out(s.smart_llm), "both scripts were used exactly")
    require(len(s.router_llm.requests) == 1, "triage ran on the scripted model")
    assert s.search.calls == []
    assert chat.texts == ["I do not know your blood type."]
    [request] = s.smart_llm.requests
    assert "query_specific_context" not in request.system_instruction
    assert FACT not in request.system_instruction


# ----------------------------------------------------------------------------- the project turn (no Router)

SLUG = "garden-shed"
PROJECT_CHANNEL = "C2"                        # `slack_turn`'s channel, bound to the project below
MAIN_CHANNEL = "C3"                           # an unbound channel: the main chat's ordinary flow
NOTE = "call dad"                             # `SeamWorld.seed_note`'s reminder text
PROJECT_SETTING = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE)
ROUTER_KEYS = {
    "enriched_context": {"facts": [{"content": FACT, "source": "fact_search"}]},
    "agent_notes": [{"note_id": "1761552000000", "text": NOTE}],
}


def request_text(request: Any) -> str:
    """Everything a request sends the model as text: the system prompt and every text part of every message."""
    parts = [p.text for m in request.messages for p in m.parts if p.text]
    return "\n".join([request.system_instruction or "", *parts])


async def project_seam(monkeypatch: Any, *smart_script: Any, router_script: List[Any]) -> SimpleNamespace:
    """The world of `seam` with a real Router and a real Smart that serves the project `garden-shed` of `u1`, bound to
    `C2` through the real `ChannelBindingService` and `ProjectSessionService`, and the real `ConversationHandler` over
    them. The Router has the world's reminders store; the owner has one active reminder and one fact the Router's search
    answers, so a Router run brings both to Smart."""
    world = SeamWorld(monkeypatch)
    await world.set_primary(*PRIMARY)
    store = FactStore()
    for profile in ("smart", "smart_project", "router"):
        await seed_agent_prompt(world.db, world.env, profile)
    builder = PromptBuilder(store.repo, assembly_service=build_prompt_assembly_service(world.db, world.env)[0])
    smart_llm, router_llm = TieredLLM(list(smart_script)), ScriptedLLM(router_script)
    world.coordinator.register_agent(smart_rig(
        smart_llm, user_id=USER, coordinator=world.coordinator, prompt_builder=builder,
        resolver=resolver_over(smart_llm), user_config=resolved(UserBotConfig()), session_store=world.sessions,
        project_prompts=FixedProjectPrompts((USER, SLUG))))
    slots, search = RecordingSlots(), StoreSearch(store)
    world.coordinator.register_agent(create_router_agent(
        execution_context=execution_context(router_llm, "router"), coordinator=world.coordinator,
        smart_agent_id=f"smart_response_agent_{USER}", user_id=USER, session_store=world.sessions,
        repository=None, fact_search=search, slots=slots, user_location="Springfield, Portugal",
        prompt_builder=builder, notes_port=world.notes,
    ))
    await seed_fact(store.repo, FACT, account=ACCOUNT, created_by_user_id=USER)
    # Active while the Router reads the reminders (`due > now`, the real clock).
    await world.seed_note(monkeypatch, due=datetime.now(timezone.utc) + timedelta(days=30), created_at=T0)
    projects = ProjectSessionService(FirestoreProjectStore(world.db, "seam_projects"),
                                     draw_key=lambda: "amber-falcon-river")
    await projects.create_project(USER, SLUG, "goal", PROJECT_SETTING)
    bindings = ChannelBindingService(FakeChannelBindings())
    await bindings.bind(ChannelBinding(channel_id=PROJECT_CHANNEL, agent_type="project", intent="project",
                                       created_by=USER, kind=BINDING_KIND_PROJECT, project_slug=SLUG))
    handler = world.chat_handler(channel_binding_service=bindings, commands=CommandServices(projects=projects))
    return SimpleNamespace(world=world, smart_llm=smart_llm, router_llm=router_llm, slots=slots, search=search,
                           projects=projects, handler=handler)


def main_chat_turn(text_: str) -> MessageContext:
    return MessageContext(text=text_, session_id=f"{USER}:{MAIN_CHANNEL}", user_id=USER, account_id=ACCOUNT,
                          metadata={"channel": MAIN_CHANNEL, "event_type": "message"})


async def test_a_project_owner_turn_reaches_smart_without_the_router_and_a_main_chat_turn_still_goes_through_it(
        monkeypatch):
    """Owner decision 2026-12-04: a message in a project's channel goes straight to Smart. The Router's model gets no
    triage request, its query slots and its fact search are never called, and Smart's request (system prompt and
    messages) carries neither the fact the search would bring nor the owner's reminder; it runs on the project's pinned
    tier. Then, in the same world, a main-chat turn goes through the Router as before: one triage, one search, and the
    fact and the reminder after the cache boundary of Smart's request (the control that makes the first half
    non-vacuous)."""
    s = await project_seam(monkeypatch, envelope("Roof first, then the door.", "Roof first."),
                           envelope("Your blood type is A Rh+.", "Told the user their blood type."),
                           router_script=[triage("topic")])
    project_chat, main_chat = ChatChannel(*OTHER_SLACK), ChatChannel("slack", MAIN_CHANNEL)

    await s.handler.handle_message(slack_turn(QUESTION), project_chat)

    require(not s.world.unscripted(), "every agent call was scripted")
    assert s.router_llm.requests == [] and s.slots.calls == [] and s.search.calls == []
    assert project_chat.texts == ["Roof first, then the door."]
    [project_request] = s.smart_llm.requests
    sent = request_text(project_request)
    assert FACT not in sent and NOTE not in sent
    assert "query_specific_context" not in sent and "active_reminders" not in sent
    assert project_request.model_name == "tier-performance"
    [turn] = (await s.projects.load_session(USER, SLUG)).turns
    assert (turn.text, turn.answer) == (QUESTION, "Roof first, then the door.")

    await s.handler.handle_message(main_chat_turn(QUESTION), main_chat)

    require(scripted_out(s.router_llm) and scripted_out(s.smart_llm), "both scripts were used exactly")
    assert len(s.router_llm.requests) == 1 and [account for account, _ in s.search.calls] == [ACCOUNT]
    assert main_chat.texts == ["Your blood type is A Rh+."]
    _, dynamic = split(s.smart_llm.requests[1])
    assert f"- {FACT}" in dynamic.splitlines() and "active_reminders {" in dynamic and NOTE in dynamic


async def test_a_project_run_that_carries_the_routers_keys_sends_neither_the_facts_nor_the_reminders(monkeypatch):
    """Smart enforces it itself: a project run whose context carries the Router's `enriched_context` and `agent_notes`
    (whoever put them there) sends neither, in the system prompt or in the turn note. The same keys on a main-chat run
    reach the prompt after the cache boundary, so the builder would render them."""
    s = await project_seam(monkeypatch, envelope("Roof first.", "Roof first."), envelope("Noted.", "Noted."),
                           router_script=[])
    project_keys = {HISTORY_SESSION_ID_KEY: project_session_id(USER, SLUG), HISTORY_WINDOW_KEY: HISTORY_WINDOW_FULL,
                    PROJECT_EXECUTION_KEY: PROJECT_SETTING.model_dump(mode="json")}

    project = await s.world.coordinator.route_message(smart_message(
        "plan the shed", user_id=USER, account_id=ACCOUNT, session_id=f"{USER}:{PROJECT_CHANNEL}",
        **ROUTER_KEYS, **project_keys))
    main = await s.world.coordinator.route_message(smart_message(
        "plan the shed", user_id=USER, account_id=ACCOUNT, session_id=f"{USER}:{MAIN_CHANNEL}", **ROUTER_KEYS))

    require(scripted_out(s.smart_llm), "Smart's script was used exactly")
    assert project.status == AgentStatus.SUCCESS and main.status == AgentStatus.SUCCESS
    project_request, main_request = s.smart_llm.requests
    sent = request_text(project_request)
    assert FACT not in sent and NOTE not in sent
    assert "query_specific_context" not in sent and "active_reminders" not in sent
    _, dynamic = split(main_request)
    assert f"- {FACT}" in dynamic.splitlines() and "active_reminders {" in dynamic and NOTE in dynamic
