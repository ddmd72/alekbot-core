"""A project's prompt is kept in the cache only while the talk may go on
(docs/04_solution_strategy/decisions/project_cache_follows_the_talk.md), over the prefix world: a real Smart below a
scripted model, the real `notify`, session target, project store, keep-alive scheduler, runner and ping agent. The queue
is the real `GcpTaskQueue` over the Cloud Tasks client fake that refuses a repeated name. The scripted model answers the
keep-alive interval as the real adapter of its provider does."""
import logging
import time
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

import pytest

import src.services.project_session_service as session_module
from src.adapters.claude_adapter import ClaudeAdapter
from src.adapters.firestore_long_turn_registry import FirestoreLongTurnRegistry
from src.adapters.openai_adapter import OpenAIAdapter
from src.agents.project_keepalive_agent import create_project_keepalive_agent, keepalive_message
from src.domain.agent import AgentMessage, AgentResponse, AgentStatus
from src.domain.exceptions import LLMClientError, TranscriptLockedError
from src.domain.llm import CacheLifetime, LLMRequest, LLMResponse, UsageMetadata
from src.domain.notification_kind import NotificationKind
from src.domain.project import ProjectExecutionSetting, ProjectTurn, RequestFrame, TurnKind
from src.domain.project_cache_schedule import project_cache_lifetime
from src.domain.project_keepalive import KEEPALIVE_TASK
from src.domain.project_turn_keys import PROJECT_EXECUTION_KEY, REQUEST_FRAME_METADATA_KEY, TALK_FOLLOWS_KEY
from src.domain.user import PerformanceTier
from src.infrastructure.notification_sla import NOTIFICATION_SLA
from src.infrastructure.task_execution_resolver import ExecutionOverride, project_execution_override, run_execution_override
from src.services.project_keepalive_scheduler import ProjectKeepaliveScheduler
from src.services.project_keepalive_task import ProjectKeepaliveTask
from src.services.project_session_target import ProjectSessionTarget, ProjectTarget
from src.services.user_notification_service import UserNotificationService
from tests.support.clock_instants import pin_datetime
from tests.support.firestore_eval import EvalDb
from tests.support.prod_graph import prod_graph  # noqa: F401 (fixture)
from tests.support.recording_task_queue import make_task_queue
from tests.support.scripted_llm import ScriptedLLM, tools
from tests.unit.agents.core.project_prefix_world import _NOTIFY, ACCOUNT, ANSWER, OWN, ROOM, SLUG, USER, ZONE, PrefixWorld
from tests.unit.agents.core.test_smart_project_prefix import WIRE_FIELDS, _own, _texts, _wire
from tests.unit.agents.test_project_keepalive_agent import PROVIDERS, STORE_CLOCK, Resolver
from tests.unit.coaching.day_world import DayWorld
from tests.unit.coaching_types.learning.test_tutor_call_review_task import PAYLOAD as CALL_PAYLOAD, _world as call_world

SMART = f"smart_response_agent_{USER}"
ADAPTERS = {"claude": ClaudeAdapter(api_key="test-key"), "openai": OpenAIAdapter(api_key="test-key")}
ANSWERED = tools(("deliver_response", {"response": ANSWER}))
SILENT = tools(("deliver_response", {"response": ""}))
HIT = UsageMetadata(prompt_tokens=10, cache_read_tokens=1000, cache_creation_tokens=10, completion_tokens=0)
OWN_SETTING = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE, thinking_effort="low")


class _Model(ScriptedLLM):
    """The scripted model with its provider's own keep-alive interval."""

    def __init__(self, provider: str, answer: Any) -> None:
        super().__init__([answer])
        self._adapter = ADAPTERS[provider]

    def cache_keepalive_s(self, model_name: str, lifetime: CacheLifetime) -> Optional[int]:
        return self._adapter.cache_keepalive_s(model_name, lifetime)


class TalkWorld(PrefixWorld):
    """The prefix world with the keep-alive wired as production wires it."""

    def __init__(self, provider: str = "claude") -> None:
        super().__init__(provider)
        queue, self.client = make_task_queue()
        self.scheduler = ProjectKeepaliveScheduler(queue, lambda: True)
        self.target = ProjectSessionTarget(self.bindings, self.sessions, keepalive=self.scheduler)
        self.notifier = UserNotificationService(
            state_repo=self.state, channel_factory=self.channels, coordinator=self, notification_sla=NOTIFICATION_SLA,
            session_store=self.chat, project_target=self.target)
        self.messages: List[AgentMessage] = []
        self.responses: List[AgentResponse] = []
        self.answer: Any = ANSWERED
        self.rotates_to: Optional[str] = None                 # the project's provider goes down; this one answers
        self.keepalive = ProjectKeepaliveTask(
            store=self.store, users=self, long_turns=FirestoreLongTurnRegistry(EvalDb(), "eval_long_turns"),
            scheduler=self.scheduler, run_ping=self._run_ping)
        self.pings: List[LLMRequest] = []

    async def get_user(self, user_id: str) -> Any:
        return SimpleNamespace(is_active=True, account_id=ACCOUNT) if user_id == USER else None

    async def route_message(self, message, process=None):
        llm = _Model(self.provider, self.answer)
        agent = (process or self.process).smart(llm)
        if self.rotates_to is not None:
            down, llm = _Model(self.provider, TranscriptLockedError("claude", LLMClientError("down"), 1)), _Model(self.rotates_to, self.answer)
            agent = (process or self.process).smart(down)
            agent.resolver.next_provider_override = self._rotation(llm)
        response = await agent.execute(message)
        assert llm.pending() == 0 and llm.unanswered == 0
        self.requests.append(llm.requests[0])
        self.messages.append(message)
        self.responses.append(response)
        return response

    def _rotation(self, llm: _Model):
        """The resolver's rotation: the other provider's model, at the lifetime Smart asks for again."""
        def override(*, thinking_effort, cache_lifetime, **_asked) -> ExecutionOverride:
            assert self.rotates_to is not None
            ctx = Resolver(llm, self.rotates_to, *PROVIDERS[self.rotates_to]).context_builder.resolve_for_task(
                "smart", None, SimpleNamespace(), cache_lifetime=cache_lifetime)
            return ExecutionOverride.for_context(ctx, thinking_effort)
        return override

    async def background(self, kind: str = "project_reminder", **over: Any):
        return await self.notifier.notify(USER, ACCOUNT, agent_id_override=SMART, **{**_NOTIFY[kind], **over})

    async def _run_ping(self, user_id, account_id, slug, seq, generation) -> AgentResponse:
        """The real ping agent over a model that reports a cache hit."""
        llm = _Model(self.provider, LLMResponse(text="", usage_metadata=HIT))
        resolver = Resolver(llm, self.provider, self.model, self.capabilities)
        ctx = resolver.context_builder.resolve_for_task("smart", None, SimpleNamespace())
        agent = create_project_keepalive_agent(user_id=user_id, execution_context=ctx, resolver=resolver,  # type: ignore[arg-type]
                                               user_config=None, sessions=self.sessions, user_timezone=ZONE)  # type: ignore[arg-type]
        response = await agent.process(keepalive_message(user_id, account_id, slug, seq, generation))
        self.pings += llm.requests
        return response

    async def deliver(self, ping: Dict[str, Any]) -> str:
        body, status = await self.keepalive(ping, {})
        assert status == 200
        return body["status"]

    def enqueued(self) -> List[Dict[str, Any]]:
        return [body for task_type, body in self.client.worker_tasks() if task_type == KEEPALIVE_TASK]

    async def frame(self) -> Optional[RequestFrame]:
        return await self.sessions.get_request_frame(USER, SLUG)

    async def last_turn(self) -> ProjectTurn:
        return (await self.sessions.load_session(USER, SLUG)).turns[-1]

    def lifetime(self) -> CacheLifetime:
        """The lifetime the last run's request asked its provider for."""
        config = self.requests[-1].cache_config
        assert config is not None and config.enabled
        return config.lifetime


@pytest.fixture
async def world() -> TalkWorld:
    w = TalkWorld()
    await w.create()
    return w


# ------------------------------------------------------------------------------------------------ the lifetime

def test_the_lifetime_is_long_only_when_the_talk_may_go_on():
    assert project_cache_lifetime(True) is CacheLifetime.LONG
    assert project_cache_lifetime(False) is CacheLifetime.STANDARD


@pytest.mark.parametrize("override", [project_execution_override, run_execution_override])
@pytest.mark.parametrize("told, lifetime", [
    ({}, CacheLifetime.LONG), ({"talk_follows": True}, CacheLifetime.LONG),
    ({"talk_follows": False}, CacheLifetime.STANDARD),
])
def test_an_execution_carries_its_runs_lifetime_to_the_provider(override, told, lifetime):
    model, capabilities = PROVIDERS["claude"]
    resolver = Resolver(_Model("claude", ANSWERED), "claude", model, capabilities)
    made = override(resolver.context_builder, None, OWN_SETTING, **told)
    assert made.cache_lifetime is made.execution_context.cache_lifetime is lifetime
    assert made.pinned and made.thinking_effort == "low"


@pytest.mark.parametrize("told, lifetime", [
    ({}, CacheLifetime.LONG), ({"talk_follows": False}, CacheLifetime.STANDARD),
    ({"post": False}, CacheLifetime.STANDARD),
    ({"run_execution": OWN_SETTING}, CacheLifetime.LONG),
    ({"run_execution": OWN_SETTING, "talk_follows": False}, CacheLifetime.STANDARD),
    ({"run_execution": OWN_SETTING, "post": False}, CacheLifetime.STANDARD),
])
async def test_a_background_run_asks_the_provider_for_its_own_lifetime(world, told, lifetime):
    await world.background(**told)
    assert world.lifetime() is lifetime
    context = world.messages[-1].context
    assert PROJECT_EXECUTION_KEY in context
    assert context.get(TALK_FOLLOWS_KEY, "absent") == ("absent" if lifetime is CacheLifetime.LONG else False)


async def test_an_owner_turn_is_kept_long(world):
    await world.owner_turn(OWN[0])
    assert world.lifetime() is CacheLifetime.LONG and TALK_FOLLOWS_KEY not in world.messages[-1].context


async def test_the_frames_interval_is_its_runs_own_whoever_built_the_generations_prefix(world):
    def interval() -> Optional[int]:
        return world.responses[-1].metadata[REQUEST_FRAME_METADATA_KEY].keepalive_s

    await world.background(post=False)                        # builds and stores the generation's prefix
    assert interval() is None
    await world.owner_turn(OWN[0])                            # sends that prefix
    assert world.requests[1].system_instruction == world.requests[0].system_instruction
    assert interval() == 3300 and (await world.frame()).keepalive_s == 3300

    await world.cut()
    await world.owner_turn(OWN[1])                            # the other way round: a kept run builds the next one
    await world.background(post=False)
    assert world.requests[3].system_instruction == world.requests[2].system_instruction
    assert interval() is None


# ------------------------------------------------------------------------------------------------ notify

async def test_a_posted_run_keeps_its_frame_and_starts_the_pings(world):
    await world.owner_turn(OWN[0])
    owner_frame = await world.frame()

    assert (await world.background()).delivered is True

    turn, frame = await world.last_turn(), await world.frame()
    assert turn.kind is TurnKind.BACKGROUND and turn.seq > owner_frame.owner_seq
    assert frame.owner_seq == turn.seq and frame.keepalive_s == 3300
    assert (frame.system_prompt, frame.tools, frame.response_schema, frame.model, frame.generation_key) == (
        owner_frame.system_prompt, owner_frame.tools, owner_frame.response_schema, owner_frame.model,
        owner_frame.generation_key)                           # the fold resends the same prefix from either
    [ping] = world.enqueued()
    assert {k: v for k, v in ping.items() if k not in ("task_type", "deadline")} == {
        "user_id": USER, "slug": SLUG, "generation": 0, "seq": turn.seq, "provider": "claude", "model": world.model,
        "interval_s": 3300, "ping": 1}
    assert ping["deadline"] == int(turn.created_at.timestamp()) + 2 * 60 * 60
    delay = world.client.create_task_requests[-1]["task"]["schedule_time"].seconds - time.time()
    assert 3290 < delay <= 3300


@pytest.mark.parametrize("told, answer, stored", [
    ({"talk_follows": False}, ANSWERED, True),                # a call's review: posted, not followed
    ({"post": False}, ANSWERED, False),                       # a plan run
    ({}, SILENT, False),                                      # a reminder that chose to say nothing
    ({}, LLMClientError("refused"), False),                   # a failed run
    ({"run_execution": OWN_SETTING}, ANSWERED, True),         # posted, but on another setting: not the project's prefix
], ids=["no_talk", "not_posted", "silent", "failed", "own_setting"])
async def test_a_run_no_talk_goes_on_from_leaves_the_owners_frame_and_sends_no_ping(world, told, answer, stored):
    await world.owner_turn(OWN[0])
    before, owner_seq = await world.frame(), (await world.last_turn()).seq
    world.answer = answer

    result = await world.background(**told)

    assert result.delivered is stored
    assert ((await world.last_turn()).seq > owner_seq) is stored
    assert await world.frame() == before and world.enqueued() == []


@pytest.mark.parametrize("kind", ["project_reminder", "external_task_delivery"])     # by its project; by its channel
@pytest.mark.parametrize("rotates_to, kept", [("openai", False), (None, True)])
async def test_only_a_run_on_the_projects_own_provider_replaces_the_owners_frame(world, kind, rotates_to, kept):
    """The fold could not resend a frame of the provider a run failed over to: the owner's stays for it."""
    await world.owner_turn(OWN[0])
    before = await world.frame()
    world.rotates_to = rotates_to

    assert (await world.background(kind)).delivered is True

    turn, frame = await world.last_turn(), await world.frame()
    ran_on = world.responses[-1].metadata[REQUEST_FRAME_METADATA_KEY].provider
    assert ran_on == (rotates_to or "claude") and world.lifetime() is CacheLifetime.LONG
    assert turn.kind is TurnKind.BACKGROUND and frame.provider == "claude"
    assert (frame.owner_seq == turn.seq) is kept and (frame == before) is not kept
    assert [p["seq"] for p in world.enqueued()] == ([turn.seq] if kept else [])


@pytest.mark.parametrize("told", [{}, {"talk_follows": False}])
async def test_a_run_into_an_ordinary_channel_knows_nothing_of_the_projects_cache(world, told):
    result = await world.notifier.notify(USER, ACCOUNT, agent_id_override=SMART, kind=NotificationKind.EXTERNAL_TASK,
                                         system_alert="The felt price is in.", **told)
    assert result.delivered is True and world.channels.channels[("slack", "D0PRIMARY")].texts
    context = world.messages[-1].context
    assert TALK_FOLLOWS_KEY not in context and PROJECT_EXECUTION_KEY not in context
    assert await world.frame() is None and world.enqueued() == []


# ------------------------------------------------------------------------------------------------ keep_warm

TARGET = ProjectTarget(USER, SLUG, channel_id=ROOM)


async def _background_turn(world: TalkWorld) -> ProjectTurn:
    turn = await world.target.append_background(TARGET, turn_id="run-1", text="Check the shed roof.", answer="It holds.")
    assert turn is not None
    return turn


async def _unstamped_frame(world: TalkWorld) -> RequestFrame:
    return (await world.frame()).model_copy(update={"owner_seq": 0})


async def test_a_frame_that_was_not_saved_is_logged_and_starts_no_ping(world, monkeypatch, caplog):
    await world.owner_turn(OWN[0])
    frame, before, turn = await _unstamped_frame(world), await world.frame(), await _background_turn(world)

    async def down(*_args):
        raise RuntimeError("store down")

    with monkeypatch.context() as broken, caplog.at_level(logging.ERROR):
        broken.setattr(world.store, "save_request_frame", down)
        await world.target.keep_warm(TARGET, turn, frame)
    assert any("request frame not stored for garden-shed" in r.getMessage() for r in caplog.records)
    assert await world.frame() == before and world.enqueued() == []


async def test_the_frame_of_a_later_turn_stays_and_no_ping_starts(world):
    await world.owner_turn(OWN[0])
    turn = await _background_turn(world)
    await world.owner_turn(OWN[1])                            # the owner answered before the frame was kept
    later = await world.frame()

    await world.target.keep_warm(TARGET, turn, await _unstamped_frame(world))

    assert later.owner_seq > turn.seq and await world.frame() == later and world.enqueued() == []


async def test_without_a_turn_or_a_frame_nothing_is_kept(world):
    await world.owner_turn(OWN[0])
    before = await world.frame()
    turn = await _background_turn(world)
    await world.target.keep_warm(TARGET, None, before)
    await world.target.keep_warm(TARGET, turn, None)
    assert await world.frame() == before and world.enqueued() == []


# ------------------------------------------------------------------------------------------------ the pings

@pytest.fixture
async def pinged() -> TalkWorld:
    """An owner turn, then a posted run, on the provider whose chain holds a second ping."""
    w = TalkWorld("openai")
    await w.create()
    await w.owner_turn(OWN[0])
    await w.background()
    return w


async def test_a_background_turns_chain_runs_after_an_earlier_owner_turn(pinged):
    state = (await pinged.store.get_project(USER, SLUG)).session
    [first] = pinged.enqueued()
    assert state.last_owner_seq < first["seq"]

    assert await pinged.deliver(first) == "pinged"

    assert len(pinged.pings) == 1
    assert [(p["seq"], p["ping"]) for p in pinged.enqueued()] == [(first["seq"], 1), (first["seq"], 2)]


async def test_a_background_turns_chain_runs_in_a_project_the_owner_never_wrote_in():
    world = TalkWorld()
    await world.create()
    await world.background()
    assert (await world.store.get_project(USER, SLUG)).session.last_owner_seq is None
    assert await world.deliver(world.enqueued()[0]) == "pinged"


async def test_the_chain_stops_once_the_owner_has_answered(pinged):
    await pinged.owner_turn(OWN[1])
    assert await pinged.deliver(pinged.enqueued()[0]) == "superseded"
    assert pinged.pings == [] and len(pinged.enqueued()) == 1


async def test_the_chain_stops_while_the_owner_is_being_answered(pinged):
    assert await pinged.store.mark_owner_turn_started(USER, SLUG, datetime.now(timezone.utc))
    assert await pinged.deliver(pinged.enqueued()[0]) == "superseded"
    assert pinged.pings == [] and len(pinged.enqueued()) == 1


async def test_the_owner_turns_older_chain_ends_at_the_background_turns_frame(pinged):
    [first] = pinged.enqueued()
    owner_seq = (await pinged.store.get_project(USER, SLUG)).session.last_owner_seq
    assert await pinged.deliver({**first, "seq": owner_seq}) == "stale_frame"
    assert pinged.pings == [] and len(pinged.enqueued()) == 1


def _bare(content: Any) -> Any:
    """Message content without the cache marks, which move with the request's end."""
    if not isinstance(content, list):
        return content
    return [{k: v for k, v in block.items() if k not in ("cache_control", "prompt_cache_breakpoint")} for block in content]


@pytest.mark.parametrize("provider", ["claude", "openai"])
@pytest.mark.parametrize("kind", ["project_reminder", "external_task_delivery"])
async def test_a_background_turns_ping_is_the_next_owner_turns_prefix_byte_for_byte(monkeypatch, provider, kind):
    """`external_task_delivery` sent its live alert after its own words: the ping re-sends the own words alone."""
    pin_datetime(monkeypatch, session_module, STORE_CLOCK)      # only the stored instant can make the stamps match
    world = TalkWorld(provider)
    await world.create()
    await world.owner_turn(OWN[0])
    await world.background(kind)
    seq = (await world.last_turn()).seq
    assert (await world._run_ping(USER, ACCOUNT, SLUG, seq, 0)).status is AgentStatus.SUCCESS
    [ping] = world.pings
    run, nxt = world.requests[-1], await world.owner_turn(OWN[1])

    cut = len(ping.messages) - 1
    assert cut == len(run.messages) - 1 == 2 and ping.prefill_only
    assert ping.cache_config == nxt.cache_config and ping.cache_config.lifetime is CacheLifetime.LONG
    assert [(m.role, _texts(m)) for m in ping.messages[:cut]] == [(m.role, _texts(m)) for m in nxt.messages[:cut]]
    assert _own(ping.messages[cut]) == _texts(nxt.messages[cut]) == _own(run.messages[cut])

    ping_wire, next_wire = await _wire(provider, ping), await _wire(provider, nxt)
    for field in WIRE_FIELDS[provider]:
        assert ping_wire.get(field) == next_wire.get(field), field
    key = "messages" if provider == "claude" else "input"
    sent, resent = ping_wire[key], next_wire[key][:len(ping_wire[key])]
    assert [_bare(m["content"]) for m in sent[:-1]] == [_bare(m["content"]) for m in resent[:-1]]
    own = _bare(resent[-1]["content"])
    assert own and _bare(sent[-1]["content"])[:len(own)] == own


# ------------------------------------------------------------------------------------------------ who says what

async def test_the_calls_review_says_no_talk_follows_and_the_days_message_does_not(kit_db):
    review = call_world()
    await review.task(dict(CALL_PAYLOAD), {})
    [run] = review.notes.runs
    assert run["talk_follows"] is False

    day = DayWorld(kit_db)
    await day.programme()
    await day.run_day()
    [message] = day.notify.calls
    assert message.get("talk_follows", True) is True and message.get("post", True) is True


@pytest.mark.slow
async def test_production_keeps_a_background_turn_warm_with_the_chat_turns_scheduler(prod_graph):  # noqa: F811
    app = prod_graph.app
    scheduler = app.projects.keepalive_scheduler
    assert scheduler is not None and app.notification_service._project_target._keepalive is scheduler
