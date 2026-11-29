"""The chain (EXTERNAL_TASK_QUEUE_RFC §5.3): an owner's chat turn through Smart's engine to the coordinator, which builds
the task specialist lazily through the factory's own `create_agent_on_demand`; every chat hand-off waits for the owner's
confirmation, the owner's receipt reaches Smart's delivery items, the confirmation code reaches no model, and a worker's
result read through the specialist reaches Smart inside its outside-content wrapper.

Fixture: the real registry and coordinator, the real factory builder on a stand-in factory object, the real
`ExternalTaskAgent` and `ExternalTaskService` over the fakes of `tests/support/external_task_world.py`; Smart and the
specialist are scripted models. A web search is answered by the coordinator stand-in itself. Alex Doe is `usr-1`.
"""
import time
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.adapters.slack.interactive_message_adapter import SlackInteractiveMessageAdapter
from src.agents.alek_gateway_agent import AlekGatewayAgent
from src.agents.base_agent import BaseAgent
from src.agents.lelik_agent import LelikAgent
from src.composition.user_agent_factory import UserAgentFactory, _UserContext
from src.domain.agent import AgentConfig, AgentIntent, AgentMessage, AgentResponse, AgentStatus
from src.domain.external_task import ExternalTaskStatus
from src.domain.external_task_entry import TaskEntry
from src.domain.external_task_receipt import EXTERNAL_TASK_RECEIPT_DELIVERY
from src.domain.llm import Message, MessagePart
from src.domain.notification import NotificationChannel
from src.domain.untrusted_text import EXTERNAL_REMINDER
from src.domain.user import UserBotConfig
from src.domain.voice_errand import SEND_TO_CHAT, SEND_TO_CHAT_RUN_ORIGIN
from src.domain.voice_provider_profile import VOICE_PROVIDER_PROFILES
from src.handlers.agent_worker_handler import AgentWorkerHandler
from src.infrastructure.agent_coordinator import AgentCoordinator
from src.infrastructure.agent_manifest import ALEK, ALL_DESCRIPTORS, EXTERNAL_TASKS, LELIK, VOICE_CALL_CHAIN, Intent
from src.infrastructure.agent_registry import AgentRegistry
from src.infrastructure.interactive_message_router import InteractiveMessageRouter
from src.infrastructure.notification_sla import NOTIFICATION_SLA
from src.ports.agent_factory_port import AgentFactoryPort
from src.services.localization_service import LocalizationService
from src.services.user_notification_service import UserNotificationService
from tests.support.external_task_world import ORIGIN, TEXT, TITLE, USER_ID, ExternalTaskWorld, NOTE
from tests.support.recording_task_queue import make_task_queue
from tests.support.scripted_llm import ScriptedLLM, execution_context, text, tool_results, tools
from tests.support.tool_e2e import StubPromptBuilder, smart_message, smart_rig
from tests.support.model_settings import resolved

S = ExternalTaskStatus
HAND_OFF = ("delegate_to_specialist", {"intent": Intent.WORK_WITH_EXTERNAL_TASKS,
                                       "query": f"Hand this to research, word for word: {TEXT}"})
CREATE = ("create_external_task", {"worker": "research", "title": TITLE, "text": TEXT, "note": NOTE})
WEB = ("delegate_to_specialist", {"intent": "search_web", "query": "irrigation kits"})


class _Coordinator(AgentCoordinator):
    """The real coordinator; a web search is answered here (its specialist is not under test)."""

    async def handle_delegation(self, intent, query, context, calling_agent_id):
        if intent == "search_web":
            return AgentResponse.success(task_id="t", agent_id="web", result="Three kits compared on a vendor page.")
        return await super().handle_delegation(intent, query, context, calling_agent_id)


class _Factory(AgentFactoryPort):
    def __init__(self, fake: SimpleNamespace) -> None:
        self.fake = fake

    async def create_agent_on_demand(self, agent_type: str, user_id: str) -> bool:
        return await UserAgentFactory.create_agent_on_demand(self.fake, agent_type, user_id)


def _chain(world: ExternalTaskWorld, specialist_llm: ScriptedLLM, notifications=None) -> AgentCoordinator:
    registry = AgentRegistry()
    for descriptor in ALL_DESCRIPTORS:
        registry.register(descriptor)
    coordinator = _Coordinator(registry=registry)
    context_builder = MagicMock()
    context_builder.build.return_value = execution_context(specialist_llm, "external_tasks")
    profile = SimpleNamespace(config=UserBotConfig(external_tasks_enabled=True))
    ctx = _UserContext(user_profile=profile, prompt_builder=StubPromptBuilder("TASK SPECIALIST PROMPT"), model_settings=resolved(profile.config))
    fake = SimpleNamespace(
        _cache={USER_ID: {"_user_context": ctx, "_lazy_agent_ids": [], "last_used": time.time()}},
        _creation_locks={}, _LAZY_BUILDERS=UserAgentFactory._LAZY_BUILDERS,
        _LAZY_AGENT_IDS=UserAgentFactory._LAZY_AGENT_IDS, coordinator=coordinator, prompt_content_store=None,
        quota_service=None, context_builder=context_builder, external_tasks=world.service,
        notification_service=notifications)
    coordinator.set_agent_factory(_Factory(fake))
    return coordinator


async def _turn(world, smart_script, specialist_script, history=()):
    smart_llm, specialist_llm = ScriptedLLM(smart_script), ScriptedLLM(specialist_script)
    sessions = SimpleNamespace(load_session=_sessions(list(history)))
    smart = smart_rig(smart_llm, user_id=USER_ID, coordinator=_chain(world, specialist_llm), session_store=sessions,
                      user_config=UserBotConfig(external_tasks_enabled=True))
    response = await smart.execute(smart_message(
        "hand the irrigation comparison to research", user_id=USER_ID, account_id="acc-1",
        session_id=f"{USER_ID}:C-garden", origin_platform="slack", origin_channel_id="C-garden"))
    assert response.status is AgentStatus.SUCCESS
    for llm in (smart_llm, specialist_llm):
        assert llm.unanswered == 0 and llm.pending() == 0
    return response, smart_llm, specialist_llm


def _sessions(history):
    async def load(session_id):
        return SimpleNamespace(history=history)
    return load


async def test_a_chat_hand_off_after_a_web_search_waits_for_the_owner_and_the_receipt_reaches_smart():
    world = await ExternalTaskWorld().seed()
    response, smart_llm, specialist_llm = await _turn(
        world, [tools(WEB), tools(HAND_OFF), text("It waits for your confirmation.")],
        [tools(CREATE), text("Held for the owner.")])

    [task] = world.tasks.tasks.values()
    assert task.status is S.HELD and task.text == TEXT and task.origin == ORIGIN
    [item] = [i for i in response.delivery_items if i.type == EXTERNAL_TASK_RECEIPT_DELIVERY]
    code = item.data["command"].split()[-1]
    for llm in (smart_llm, specialist_llm):
        assert all(code not in str(result) for _, result in tool_results(llm))     # no model reads the code
    assert code not in str(response.metadata)
    assert set(response.metadata) <= {"model", "tokens", "response_length", "response_summary",
                                      "response_summary_task"}   # no tool's history key
    assert task.task_id not in str(response.metadata)


async def test_the_next_turns_hand_off_waits_for_the_owner_too():
    world = await ExternalTaskWorld().seed()
    await _turn(world, [tools(HAND_OFF), text("It waits for your confirmation.")], [tools(CREATE), text("Pending.")])
    second, _, _ = await _turn(world, [tools(HAND_OFF), text("This one waits too.")], [tools(CREATE), text("Pending.")],
                               history=[Message(role="user", parts=[MessagePart(text="hand it over")]),
                                        Message(role="model", parts=[MessagePart(text="It waits.")])])
    assert [t.status for t in world.tasks.tasks.values()] == [S.HELD, S.HELD]
    assert len([i for i in second.delivery_items if i.type == EXTERNAL_TASK_RECEIPT_DELIVERY]) == 1


async def test_reading_a_result_through_the_specialist_reaches_smart_wrapped():
    world = await ExternalTaskWorld().seed()
    task = await world.service.create(USER_ID, "research", "earlier", "an earlier brief", ORIGIN, entry=TaskEntry.CHAT, note=NOTE)
    await world.service.confirm(USER_ID, task.code)
    worker = next(iter(world.workers.workers.values()))
    principal = await world.service.resolve_key((await world.service.mint_key(USER_ID, worker.worker_id)).key)
    claim = await world.service.claim(principal)
    await world.service.submit(principal, task.task_id, claim.lease_id, "Kit A is cheapest.")
    read = ("delegate_to_specialist", {"intent": Intent.WORK_WITH_EXTERNAL_TASKS,
                                       "query": f"What did task {task.task_id} return?"})

    response, smart_llm, _ = await _turn(world, [tools(read), text("Kit A is cheapest.")],
                                         [tools(("get_external_task", {"task_id": task.task_id})), text("Done.")])

    [(_, answer)] = tool_results(smart_llm)
    assert EXTERNAL_REMINDER in str(answer) and 'nonce="' in str(answer) and "Kit A is cheapest." in str(answer)


# --- a request from a voice call: Lelik → the Alek gateway → the Router → Smart → the specialist ----------------------
# The real `LelikAgent.delegate_outcome` seeds the call's context, the real coordinator runs `ask_alek` into the real
# `AlekGatewayAgent`, a stand-in Router forwards to the real Smart as the Router does (the context whole), and Smart's
# hand-off reaches the real specialist through the factory's builder; the receipt goes out through the real
# `UserNotificationService` and the real Slack button adapter (its slack_sdk client mocked). The call chain each
# specialist message carries is recorded at the coordinator's dispatch.

PUMPS_TEXT = "Find heat pump installers in Springfield and what each charges"
PUMPS_HAND_OFF = ("delegate_to_specialist", {"intent": Intent.WORK_WITH_EXTERNAL_TASKS,
                                             "query": f"Hand this to research, word for word: {PUMPS_TEXT}"})
PUMPS_CREATE = ("create_external_task", {"worker": "research", "title": "Heat pumps in Springfield",
                                         "text": PUMPS_TEXT, "note": "Alex asked during a call; cheapest first."})


class _Router(BaseAgent):
    """Forwards to Smart with the context whole, as `RouterAgent` does after its classification."""

    async def can_handle(self, message):
        return True

    async def execute(self, message):
        return await self.coordinator.route_message(AgentMessage.create(
            sender=self.agent_id, recipient=f"smart_response_agent_{USER_ID}", intent=AgentIntent.QUERY,
            payload=message.payload, context={**message.context, "routed_by": self.agent_id},
            timeout_ms=message.timeout_ms))


class _ChatChannel:
    def __init__(self) -> None:
        self.platform, self.channel_id, self.posts = "slack", ORIGIN.channel_id, []

    async def send_file(self, content, filename, title, thread_id=None):
        self.posts.append(("file", filename))

    async def send_literal(self, text, thread_id=None):
        self.posts.append(("literal", text))

    async def send_message(self, text, thread_id=None, link_list=None):
        self.posts.append(("message", text))


async def test_a_voice_request_reaches_the_specialist_with_the_voice_chain_and_waits_for_the_owner_in_the_chat(
        monkeypatch):
    world = await ExternalTaskWorld().seed()
    channel, slack = _ChatChannel(), MagicMock()
    slack.chat_postMessage = AsyncMock(return_value={"ok": True, "channel": ORIGIN.channel_id, "ts": "1764400000.1"})
    factory = MagicMock()
    factory.create.side_effect = lambda platform, channel_id: channel if channel_id == ORIGIN.channel_id else None
    notifications = UserNotificationService(
        state_repo=AsyncMock(), channel_factory=factory, coordinator=None, notification_sla=NOTIFICATION_SLA,
        localization=LocalizationService(FileLocalizationAdapter()),
        task_send_buttons=InteractiveMessageRouter({"slack": SlackInteractiveMessageAdapter(slack)}))
    smart_llm, specialist_llm = ScriptedLLM([tools(PUMPS_HAND_OFF), text("It waits for you in the chat.")]), \
        ScriptedLLM([tools(PUMPS_CREATE), text("Held for the owner.")])
    coordinator = _chain(world, specialist_llm, notifications)
    seen = []
    dispatch = coordinator._execute_sync

    async def recording(base_agent_id, intent, query, context):
        seen.append((intent, list(context[AgentCoordinator.CALL_CHAIN_KEY])))
        return await dispatch(base_agent_id, intent, query, context)
    monkeypatch.setattr(coordinator, "_execute_sync", recording)
    smart = smart_rig(smart_llm, user_id=USER_ID, coordinator=coordinator, session_store=SimpleNamespace(
        load_session=_sessions([])), user_config=UserBotConfig(external_tasks_enabled=True))
    gateway = AlekGatewayAgent(config=AgentConfig(agent_id=f"{ALEK.agent_id}_{USER_ID}", agent_type=ALEK.agent_type),
                               notification_service=notifications)
    router = _Router(AgentConfig(agent_id=f"router_agent_{USER_ID}", agent_type="router"))
    persona = AsyncMock()
    persona.primary_channel.return_value = NotificationChannel(
        user_id=USER_ID, platform=ORIGIN.platform, channel_id=ORIGIN.channel_id, updated_at=datetime.now(timezone.utc))
    lelik = LelikAgent(config=AgentConfig(agent_id=f"{LELIK.agent_id}_{USER_ID}", agent_type=LELIK.agent_type),
                       telephony=AsyncMock(), from_number="+15550100", status_callback_url="https://bot.example.test/s",
                       prompt_builder=StubPromptBuilder("LELIK"), persona=persona, notifications=notifications,
                       voice_profile=VOICE_PROVIDER_PROFILES["openai"])
    for agent in (smart, gateway, router, lelik):
        agent.coordinator = coordinator
        coordinator.register_agent(agent)

    outcome = await lelik.delegate_outcome(USER_ID, "acc-1", {"intent": Intent.ASK_ALEK, "query": "find me heat pump installers"},
                                           call_context=[{"role": "user", "text": "find heat pump installers in Springfield"}])

    assert not outcome.failed and "It waits for you in the chat." in outcome.text
    for llm in (smart_llm, specialist_llm):
        assert llm.unanswered == 0 and llm.pending() == 0
    assert seen == [(Intent.ASK_ALEK, list(VOICE_CALL_CHAIN)),
                    (Intent.WORK_WITH_EXTERNAL_TASKS, [*VOICE_CALL_CHAIN, EXTERNAL_TASKS.agent_id])]
    assert VOICE_CALL_CHAIN == ("lelik_agent", "alek_agent")
    delegate = next(t for t in smart_llm.requests[0].tools if t["name"] == "delegate_to_specialist")
    assert f"\n- {Intent.WORK_WITH_EXTERNAL_TASKS}: " in delegate["description"]     # Smart was offered the queue
    [task] = world.tasks.tasks.values()
    assert (task.status, task.entry, task.text, task.origin) == (S.HELD, TaskEntry.VOICE, PUMPS_TEXT, ORIGIN)
    [(filed, filename), (lit, _)] = channel.posts                    # the command went as the button message
    assert (filed, filename, lit) == ("file", f"task-{task.task_id}.txt", "literal")
    prompt = slack.chat_postMessage.call_args.kwargs["blocks"][0]["text"]["text"]
    assert prompt.startswith("`$task send ") and prompt.split()[-1].rstrip("`") not in outcome.text


async def test_a_send_to_chat_errand_keeps_the_voice_chain_through_the_cloud_task_and_the_worker(monkeypatch):
    """The errand is ASYNC: the coordinator enqueues it through the real `GcpTaskQueue` (its JSON body, over a recording
    Cloud Tasks client), and the real `AgentWorkerHandler` runs that body into the gateway. The chain the body carries,
    the one the Router hands to Smart and the one the specialist receives are recorded."""
    world = await ExternalTaskWorld().seed()
    channel, slack = _ChatChannel(), MagicMock()
    slack.chat_postMessage = AsyncMock(return_value={"ok": True, "channel": ORIGIN.channel_id, "ts": "1764400000.2"})
    factory = MagicMock()
    factory.create.side_effect = lambda platform, channel_id: channel if channel_id == ORIGIN.channel_id else None
    notifications = UserNotificationService(
        state_repo=AsyncMock(), channel_factory=factory, coordinator=None, notification_sla=NOTIFICATION_SLA,
        localization=LocalizationService(FileLocalizationAdapter()),
        task_send_buttons=InteractiveMessageRouter({"slack": SlackInteractiveMessageAdapter(slack)}))
    smart_llm = ScriptedLLM([tools(PUMPS_HAND_OFF), text("It waits for you in the chat.")])
    specialist_llm = ScriptedLLM([tools(PUMPS_CREATE), text("Held for the owner.")])
    coordinator = _chain(world, specialist_llm, notifications)
    queue, client = make_task_queue()
    monkeypatch.setattr(coordinator, "_task_queue", queue)
    seen = []
    dispatch = coordinator._execute_sync

    async def recording(base_agent_id, intent, query, context):
        seen.append((intent, list(context[AgentCoordinator.CALL_CHAIN_KEY])))
        return await dispatch(base_agent_id, intent, query, context)
    monkeypatch.setattr(coordinator, "_execute_sync", recording)
    routed = []

    class _RecordingRouter(_Router):
        async def execute(self, message):
            routed.append((message.context.get("run_origin"), message.context.get(AgentCoordinator.CALL_CHAIN_KEY)))
            return await super().execute(message)

    smart = smart_rig(smart_llm, user_id=USER_ID, coordinator=coordinator, session_store=SimpleNamespace(
        load_session=_sessions([])), user_config=UserBotConfig(external_tasks_enabled=True))
    gateway = AlekGatewayAgent(config=AgentConfig(agent_id=f"{ALEK.agent_id}_{USER_ID}", agent_type=ALEK.agent_type),
                               notification_service=notifications)
    router = _RecordingRouter(AgentConfig(agent_id=f"router_agent_{USER_ID}", agent_type="router"))
    persona = AsyncMock()
    persona.primary_channel.return_value = NotificationChannel(
        user_id=USER_ID, platform=ORIGIN.platform, channel_id=ORIGIN.channel_id, updated_at=datetime.now(timezone.utc))
    lelik = LelikAgent(config=AgentConfig(agent_id=f"{LELIK.agent_id}_{USER_ID}", agent_type=LELIK.agent_type),
                       telephony=AsyncMock(), from_number="+15550100", status_callback_url="https://bot.example.test/s",
                       prompt_builder=StubPromptBuilder("LELIK"), persona=persona, notifications=notifications,
                       voice_profile=VOICE_PROVIDER_PROFILES["openai"])
    for agent in (smart, gateway, router, lelik):
        agent.coordinator = coordinator
        coordinator.register_agent(agent)

    ack = await lelik.delegate_outcome(USER_ID, "acc-1", {"intent": SEND_TO_CHAT, "query": "find me heat pump installers"},
                                       call_context=[{"role": "user", "text": "put heat pump installers in my chat"}])
    assert not ack.failed and seen == [] and world.tasks.tasks == {}        # enqueued, nothing ran yet
    [body] = [b for b in client.created_bodies() if b.get("task_type") == "agent_execution"]
    assert (body["agent_id"], body["intent"]) == (ALEK.agent_id, SEND_TO_CHAT)
    assert body["context"][AgentCoordinator.CALL_CHAIN_KEY] == list(VOICE_CALL_CHAIN)   # through the JSON body

    worker = AgentWorkerHandler(coordinator=coordinator, notification_service=notifications, task_queue=queue,
                                doc_delivery_service=None)
    assert (await worker.handle_task(body))["status"] == "success"

    for llm in (smart_llm, specialist_llm):
        assert llm.unanswered == 0 and llm.pending() == 0
    assert routed == [(SEND_TO_CHAT_RUN_ORIGIN, list(VOICE_CALL_CHAIN))]       # what Smart is handed
    assert seen == [(Intent.WORK_WITH_EXTERNAL_TASKS, [*VOICE_CALL_CHAIN, EXTERNAL_TASKS.agent_id])]
    delegate = next(t for t in smart_llm.requests[0].tools if t["name"] == "delegate_to_specialist")
    assert f"\n- {Intent.WORK_WITH_EXTERNAL_TASKS}: " in delegate["description"]     # Smart was offered the queue
    [task] = world.tasks.tasks.values()
    assert (task.status, task.entry, task.text, task.origin) == (S.HELD, TaskEntry.VOICE, PUMPS_TEXT, ORIGIN)
    assert [kind for kind, _ in channel.posts[:2]] == ["file", "literal"]      # the receipt, before the errand's answer
    assert channel.posts[0][1] == f"task-{task.task_id}.txt"
    assert slack.chat_postMessage.call_args.kwargs["blocks"][0]["text"]["text"].startswith("`$task send ")
