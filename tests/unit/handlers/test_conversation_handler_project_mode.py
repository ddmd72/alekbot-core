"""ConversationHandler in a project channel (PROJECT_CHANNELS_RFC §5.1, §5.2): the project binding resolves to project
mode (before the bound-agent branches), the owner's turn is stored in the project session, another member's message is
stored and not answered, and the writers that append to "the current conversation" follow the mode.

The real `ChannelBindingService` over an in-memory port, the real `ProjectSessionService` over the real
`FirestoreProjectStore` on the evaluating Firestore fake; the coordinator and the response channel are the boundary."""
import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.adapters.firestore_project_store import FirestoreProjectStore
from src.domain.agent import AgentResponse
from src.domain.channel_binding import BINDING_KIND_PROJECT, ChannelBinding
from src.domain.messaging import MessageContext, SmartResponse
from src.domain.project import (
    HISTORY_SESSION_ID_KEY, HISTORY_WINDOW_FULL, HISTORY_WINDOW_KEY, ProjectExecutionSetting, RequestFrame, TurnKind,
)
from src.domain.project_turn_keys import (
    LAST_PROMPT_TOKENS_METADATA_KEY, PROJECT_EXECUTION_KEY, REQUEST_FRAME_METADATA_KEY, TOOL_ACTIVITY_METADATA_KEY,
)
from src.domain.settings import ConsolidationSettings
from src.domain.skill import SKILL_CONTEXT_KEY
from src.domain.ui_messages import UIMessage
from src.domain.user import PerformanceTier
from src.handlers.command_services import CommandServices
from src.handlers.conversation_handler import ConversationHandler
from src.locales import en
from src.ports.channel_binding_port import ChannelBindingPort
from src.services.channel_binding_service import ChannelBindingService
from src.services.localization_service import LocalizationService
from src.services.project_session_service import ProjectSessionService
from src.domain.messaging import FileAttachment
from src.services.file_conversion_service import FileConversionService
from src.utils.file_conversion import download_alert, storage_unavailable_alert, transcription_alert
from tests.support.drive_access_stub import allow_access
from tests.support.firestore_eval import EvalDb
from tests.unit.services.test_file_conversion_service_audio import MemoryStorage, RecordingTranscriber

OWNER, MEMBER, SLUG, CHANNEL = "u1", "u2", "demo-project", "C0PROJ1"
SETTING = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE)
ANSWER = "Monday: topic alpha"
SHED_CONTEXT = {"name": "shed-check", "version": 2, "body": "Look at the roof first."}
SHED_BLOCK = '[Skill "shed-check" v2]\nLook at the roof first.'      # what `use_skill` answers with


class Bindings(ChannelBindingPort):
    def __init__(self) -> None:
        self.docs: Dict[str, ChannelBinding] = {}

    async def get(self, channel_id: str) -> Optional[ChannelBinding]:
        return self.docs.get(channel_id)

    async def save(self, binding: ChannelBinding) -> None:
        self.docs[binding.channel_id] = binding

    async def delete(self, channel_id: str) -> None:
        self.docs.pop(channel_id, None)

    async def bind_if_absent(self, binding: ChannelBinding, *, replaceable_kind: Optional[str] = None) -> bool:
        stored = self.docs.get(binding.channel_id)
        if stored is not None and (replaceable_kind is None or stored.kind != replaceable_kind):
            return False
        self.docs[binding.channel_id] = binding
        return True

    async def unbind_if(self, channel_id: str, *, kind: str, owner: Optional[str] = None,
                        slug: Optional[str] = None) -> bool:
        stored = self.docs.get(channel_id)
        if stored is None or stored.kind != kind or (owner is not None and stored.created_by != owner) \
                or (slug is not None and stored.project_slug != slug):
            return False
        del self.docs[channel_id]
        return True


def project_binding(created_by: str = OWNER, **kw: Any) -> ChannelBinding:
    return ChannelBinding(channel_id=CHANNEL, agent_type="project", intent="project", created_by=created_by,
                          kind=BINDING_KIND_PROJECT, project_slug=SLUG, **kw)


class Channel:
    platform = "slack"
    channel_id = CHANNEL

    def __init__(self) -> None:
        self.sent: List[str] = []
        self.statuses = 0

    async def send_status_with_phrase(self, *a, **kw):
        self.statuses += 1
        return "ts-1", "thinking"

    async def send_status(self, *a, **kw):
        self.statuses += 1

    async def update_status_with_phrase_and_dots(self, *a, **kw):
        return None

    async def send_message(self, text, thread_id=None, **kw):
        self.sent.append(text)

    async def send_flat_response(self, text, message_id=None, **kw):
        self.sent.append(text)

    async def send_chunked_message(self, text, *a, **kw):
        self.sent.append(text)

    async def update_message(self, *a, **kw):
        return None

    async def get_status_phrase(self, *a, **kw):
        return "thinking"

    async def send_document_link(self, url, label, thread_id=None):
        self.sent.append(label)


class World:
    def __init__(self, owner_active: bool = True, owner_allowed=None) -> None:
        self.ports = Bindings()
        self.bindings = ChannelBindingService(self.ports)
        self.store = FirestoreProjectStore(EvalDb(), "eval_projects")
        self.projects = ProjectSessionService(self.store, draw_key=lambda: "amber-falcon-river",
                                              owner_allowed=owner_allowed)
        self.contexts: List[Dict[str, Any]] = []
        self.response = AgentResponse.success(
            task_id="t1", agent_id="smart", result=SmartResponse(text=ANSWER),
            metadata={TOOL_ACTIVITY_METADATA_KEY: "Tool call: workspace({})\n\nTool result: # State",
                      LAST_PROMPT_TOKENS_METADATA_KEY: 41000})
        coordinator = MagicMock()

        async def route(message):
            self.contexts.append(message.context)
            return self.response

        coordinator.route_message = AsyncMock(side_effect=route)
        self.coordinator = coordinator
        users: Dict[str, Any] = {
            OWNER: SimpleNamespace(is_active=owner_active, display_name="Owner", config=None),
            MEMBER: SimpleNamespace(is_active=True, display_name="Member", config=None),
        }
        self.factory = MagicMock()
        self.factory.ensure_agents_for_user = AsyncMock()
        self.factory.get_session_store = MagicMock(return_value=MagicMock())
        self.factory.user_repo.get_user = AsyncMock(side_effect=lambda uid: users.get(uid))
        self.skills = MagicMock()
        self.skills.save_draft = AsyncMock(return_value=("notes", 2))
        self.geo = MagicMock()
        self.geo.issue_link = AsyncMock(return_value="https://app.example/geo/x")
        self.handler = ConversationHandler(
            coordinator=coordinator, agent_factory=self.factory, channel_binding_service=self.bindings,
            global_config=ConsolidationSettings(threshold=50, batch_size=30),
            localization=LocalizationService(FileLocalizationAdapter()),
            commands=CommandServices(projects=self.projects, skills=self.skills, geo_marks=self.geo))

    async def bind(self, binding: Optional[ChannelBinding] = None) -> None:
        await self.projects.create_project(OWNER, SLUG, "demo-template", SETTING)
        await self.bindings.bind(binding or project_binding())

    async def turns(self):
        session = await self.projects.load_session(OWNER, SLUG)
        assert session is not None
        return session.turns


def turn_context(text: str, user_id: str = OWNER, **meta: Any) -> MessageContext:
    return MessageContext(text=text, session_id=f"{user_id}:{CHANNEL}", user_id=user_id, account_id="acc-1",
                          language="en", metadata={"channel": CHANNEL, "event_type": "message",
                                                   "platform": "slack", **meta})


@pytest.fixture
def world():
    return World()


class TestSessionModeResolution:
    def test_a_project_binding_resolves_to_project_mode_and_is_not_a_bound_agent(self):
        mode = World().handler._resolve_session_mode(CHANNEL, project_binding(), "slack")
        assert (mode.project_slug, mode.project_owner_id) == (SLUG, OWNER)
        assert (mode.history_session_id, mode.history_window) == (f"project:{OWNER}:{SLUG}", HISTORY_WINDOW_FULL)
        assert mode.route_intent is None and mode.is_bound is False and mode.is_project is True
        assert (mode.write_session, mode.write_consolidation, mode.update_notification_channel, mode.use_threads) == (
            True, False, False, False)

    def test_an_agent_binding_is_not_project_mode(self):
        binding = ChannelBinding(channel_id=CHANNEL, agent_type="tutor", intent="tutor_chat", created_by=OWNER)
        assert World().handler._resolve_session_mode(CHANNEL, binding, "slack").is_project is False


class TestOwnerTurn:
    async def test_the_turn_goes_the_default_way_with_the_project_history_on_its_context(self, world):
        await world.bind()
        await world.handler.handle_message(turn_context("plan the week"), Channel())
        [context] = world.contexts
        assert context[HISTORY_SESSION_ID_KEY] == f"project:{OWNER}:{SLUG}"
        assert context[HISTORY_WINDOW_KEY] == HISTORY_WINDOW_FULL
        assert context[PROJECT_EXECUTION_KEY] == {"provider": "claude", "tier": "performance", "thinking_effort": None}
        assert context["session_id"] == f"{OWNER}:{CHANNEL}"
        assert "history" not in context

    async def test_a_project_without_a_record_puts_no_execution_on_the_context(self, world):
        await world.bindings.bind(project_binding())    # bound, but no project record
        await world.handler.handle_message(turn_context("plan the week"), Channel())
        assert world.contexts[0][PROJECT_EXECUTION_KEY] is None

    async def test_the_owner_turn_is_stored_with_activity_answer_and_prompt_size(self, world):
        await world.bind()
        channel = Channel()
        await world.handler.handle_message(turn_context("plan the week"), channel)
        [turn] = await world.turns()
        assert channel.sent == [ANSWER]
        assert (turn.kind, turn.text, turn.answer, turn.prompt_tokens) == (
            TurnKind.OWNER, "plan the week", ANSWER, 41000)
        assert turn.tool_activity == "Tool call: workspace({})\n\nTool result: # State"
        assert turn.prompt_text == f"{turn.tool_activity}\n\n{ANSWER}"
        project = await world.projects.get_project(OWNER, SLUG)
        assert project is not None
        assert project.session.last_owner_turn_started_at == turn.started_at
        assert project.session.last_finished_owner_turn_started_at == turn.started_at

    async def test_the_owner_turn_keeps_the_instant_smart_stamped_the_live_message_with(self, world):
        from src.domain.project import message_instant
        from src.domain.project_turn_keys import USER_MESSAGE_AT_METADATA_KEY

        await world.bind()
        live = datetime(2026, 11, 2, 9, 59, 59, 600000, tzinfo=timezone.utc).timestamp()
        world.response.metadata[USER_MESSAGE_AT_METADATA_KEY] = live
        await world.handler.handle_message(turn_context("Alex wants the shed roof fixed before the rain"), Channel())
        [turn] = await world.turns()
        assert turn.message_at == message_instant(live)

    @pytest.mark.parametrize("given, stored", [("native", True), ("a dict", False), (None, False)])
    async def test_the_owner_turn_keeps_the_native_items_smart_returned(self, world, given, stored):
        from src.domain.llm import NativeItems
        from src.domain.project_turn_keys import NATIVE_ITEMS_METADATA_KEY

        native = NativeItems(provider="openai", model="gpt-6.2-sol", items=[{"type": "message", "id": "msg_1"}])
        await world.bind()
        if given is not None:
            world.response.metadata[NATIVE_ITEMS_METADATA_KEY] = (
                native if given == "native" else native.model_dump(mode="json"))
        await world.handler.handle_message(turn_context("Alex wants the roofing felt ordered"), Channel())
        [turn] = await world.turns()
        assert turn.native == (native if stored else None)
        assert turn.prompt_text == f"{turn.tool_activity}\n\n{ANSWER}"

    @pytest.mark.parametrize("value", [None, "09:59", True])
    async def test_an_absent_or_malformed_instant_stores_none(self, world, value):
        from src.domain.project_turn_keys import USER_MESSAGE_AT_METADATA_KEY

        await world.bind()
        if value is not None:
            world.response.metadata[USER_MESSAGE_AT_METADATA_KEY] = value
        await world.handler.handle_message(turn_context("plan the week"), Channel())
        [turn] = await world.turns()
        assert turn.message_at is None

    @pytest.mark.parametrize("version_run, added", [(2, False), (3, True)])
    async def test_a_skill_body_goes_into_the_answer_only_when_the_kept_tool_activity_lacks_it(
            self, world, version_run, added):
        await world.bind()
        world.response.metadata.update({
            TOOL_ACTIVITY_METADATA_KEY: f"Tool call: use_skill({{}})\n\nTool result: {SHED_BLOCK}",
            SKILL_CONTEXT_KEY: [{**SHED_CONTEXT, "version": version_run}]})
        await world.handler.handle_message(turn_context("check the shed"), Channel())
        [turn] = await world.turns()
        body = SHED_BLOCK.replace(" v2]", " v3]")
        assert turn.answer == (f"{ANSWER}\n\n{body}" if added else ANSWER)
        assert SHED_BLOCK in turn.prompt_text

    async def test_a_skill_body_cut_in_the_kept_tool_activity_goes_into_the_answer_whole(self, world):
        """The marker line alone is no proof: the same name and version with half the text keeps nothing."""
        await world.bind()
        cut = SHED_BLOCK[:-5]
        world.response.metadata.update({
            TOOL_ACTIVITY_METADATA_KEY: f"Tool call: use_skill({{}})\n\nTool result: {cut}",
            SKILL_CONTEXT_KEY: [SHED_CONTEXT]})
        await world.handler.handle_message(turn_context("check the shed"), Channel())
        [turn] = await world.turns()
        assert turn.answer == f"{ANSWER}\n\n{SHED_BLOCK}"

    async def test_a_redelivered_turn_id_is_stored_once(self, world):
        await world.bind()
        for _ in range(2):
            await world.handler.handle_message(turn_context("plan the week", turn_id="ev-1"), Channel())
        assert len(await world.turns()) == 1

    async def test_a_failed_project_write_is_logged_and_the_answer_stands(self, world, monkeypatch):
        await world.bind()
        monkeypatch.setattr(world.projects, "append_owner_turn", AsyncMock(side_effect=RuntimeError("boom")))
        channel = Channel()
        await world.handler.handle_message(turn_context("plan the week"), channel)
        assert channel.sent == [ANSWER]

    async def test_a_failed_start_mark_does_not_stop_the_turn(self, world, monkeypatch):
        await world.bind()
        monkeypatch.setattr(world.projects, "mark_owner_turn_start", AsyncMock(side_effect=RuntimeError("boom")))
        await world.handler.handle_message(turn_context("plan the week"), Channel())
        [turn] = await world.turns()
        assert turn.answer == ANSWER

    async def test_a_turn_without_the_project_service_runs_and_stores_nothing(self, world):
        await world.bind()
        world.handler._projects = None
        channel = Channel()
        await world.handler.handle_message(turn_context("plan the week"), channel)
        assert channel.sent == [ANSWER] and await world.turns() == []

    async def test_a_channel_bound_by_another_instance_is_a_project_channel_on_its_next_turn(self, world):
        await world.projects.create_project(OWNER, SLUG, "demo-template", SETTING)
        await world.handler.handle_message(turn_context("one"), Channel())    # the cache now holds "not bound"
        world.ports.docs[CHANNEL] = project_binding()                         # another instance binds
        await world.handler.handle_message(turn_context("two"), Channel())
        [turn] = await world.turns()
        assert turn.text == "two"

    async def test_a_binding_change_by_another_instance_is_seen_on_the_turn_path(self, world):
        await world.bind()
        await world.handler.handle_message(turn_context("one"), Channel())    # the cache now holds the project binding
        world.ports.docs.pop(CHANNEL)                                         # another instance unbinds
        world.contexts.clear()
        await world.handler.handle_message(turn_context("two"), Channel())
        assert HISTORY_SESSION_ID_KEY not in world.contexts[0]


class TestFallbackAnswer:
    """When the routed turn failed and the fallback answered, the reply is delivered but never stored as the
    assistant's answer; the owner's message is stored with no assistant part."""

    APOLOGY = "Sorry, something went wrong; try again."
    turn_contexts: List[Any]

    def _with_fallback(self, world: World, answer: str = APOLOGY) -> None:
        self.turn_contexts = []
        fallback = MagicMock()

        async def quick(failed, context, parts, origin_platform=None, turn_context=None):
            self.turn_contexts.append(turn_context)
            if failed.status.value == "success":
                return failed
            return AgentResponse.success(task_id="t1", agent_id="quick", result=SmartResponse(text=answer))

        fallback.try_quick_fallback = AsyncMock(side_effect=quick)
        world.handler._fallback_service = fallback

    async def test_the_apology_is_delivered_and_only_the_owners_message_is_stored(self, world):
        await world.bind()
        self._with_fallback(world)
        world.response = AgentResponse.failure(task_id="t1", agent_id="smart", error="provider down")
        channel = Channel()

        await world.handler.handle_message(turn_context("plan the week"), channel)

        assert channel.sent == [self.APOLOGY]
        [turn] = await world.turns()
        assert (turn.kind, turn.text, turn.unanswered, turn.answer, turn.author_user_id) == (
            TurnKind.OWNER, "plan the week", "fallback", "", None)
        history = await world.projects.load_history(f"project:{OWNER}:{SLUG}")
        assert [(m.role, m.parts[0].text) for m in history] == [("user", "plan the week")]
        project = await world.projects.get_project(OWNER, SLUG)
        assert project is not None
        assert project.session.last_finished_owner_turn_started_at == turn.started_at
        assert not project.session.owner_turn_in_progress(turn.created_at, timedelta(minutes=30))

    async def test_the_routed_turns_context_reaches_the_fallback(self, world):
        await world.bind()
        self._with_fallback(world)
        await world.handler.handle_message(turn_context("plan the week"), Channel())
        assert self.turn_contexts == [world.contexts[0]]

    async def test_a_failed_smart_and_a_raising_quick_end_in_the_apology_and_an_unanswered_owner_turn(self, world):
        from src.services.agent_fallback_service import AgentFallbackService

        await world.bind()
        calls = []

        async def route(message):
            calls.append(message.recipient)
            if len(calls) == 1:
                world.contexts.append(message.context)
                return AgentResponse.failure(task_id="t1", agent_id="smart", error="provider down")
            raise RuntimeError("quick down")

        world.coordinator.route_message = AsyncMock(side_effect=route)
        world.handler._fallback_service = AgentFallbackService(coordinator=world.coordinator)
        channel = Channel()

        await world.handler.handle_message(turn_context("plan the week"), channel)

        assert len(calls) == 2 and channel.sent == [AgentFallbackService._APOLOGY_TEXT]
        [turn] = await world.turns()
        assert (turn.kind, turn.unanswered, turn.text) == (TurnKind.OWNER, "fallback", "plan the week")

    async def test_a_successful_routed_turn_is_stored_as_usual_with_a_fallback_service_present(self, world):
        await world.bind()
        self._with_fallback(world)
        await world.handler.handle_message(turn_context("plan the week"), Channel())
        [turn] = await world.turns()
        assert (turn.kind, turn.answer) == (TurnKind.OWNER, ANSWER)

    async def test_an_empty_owner_message_with_a_fallback_answer_stores_nothing(self, world):
        await world.bind()
        self._with_fallback(world)
        world.response = AgentResponse.failure(task_id="t1", agent_id="smart", error="provider down")
        await world.handler.handle_message(turn_context("  "), Channel())
        assert await world.turns() == []

    async def test_a_store_failure_for_the_unanswered_message_is_logged_not_raised(self, world, monkeypatch):
        await world.bind()
        self._with_fallback(world)
        world.response = AgentResponse.failure(task_id="t1", agent_id="smart", error="provider down")
        monkeypatch.setattr(world.projects, "append_unanswered_owner_turn", AsyncMock(side_effect=RuntimeError("boom")))
        channel = Channel()
        await world.handler.handle_message(turn_context("plan the week"), channel)
        assert channel.sent == [self.APOLOGY]


class TestUnreadableProjectRecord:
    """An owner turn whose project record cannot be read runs no model at all (the project may pin its execution;
    Quick's model is its own): the owner gets the fixed notice and his message is kept with no assistant part."""

    NOTICE = en.UI_STRINGS[UIMessage.PROJECT_SETTINGS_UNREADABLE.value]

    @staticmethod
    async def _unreadable(world: World, monkeypatch) -> None:
        await world.bind()
        monkeypatch.setattr(world.projects, "get_project", AsyncMock(side_effect=RuntimeError("down")))

    @pytest.mark.parametrize("fallback", [True, False])
    async def test_no_model_runs_the_owner_is_told_and_his_message_is_kept(self, world, monkeypatch, fallback):
        from src.services.agent_fallback_service import AgentFallbackService

        await self._unreadable(world, monkeypatch)
        if fallback:
            world.handler._fallback_service = AgentFallbackService(coordinator=world.coordinator)
        channel = Channel()

        await world.handler.handle_message(turn_context("plan the week"), channel)

        assert world.coordinator.route_message.await_count == 0 and world.contexts == []
        assert channel.sent == [self.NOTICE]
        [turn] = await world.turns()
        assert (turn.kind, turn.text, turn.unanswered, turn.answer) == (TurnKind.OWNER, "plan the week", "fallback", "")
        history = await world.projects.load_history(f"project:{OWNER}:{SLUG}")
        assert [(m.role, m.parts[0].text) for m in history] == [("user", "plan the week")]

    async def test_the_notice_is_in_the_owners_language(self, world, monkeypatch):
        from src.locales import uk

        await self._unreadable(world, monkeypatch)
        context = turn_context("plan the week")
        context.language = "uk"
        channel = Channel()
        await world.handler.handle_message(context, channel)
        assert channel.sent == [uk.UI_STRINGS[UIMessage.PROJECT_SETTINGS_UNREADABLE.value]]

    async def test_a_readable_record_still_routes_the_turn(self, world):
        await world.bind()
        channel = Channel()
        await world.handler.handle_message(turn_context("plan the week"), channel)
        assert world.coordinator.route_message.await_count == 1 and channel.sent == [ANSWER]


class TestMemberTurn:
    async def test_a_members_message_is_stored_under_the_owner_labelled_and_not_answered(self, world):
        await world.bind()
        channel = Channel()
        await world.handler.handle_message(turn_context("the venue changed", MEMBER, turn_id="ev-9"), channel)
        [turn] = await world.turns()
        assert (turn.kind, turn.author_user_id, turn.author_display_name) == (TurnKind.MEMBER, MEMBER, "Member")
        assert turn.text == "the venue changed"
        # The label stays outside the wrapper, the member's raw text sits alone inside it (an outside party's words).
        nonce = re.search(r'nonce="([A-Za-z0-9]{8,64})"', turn.prompt_text).group(1)
        assert turn.prompt_text == (
            f'Member: <external_content nonce="{nonce}" ref="project:member" name="Member">\n'
            f'the venue changed\n'
            f'</external_content nonce="{nonce}">')
        world.coordinator.route_message.assert_not_awaited()
        assert channel.sent == [] and channel.statuses == 0
        project = await world.projects.get_project(OWNER, SLUG)
        assert project is not None and project.session.last_owner_turn_started_at is None
        assert await world.projects.load_session(MEMBER, SLUG) is None

    async def test_an_inactive_owner_drops_the_member_turn(self):
        world = World(owner_active=False)
        await world.bind()
        await world.handler.handle_message(turn_context("the venue changed", MEMBER), Channel())
        assert await world.turns() == []

    async def test_an_unknown_owner_drops_the_member_turn(self, world):
        await world.projects.create_project(OWNER, SLUG, "demo-template", SETTING)
        await world.bindings.bind(project_binding(created_by="u-gone"))
        await world.handler.handle_message(turn_context("the venue changed", MEMBER), Channel())
        assert await world.turns() == []

    async def test_an_empty_message_is_not_stored(self, world):
        await world.bind()
        await world.handler.handle_message(turn_context("  ", MEMBER), Channel())
        assert await world.turns() == []

    async def test_a_store_failure_is_logged_not_raised(self, world, monkeypatch):
        await world.bind()
        monkeypatch.setattr(world.projects, "append_member_turn", AsyncMock(side_effect=RuntimeError("boom")))
        await world.handler.handle_message(turn_context("the venue changed", MEMBER), Channel())
        world.coordinator.route_message.assert_not_awaited()

    async def test_a_member_turn_without_an_id_gets_one(self, world):
        await world.bind()
        await world.handler.handle_message(turn_context("the venue changed", MEMBER), Channel())
        assert len(await world.turns()) == 1


class TestCommandsAndWriters:
    async def test_geo_is_refused_in_a_project_channel(self, world):
        await world.bind()
        channel = Channel()
        context = turn_context("$geo")
        context.metadata.update(channel_type="channel", slack_user_id="U1")
        await world.handler.handle_command("geo", context, channel)
        assert channel.sent == [en.UI_STRINGS[UIMessage.GEO_BOUND_CHANNEL.value]]
        world.geo.issue_link.assert_not_called()

    async def test_new_has_no_effect_in_a_project_channel(self, world):
        await world.bind()
        assert await world.handler._new_topic_takes_effect(turn_context("$new")) is False
        channel = Channel()
        await world.handler.handle_command("new", turn_context("$new"), channel)
        assert channel.sent == [en.UI_STRINGS[UIMessage.NEW_TOPIC_NO_EFFECT.value]]

    async def test_the_skill_save_note_goes_to_the_project_session(self, world):
        await world.bind()
        await world.handler.handle_command("skill save ab12", turn_context("$skill save ab12"), Channel())
        [turn] = await world.turns()
        assert turn.kind is TurnKind.BACKGROUND and turn.answer == "Saved skill notes v2."
        world.factory.get_session_store.assert_not_called()

    async def test_the_skill_save_note_stays_in_the_channel_session_elsewhere(self, world):
        store = MagicMock()
        store.append_messages_batch = AsyncMock()
        world.factory.get_session_store = MagicMock(return_value=store)
        await world.handler.handle_command("skill save ab12", turn_context("$skill save ab12"), Channel())
        assert store.append_messages_batch.await_args.kwargs["session_id"] == f"{OWNER}:{CHANNEL}"

    async def test_a_failed_binding_read_means_no_project_for_the_skill_note(self, world, monkeypatch):
        monkeypatch.setattr(world.bindings, "get", AsyncMock(side_effect=RuntimeError("down")))
        store = MagicMock()
        store.append_messages_batch = AsyncMock()
        world.factory.get_session_store = MagicMock(return_value=store)
        await world.handler.handle_command("skill save ab12", turn_context("$skill save ab12"), Channel())
        store.append_messages_batch.assert_awaited_once()


def mention_context(text: str, channel: str = CHANNEL) -> MessageContext:
    """As the Slack adapter builds an app_mention: no `channel` key, the channel under `mention_channel`."""
    return MessageContext(text=text, session_id=f"{OWNER}:{channel}", user_id=OWNER, account_id="acc-1", language="en",
                          metadata={"event_type": "app_mention", "mention_channel": channel, "platform": "slack"})


class TestMentions:
    async def test_a_mention_in_a_project_channel_is_dropped_the_message_event_carries_the_turn(self, world):
        await world.bind()
        channel = Channel()
        await world.handler.handle_message(mention_context("<@U0BOT> plan the week"), channel)
        world.coordinator.route_message.assert_not_awaited()
        assert channel.sent == [] and channel.statuses == 0 and await world.turns() == []

    async def test_a_mention_elsewhere_runs_as_before(self, world):
        await world.bind()
        channel = Channel()
        await world.handler.handle_message(mention_context("hello", channel="C0OTHER"), channel)
        world.coordinator.route_message.assert_awaited_once()
        assert HISTORY_SESSION_ID_KEY not in world.contexts[0]

    async def test_a_failed_binding_read_drops_the_mention_and_logs(self, world, monkeypatch, caplog):
        await world.bind()
        monkeypatch.setattr(world.bindings, "get_fresh", AsyncMock(side_effect=RuntimeError("down")))
        channel = Channel()
        await world.handler.handle_message(mention_context("hello"), channel)
        world.coordinator.route_message.assert_not_awaited()
        assert channel.sent == [] and await world.turns() == []
        assert "treated as a project channel" in caplog.text


class TestBindingCommandsInAProjectChannel:
    LOCKED = en.UI_STRINGS[UIMessage.PROJECT_CHANNEL_BINDING_LOCKED.value]

    @pytest.mark.parametrize("command", ["agent off", "agent tutor"])
    @pytest.mark.parametrize("sender", [OWNER, MEMBER])
    async def test_a_binding_change_is_refused_for_everyone_and_the_binding_stays(self, world, command, sender):
        await world.bind()
        channel = Channel()
        await world.handler.handle_command(command, turn_context(f"${command}", sender), channel)
        assert channel.sent == [self.LOCKED]
        assert (await world.ports.get(CHANNEL)).is_project is True

    @pytest.mark.parametrize("command", ["agent off", "agent tutor"])
    async def test_a_failed_binding_read_refuses_the_change_and_never_unbinds(self, world, monkeypatch, command, caplog):
        await world.bind()
        monkeypatch.setattr(world.bindings, "get_fresh", AsyncMock(side_effect=RuntimeError("down")))
        channel = Channel()
        await world.handler.handle_command(command, turn_context(f"${command}", OWNER), channel)
        assert channel.sent == [self.LOCKED]
        assert (await world.ports.get(CHANNEL)).is_project is True
        assert "treated as a project channel" in caplog.text

    async def test_the_status_and_list_forms_are_not_refused(self, world):
        await world.bind()
        channel = Channel()
        await world.handler.handle_command("agent", turn_context("$agent"), channel)
        assert channel.sent and channel.sent[0] != self.LOCKED

    async def test_a_binding_change_in_an_ordinary_channel_is_not_refused(self, world):
        channel = Channel()
        await world.handler.handle_command("agent off", turn_context("$agent off"), channel)
        assert channel.sent == ["Channel unbound. Normal routing restored."]

    async def test_geo_primary_and_the_status_read_the_binding_fresh(self, world):
        notifications = MagicMock()
        notifications.save_primary = AsyncMock()
        world.handler._notification_service = notifications
        await world.projects.create_project(OWNER, SLUG, "demo-template", SETTING)
        channel = Channel()
        context = turn_context("$geo")
        context.metadata.update(channel_type="im", slack_user_id="U1")
        await world.handler.handle_command("geo", context, channel)        # the cache now holds "not bound"
        assert world.geo.issue_link.await_count == 1
        world.ports.docs[CHANNEL] = project_binding()                      # another instance binds the project
        channel = Channel()
        await world.handler.handle_command("geo", context, channel)
        await world.handler.handle_command("primary", turn_context("$primary"), channel)
        assert channel.sent[0] == en.UI_STRINGS[UIMessage.GEO_BOUND_CHANNEL.value]
        assert channel.sent[1].startswith("Bound channels cannot be primary")
        notifications.save_primary.assert_not_awaited()
        assert world.geo.issue_link.await_count == 1


class TestMemberAccess:
    async def test_a_member_turn_is_stored_only_while_the_owner_is_still_allowed(self):
        allowed = {"value": True}

        async def owner_allowed(owner_id):
            return allowed["value"]

        world = World(owner_allowed=owner_allowed)
        await world.bind()
        await world.handler.handle_message(turn_context("first", MEMBER, turn_id="m1"), Channel())
        allowed["value"] = False                                            # the owner's email leaves the whitelist
        await world.handler.handle_message(turn_context("second", MEMBER, turn_id="m2"), Channel())
        assert [t.text for t in await world.turns()] == ["first"]


class TestRequestFrame:
    """The owner turn's request frame is kept for the fold (PROJECT_CHANNELS_RFC §5.5), stamped with the stored turn's
    seq; nothing else keeps one."""

    @staticmethod
    def _frame(world: World, system_prompt: str = "SYSTEM") -> RequestFrame:
        frame = RequestFrame(owner_seq=0, provider="claude", model="model-perf", thinking_effort="high",
                             system_prompt=system_prompt, tools=[{"name": "delegate_to_specialist"}],
                             response_schema={"type": "object"}, generation=0, generation_key="amber-falcon-river",
                             saved_at=datetime(2026, 11, 2, tzinfo=timezone.utc))
        world.response.metadata[REQUEST_FRAME_METADATA_KEY] = frame
        return frame

    async def test_an_owner_turn_keeps_its_frame_under_the_stored_turns_seq(self, world):
        await world.bind()
        sent = self._frame(world)
        await world.handler.handle_message(turn_context("plan the week"), Channel())
        [turn] = await world.turns()
        frame = await world.projects.get_request_frame(OWNER, SLUG)
        assert frame is not None and frame.owner_seq == turn.seq
        assert frame.model_dump(exclude={"owner_seq", "saved_at"}) == sent.model_dump(exclude={"owner_seq", "saved_at"})

    async def test_a_later_owner_turn_replaces_the_frame(self, world):
        await world.bind()
        self._frame(world, "SYSTEM one")
        await world.handler.handle_message(turn_context("plan the week", turn_id="ev-1"), Channel())
        self._frame(world, "SYSTEM two")
        await world.handler.handle_message(turn_context("and the next", turn_id="ev-2"), Channel())
        frame = await world.projects.get_request_frame(OWNER, SLUG)
        assert frame is not None and (frame.owner_seq, frame.system_prompt) == (2, "SYSTEM two")

    async def test_a_response_without_a_frame_keeps_none_and_stores_the_turn(self, world):
        await world.bind()
        await world.handler.handle_message(turn_context("plan the week"), Channel())
        assert len(await world.turns()) == 1
        assert await world.projects.get_request_frame(OWNER, SLUG) is None

    async def test_a_members_message_keeps_no_frame(self, world):
        await world.bind()
        self._frame(world)
        await world.handler.handle_message(turn_context("the venue changed", MEMBER, turn_id="ev-9"), Channel())
        assert await world.projects.get_request_frame(OWNER, SLUG) is None

    async def test_a_turn_that_was_not_stored_keeps_no_frame(self, world, monkeypatch):
        await world.bind()
        self._frame(world)
        monkeypatch.setattr(world.projects, "append_owner_turn", AsyncMock(side_effect=RuntimeError("boom")))
        await world.handler.handle_message(turn_context("plan the week"), Channel())
        assert await world.projects.get_request_frame(OWNER, SLUG) is None

    async def test_a_failed_frame_write_is_logged_and_the_turn_stands(self, world, monkeypatch, caplog):
        await world.bind()
        self._frame(world)
        monkeypatch.setattr(world.projects, "save_request_frame", AsyncMock(side_effect=RuntimeError("boom")))
        channel = Channel()
        await world.handler.handle_message(turn_context("plan the week"), channel)
        assert channel.sent == [ANSWER] and len(await world.turns()) == 1
        assert "request frame not stored" in caplog.text


class TestFoldTriggers:
    """The fold's triggers from the chat path (PROJECT_CHANNELS_RFC §5.5): the real `ProjectFoldScheduler` over the
    world's store and the real `GcpTaskQueue` on the dedup Cloud Tasks client; assertions are on the tasks created."""

    @staticmethod
    def _folds(world: World, **knobs: int):
        from src.services.project_fold_scheduler import ProjectFoldScheduler
        from tests.support.recording_task_queue import make_task_queue
        queue, client = make_task_queue()
        world.handler._project_folds = ProjectFoldScheduler(queue, world.store, **knobs)
        return client

    @staticmethod
    def _triggers(client) -> List[Any]:
        return [(body["trigger"], body["seq"]) for _, body in client.worker_tasks()]

    async def test_a_stored_owner_turn_enqueues_its_idle_fold(self, world, monkeypatch):
        monkeypatch.delenv("PROJECT_FOLD_CEILING_TOKENS", raising=False)
        await world.bind()
        client = self._folds(world)
        await world.handler.handle_message(turn_context("plan the week"), Channel())
        assert self._triggers(client) == [("idle", 1)]

    async def test_a_turn_past_the_ceiling_also_enqueues_the_ceiling_fold(self, world):
        await world.bind()
        client = self._folds(world, ceiling_tokens=40000)       # the world's turn reports 41000
        await world.handler.handle_message(turn_context("plan the week"), Channel())
        assert self._triggers(client) == [("idle", 1), ("ceiling", 1)]

    async def test_an_unanswered_owner_turn_enqueues_its_idle_fold(self, world):
        await world.bind()
        client = self._folds(world)
        TestFallbackAnswer()._with_fallback(world)
        world.response = AgentResponse.failure(task_id="t1", agent_id="smart", error="provider down")
        await world.handler.handle_message(turn_context("plan the week"), Channel())
        assert self._triggers(client) == [("idle", 1)]

    async def test_a_member_message_enqueues_nothing(self, world):
        await world.bind()
        client = self._folds(world)
        await world.handler.handle_message(turn_context("the venue changed", MEMBER), Channel())
        assert len(await world.turns()) == 1 and client.create_task_requests == []

    async def test_a_turn_that_was_not_stored_enqueues_nothing(self, world, monkeypatch):
        await world.bind()
        client = self._folds(world)
        monkeypatch.setattr(world.projects, "append_owner_turn", AsyncMock(side_effect=RuntimeError("boom")))
        await world.handler.handle_message(turn_context("plan the week"), Channel())
        assert client.create_task_requests == []

    @pytest.mark.parametrize("command", ["new", "reset"])
    async def test_the_owners_new_folds_the_session_now_and_says_so(self, world, command):
        await world.bind()
        client = self._folds(world)
        await world.handler.handle_message(turn_context("plan the week"), Channel())
        channel = Channel()
        await world.handler.handle_command(command, turn_context(f"${command}"), channel)
        assert self._triggers(client) == [("idle", 1), ("new", 1)]
        assert channel.sent == [en.UI_STRINGS[UIMessage.PROJECT_FOLD_REQUESTED.value].format(slug=SLUG)]

    async def test_a_failed_turn_note_clear_does_not_stop_the_fold(self, world, monkeypatch):
        await world.bind()
        client = self._folds(world)
        monkeypatch.setattr(world.projects, "clear_turn_note", AsyncMock(side_effect=RuntimeError("boom")))
        channel = Channel()
        await world.handler.handle_command("new", turn_context("$new"), channel)
        assert [trigger for trigger, _ in self._triggers(client)] == ["new"]
        assert channel.sent == [en.UI_STRINGS[UIMessage.PROJECT_FOLD_REQUESTED.value].format(slug=SLUG)]

    async def test_a_members_new_enqueues_nothing(self, world):
        await world.bind()
        client = self._folds(world)
        channel = Channel()
        await world.handler.handle_command("new", turn_context("$new", MEMBER), channel)
        assert client.create_task_requests == []
        assert channel.sent != [en.UI_STRINGS[UIMessage.PROJECT_FOLD_REQUESTED.value].format(slug=SLUG)]

    async def test_new_in_an_ordinary_channel_enqueues_nothing(self, world):
        client = self._folds(world)
        await world.handler.handle_command("new", turn_context("$new"), Channel())
        assert client.create_task_requests == []

    async def test_the_stored_frame_times_the_idle_fold_by_its_providers_cache(self, world):
        import time
        await world.bind()
        client = self._folds(world)
        frame = RequestFrame(owner_seq=0, provider="openai", model="gpt-6.1-sol", thinking_effort="high",
                             system_prompt="SYSTEM", generation=0, generation_key="amber-falcon-river",
                             saved_at=datetime(2026, 11, 2, tzinfo=timezone.utc), keepalive_s=1500)
        world.response.metadata[REQUEST_FRAME_METADATA_KEY] = frame
        await world.handler.handle_message(turn_context("plan the week"), Channel())
        [request] = client.create_task_requests
        assert 7190 < request["task"]["schedule_time"].seconds - time.time() <= 7200   # OpenAI: the fold at 2:00


class TestCacheKeepalive:
    """The cache keep-alive's first ping from the chat path (decisions/project_cache_keepalive.md): the real
    `ProjectKeepaliveScheduler` over the real `GcpTaskQueue` on the dedup Cloud Tasks client; scheduled from the stored
    owner turn and its stored frame only."""

    @staticmethod
    def _keepalive(world: World):
        from src.services.project_keepalive_scheduler import ProjectKeepaliveScheduler
        from tests.support.recording_task_queue import make_task_queue
        queue, client = make_task_queue()
        world.handler._project_keepalive = ProjectKeepaliveScheduler(queue, lambda: True)
        return client

    @staticmethod
    def _pings(client) -> List[Any]:
        return [(body["seq"], body["ping"], body["interval_s"], body["generation"])
                for task_type, body in client.worker_tasks() if task_type == "project_keepalive"]

    @staticmethod
    def _frame(world: World, keepalive_s: Optional[int] = 3300) -> None:
        world.response.metadata[REQUEST_FRAME_METADATA_KEY] = RequestFrame(
            owner_seq=0, provider="claude", model="model-perf", thinking_effort="high", system_prompt="SYSTEM",
            generation=0, generation_key="amber-falcon-river", keepalive_s=keepalive_s,
            saved_at=datetime(2026, 11, 2, tzinfo=timezone.utc))

    async def test_a_stored_owner_turn_with_a_stored_frame_enqueues_its_first_ping(self, world):
        await world.bind()
        client = self._keepalive(world)
        self._frame(world)
        await world.handler.handle_message(turn_context("plan the shed roof"), Channel())
        assert self._pings(client) == [(1, 1, 3300, 0)]

    async def test_a_frame_without_an_interval_enqueues_nothing(self, world):
        await world.bind()
        client = self._keepalive(world)
        self._frame(world, keepalive_s=None)
        await world.handler.handle_message(turn_context("plan the shed roof"), Channel())
        assert self._pings(client) == []

    async def test_a_turn_without_a_frame_or_whose_frame_was_not_stored_enqueues_nothing(self, world, monkeypatch):
        await world.bind()
        client = self._keepalive(world)
        await world.handler.handle_message(turn_context("plan the shed roof", turn_id="ev-1"), Channel())
        self._frame(world)
        monkeypatch.setattr(world.projects, "save_request_frame", AsyncMock(side_effect=RuntimeError("boom")))
        await world.handler.handle_message(turn_context("and the door", turn_id="ev-2"), Channel())
        assert len(await world.turns()) == 2 and self._pings(client) == []

    async def test_a_member_message_enqueues_nothing(self, world):
        await world.bind()
        client = self._keepalive(world)
        self._frame(world)
        await world.handler.handle_message(turn_context("the venue changed", MEMBER), Channel())
        assert self._pings(client) == []


class _LateChannel(Channel):
    """A channel a long turn can post its late answer to."""

    async def send_late_answer(self, text, prefix, origin, link_list=None, link=None):
        self.sent.append(text)

    async def on_long_turn(self):
        return None

    async def message_link(self, origin):
        return None


class TestLongTurnLateAnswer:
    """A project owner turn that passes the long-turn mark (LONG_RUNNING_TURNS_RFC §5.6) is stored as the normal path
    stores it (PROJECT_CHANNELS_RFC §5.3): the owner's words once, with the instant Smart stamped them with, the request
    frame and the keep-alive. The real `LongTurnService` over the real long-turn registry and the world's project
    session, on the evaluating Firestore fake; Smart is the scripted coordinator, answering after the mark."""

    LIVE = datetime(2026, 11, 2, 9, 59, 59, 600000, tzinfo=timezone.utc).timestamp()

    @staticmethod
    def _long_turns(world: World, response: AgentResponse) -> None:
        import asyncio

        from src.adapters.firestore_long_turn_registry import FirestoreLongTurnRegistry
        from src.services.long_turn_service import LongTurnService

        service = LongTurnService(FirestoreLongTurnRegistry(EvalDb(), "eval_long_turns"), MagicMock(),
                                  projects=world.projects)
        service.notice_after_s, service.heartbeat_s = 0.02, 0.01
        world.handler._long_turns = service

        async def slow(message):
            world.contexts.append(message.context)
            await asyncio.sleep(0.1)                           # past the mark: the answer goes out late
            return response

        world.coordinator.route_message = AsyncMock(side_effect=slow)

    async def test_the_late_answer_is_the_owner_turn_with_its_instant_its_frame_and_its_keepalive(self, world):
        from src.domain.project import message_instant, turns_to_history
        from src.domain.project_turn_keys import USER_MESSAGE_AT_METADATA_KEY

        await world.bind()
        pings = TestCacheKeepalive._keepalive(world)
        TestCacheKeepalive._frame(world)
        world.response.metadata[USER_MESSAGE_AT_METADATA_KEY] = self.LIVE
        self._long_turns(world, world.response)
        channel = _LateChannel()
        await world.handler.handle_message(turn_context(OWN, turn_id="slack:E1", event_time=100.1), channel)

        [turn] = await world.turns()                        # the words once: no mark pair, no late pair
        assert (turn.kind, turn.turn_id, turn.text, turn.answer) == (TurnKind.OWNER, "slack:E1", OWN, ANSWER)
        assert turn.message_at == message_instant(self.LIVE) and channel.sent[-1] == ANSWER
        said, answered = turns_to_history([turn])           # the user message the next request re-sends
        assert (said.role, [p.text for p in said.parts], said.created_at) == ("user", [OWN], self.LIVE)
        frame = await world.projects.get_request_frame(OWNER, SLUG)
        assert frame is not None and frame.owner_seq == turn.seq
        assert TestCacheKeepalive._pings(pings) == [(turn.seq, 1, 3300, 0)]
        project = await world.projects.get_project(OWNER, SLUG)
        assert project is not None and project.session.last_finished_owner_turn_started_at == turn.started_at

    async def test_the_late_answer_holds_no_second_copy_of_a_skill_body_either(self, world):
        await world.bind()
        world.response.metadata.update({
            TOOL_ACTIVITY_METADATA_KEY: f"Tool call: use_skill({{}})\n\nTool result: {SHED_BLOCK}",
            SKILL_CONTEXT_KEY: [SHED_CONTEXT]})
        self._long_turns(world, world.response)
        await world.handler.handle_message(turn_context(OWN, turn_id="slack:E1", event_time=100.1), _LateChannel())
        [turn] = await world.turns()
        assert turn.answer == ANSWER and turn.prompt_text.count(SHED_BLOCK) == 1


class _LiteralChannel(Channel):
    async def send_literal(self, text, thread_id=None):
        self.sent.append(text)


class TestNoModelNotice:
    """A switch of the project's model posts no line to the chat (decisions/chat_carries_conversation_only.md)."""

    async def test_the_first_owner_turn_after_a_switch_posts_no_model_line(self, world):
        await world.bind()
        eco = ProjectExecutionSetting(provider="openai", tier=PerformanceTier.ECO, thinking_effort="low")
        await world.store.set_execution(OWNER, SLUG, eco)
        channel = _LiteralChannel()
        await world.handler.handle_message(turn_context("plan the week"), channel)
        assert not any(line.startswith("From this message") for line in channel.sent)
        assert world.contexts[0][PROJECT_EXECUTION_KEY]["provider"] == "openai"


# --- the own words as sent: the message kinds a project channel takes ---------------------------------------------

OWN = "Alex wants the shed roof fixed before the rain"
GEO = "[Geo mark: 12 Oak Street, Springfield]"
SPOKEN = "Alex says the roofing felt is ordered"


class FileChannel(Channel):
    """A response channel whose downloads land in `paths` by url; a url it does not know does not download."""

    def __init__(self, paths: Dict[str, str]) -> None:
        super().__init__()
        self.paths = paths

    async def download_file(self, url: str, mime_type: Optional[str] = None) -> Optional[str]:
        return self.paths.get(url)


class BrokenStorage(MemoryStorage):
    async def upload(self, data: bytes, filename: str, user_id: str, content_type: str) -> str:
        raise RuntimeError("503 storage")


def attachment(name: str, mime: str, *, voice: bool = False) -> FileAttachment:
    return FileAttachment(url=f"https://files.test/{name}", mime_type=mime, filename=name, is_voice_message=voice)


@pytest.fixture
def files(tmp_path):
    paths: Dict[str, str] = {}
    for name in ("shed-plan.pdf", "roof-photo.jpg", "audio_message.m4a"):
        path = tmp_path / name
        path.write_bytes(b"%PDF-1.7 shed" if name.endswith(".pdf") else b"bytes of " + name.encode())
        paths[f"https://files.test/{name}"] = str(path)
    return paths


async def _round_trip(world: World, channel: Channel, context) -> tuple:
    """The live own-words texts (what Smart sends as content blocks), the reloaded history's, and the stored turn."""
    await world.bind()
    await world.handler.handle_message(context, channel)
    live = [p.text for p in world.contexts[0]["current_message_parts"] if p.text]
    history = await world.projects.load_history(f"project:{OWNER}:{SLUG}")
    assert history is not None and history[0].role == "user"
    [turn] = await world.turns()
    return live, [p.text for p in history[0].parts], turn


def _world(*, storage=None, transcriber=None) -> World:
    world = World()
    world.handler._file_conversion_service = FileConversionService(
        storage=storage or MemoryStorage({}), access=allow_access())
    world.handler.audio_service = transcriber
    return world


class TestOwnWordsAsSent:
    """The owner turn is stored exactly as it was sent (PROJECT_CHANNELS_RFC §5.3): the next turn re-sends the own words
    from storage, and its cache prefix holds through that message only if the reloaded parts are the live parts, byte
    for byte and with the same boundaries (the adapters send each part as its own content block). The real handler
    builds the live parts of each message kind; the coordinator records what Smart would send."""

    async def test_a_text_message_is_one_part_and_the_turn_keeps_no_parts(self, files):
        world = _world()
        live, reloaded, turn = await _round_trip(world, FileChannel(files), turn_context(OWN))
        assert live == reloaded == [OWN]
        assert (turn.text, turn.text_parts) == (OWN, [])

    async def test_text_with_attachments_is_reloaded_as_the_same_parts_with_the_same_boundaries(self, files):
        world = _world()
        context = turn_context(OWN)
        context.attachments = [attachment("shed-plan.pdf", "application/pdf"), attachment("roof-photo.jpg", "image/jpeg")]

        live, reloaded, turn = await _round_trip(world, FileChannel(files), context)

        assert len(live) == 3 and live[0] == OWN and live[1].startswith('[File: "shed-plan.pdf"')
        assert live[2].startswith('[File: "roof-photo.jpg"')
        assert reloaded == live
        assert turn.text_parts == live and turn.text == "\n\n".join(live)

    async def test_attachments_without_text_keep_the_fallback_prompt_and_the_labels_as_sent(self, files):
        world = _world()
        context = turn_context("")
        context.attachments = [attachment("shed-plan.pdf", "application/pdf"), attachment("roof-photo.jpg", "image/jpeg")]

        live, reloaded, _ = await _round_trip(world, FileChannel(files), context)

        assert len(live) == 3 and reloaded == live

    async def test_a_transcribed_voice_message_joins_the_text_and_stays_one_part(self, files):
        world = _world(transcriber=RecordingTranscriber(SPOKEN))
        context = turn_context(OWN)
        context.attachments = [attachment("audio_message.m4a", "audio/mp4", voice=True)]

        live, reloaded, turn = await _round_trip(world, FileChannel(files), context)

        assert live == reloaded == [f"{OWN}\n\n{SPOKEN}"]
        assert turn.text_parts == []

    async def test_a_lost_voice_message_alert_follows_the_text_as_its_own_part(self, files):
        world = _world(transcriber=RecordingTranscriber(""))
        context = turn_context(OWN)
        context.attachments = [attachment("audio_message.m4a", "audio/mp4", voice=True)]

        live, reloaded, _ = await _round_trip(world, FileChannel(files), context)

        assert live == reloaded == [OWN, transcription_alert("audio_message.m4a")]

    async def test_a_geo_note_leads_the_text_as_its_own_part(self, files):
        world = _world()
        context = turn_context(OWN)
        context.geo_mark_note = GEO

        live, reloaded, _ = await _round_trip(world, FileChannel(files), context)

        assert live == reloaded == [GEO, OWN]

    async def test_an_attachment_that_did_not_download_keeps_its_alert_as_its_own_part(self, files):
        world = _world()
        context = turn_context(OWN)
        context.attachments = [attachment("shed-plan.pdf", "application/pdf"), attachment("lost-sketch.pdf", "application/pdf")]

        live, reloaded, _ = await _round_trip(world, FileChannel(files), context)

        assert len(live) == 3 and live[2] == download_alert("lost-sketch.pdf")
        assert reloaded == live

    async def test_an_attachment_that_could_not_be_stored_keeps_its_note_as_its_own_part(self, files):
        world = _world(storage=BrokenStorage({}))
        context = turn_context(OWN)
        context.attachments = [attachment("shed-plan.pdf", "application/pdf")]

        live, reloaded, _ = await _round_trip(world, FileChannel(files), context)

        assert live == reloaded == [OWN, storage_unavailable_alert("shed-plan.pdf")]

    async def test_an_unanswered_turn_with_attachments_keeps_its_parts_too(self, files):
        world = _world()
        fallback = MagicMock()
        fallback.try_quick_fallback = AsyncMock(return_value=AgentResponse.success(
            task_id="t1", agent_id="quick", result=SmartResponse(text="Sorry, try again.")))
        world.handler._fallback_service = fallback
        world.response = AgentResponse.failure(task_id="t1", agent_id="smart", error="provider down")
        context = turn_context(OWN)
        context.attachments = [attachment("roof-photo.jpg", "image/jpeg")]

        live, reloaded, turn = await _round_trip(world, FileChannel(files), context)

        assert (turn.kind, turn.unanswered) == (TurnKind.OWNER, "fallback")
        assert len(live) == 2 and reloaded == live


class TestInbox:
    """PROJECT_INBOX_RFC §4.6 (slice S2): the owner's turn holds the project's waiting items and carries them to Smart;
    once the turn is stored, the items Smart showed are taken by its seq and the rest it held are released. Smart is the
    coordinator stub here, so the test supplies the `InboxShown` Smart would return. The real inbox store over the
    evaluating Firestore fake."""

    def _wire(self, world: World):
        from src.adapters.firestore_project_inbox import FirestoreProjectInbox
        world.inbox_db = EvalDb()
        world.inbox = FirestoreProjectInbox(world.inbox_db, "eval_projects")
        world.projects._inbox = world.inbox
        return world.inbox

    async def _two(self, world: World):
        from tests.support.project_inbox_items import T0, inbox_item
        items = [inbox_item(f"felt note {n}", user_id=OWNER, slug=SLUG, sender_turn=f"chat:t{n}",
                            created_at=T0 + timedelta(minutes=n)) for n in (1, 2)]
        for item in items:
            await world.inbox.put(item)
        return items

    def _shown(self, world: World, *items) -> None:
        from src.domain.project_inbox import INBOX_SHOWN_METADATA_KEY, InboxShown
        world.response.metadata[INBOX_SHOWN_METADATA_KEY] = InboxShown(
            item_ids=tuple(i.item_id for i in items), generation=0, note="Inbox note: item x")

    async def _states(self, world: World):
        docs = world.inbox_db.collection(f"eval_projects/{OWNER}:{SLUG}/project_inbox").docs   # the raw stored items
        return {doc_id: (d["state"], d["held_by"], d["taken_seq"]) for doc_id, d in docs.items()}

    async def test_the_owner_turn_carries_the_held_items_and_takes_the_shown_ones_by_its_seq(self, world):
        from src.domain.project_inbox import PROJECT_INBOX_KEY

        await world.bind()
        self._wire(world)
        first, second = await self._two(world)
        self._shown(world, first)

        await world.handler.handle_message(turn_context("plan the week", turn_id="ev-1"), Channel())

        [context] = world.contexts
        assert [i["item_id"] for i in context[PROJECT_INBOX_KEY]] == [first.item_id, second.item_id]
        [turn] = await world.turns()
        assert turn.text == "plan the week"
        assert await self._states(world) == {first.item_id: ("taken", "ev-1", turn.seq),
                                             second.item_id: ("new", None, None)}   # held, not shown: released

    async def test_a_turn_with_no_waiting_item_carries_no_inbox_key(self, world):
        from src.domain.project_inbox import PROJECT_INBOX_KEY

        await world.bind()
        self._wire(world)
        await world.handler.handle_message(turn_context("plan the week"), Channel())
        assert PROJECT_INBOX_KEY not in world.contexts[0]

    async def test_a_member_turn_reads_no_inbox(self, world):
        await world.bind()
        self._wire(world)
        items = await self._two(world)
        await world.handler.handle_message(turn_context("the venue changed", MEMBER, turn_id="ev-9"), Channel())
        assert await self._states(world) == {i.item_id: ("new", None, None) for i in items}

    async def test_a_fallback_answer_takes_nothing(self, world):
        await world.bind()
        self._wire(world)
        first, _ = await self._two(world)
        fallback = MagicMock()
        fallback.try_quick_fallback = AsyncMock(return_value=AgentResponse.success(
            task_id="t1", agent_id="quick", result=SmartResponse(text="Sorry, try again.")))
        world.handler._fallback_service = fallback
        world.response = AgentResponse.failure(task_id="t1", agent_id="smart", error="provider down")

        await world.handler.handle_message(turn_context("plan the week", turn_id="ev-1"), Channel())

        assert {s for s, _, _ in (await self._states(world)).values()} == {"new"}

    async def test_an_unanswered_turn_takes_nothing(self, world):
        await world.bind()
        self._wire(world)
        await self._two(world)
        world.response = AgentResponse.failure(task_id="t1", agent_id="smart", error="provider down")
        await world.handler.handle_message(turn_context("plan the week", turn_id="ev-1"), Channel())
        assert await world.turns() == []
        assert {s for s, _, _ in (await self._states(world)).values()} == {"new"}

    async def test_a_turn_whose_save_failed_takes_nothing(self, world, monkeypatch):
        await world.bind()
        self._wire(world)
        first, _ = await self._two(world)
        self._shown(world, first)
        monkeypatch.setattr(world.projects, "append_owner_turn", AsyncMock(side_effect=RuntimeError("boom")))
        await world.handler.handle_message(turn_context("plan the week", turn_id="ev-1"), Channel())
        assert {s for s, _, _ in (await self._states(world)).values()} == {"new"}

    async def test_a_failed_inbox_read_is_logged_at_error_and_the_turn_answers(self, world, monkeypatch, caplog):
        from src.domain.project_inbox import PROJECT_INBOX_KEY

        await world.bind()
        inbox = self._wire(world)
        monkeypatch.setattr(inbox, "hold_open", AsyncMock(side_effect=RuntimeError("store down")))
        channel = Channel()
        await world.handler.handle_message(turn_context("plan the week"), channel)
        assert channel.sent == [ANSWER] and PROJECT_INBOX_KEY not in world.contexts[0]
        assert any(r.levelname == "ERROR" and "inbox" in r.getMessage() for r in caplog.records)

    async def test_a_project_long_turn_answered_late_takes_its_items_by_the_owner_turns_seq_under_its_note(self, world):
        # Through the chat path: the late answer is the owner turn (TestLongTurnLateAnswer), so the note Smart put at
        # the head of the turn's tool activity heads its stored model text and the shown items are taken by its seq.
        await world.bind()
        self._wire(world)
        first, second = await self._two(world)
        self._shown(world, first)
        activity = world.response.metadata[TOOL_ACTIVITY_METADATA_KEY]
        world.response.metadata[TOOL_ACTIVITY_METADATA_KEY] = f"Inbox note: item x\n\n{activity}"   # as Smart writes it
        TestLongTurnLateAnswer._long_turns(world, world.response)

        await world.handler.handle_message(turn_context("price the felt", turn_id="ev-1", event_time=100.1),
                                           _LateChannel())

        [turn] = await world.turns()
        assert (turn.turn_id, turn.kind, turn.text) == ("ev-1", TurnKind.OWNER, "price the felt")
        assert turn.prompt_text.startswith("Inbox note: item x\n\n")
        assert await self._states(world) == {first.item_id: ("taken", "ev-1", turn.seq),
                                             second.item_id: ("new", None, None)}


# --- the turn note: stored with the run's start mark; only the owner's `$new` clears it --------------------------------

def _reply_note():
    from src.domain.turn_note import ReplyNote
    return ReplyNote(reply_purpose="compared the two options and recommended the first",
                     expected_answer="a yes to go ahead; a no means the first option does not fit",
                     next_step="go ahead with the first option and log it")


class TestTurnNote:
    async def _note(self, world):
        project = await world.projects.get_project(OWNER, SLUG)
        assert project is not None
        return project.turn_note

    async def test_an_owner_turns_note_is_on_the_stored_record_with_a_start_mark_taken_before_the_run(self, world):
        from src.domain.project_turn_keys import TURN_NOTE_METADATA_KEY

        await world.bind()
        world.response.metadata[TURN_NOTE_METADATA_KEY] = _reply_note()
        before = datetime.now(timezone.utc)
        await world.handler.handle_message(turn_context("plan the week"), Channel())
        note = await self._note(world)
        assert note is not None and note.reply_purpose == _reply_note().reply_purpose
        [turn] = await world.turns()
        assert before <= note.run_started_at <= turn.created_at and note.missed_at is None

    async def test_a_turn_with_no_note_marks_the_stored_one_missed(self, world):
        from src.domain.project_turn_keys import TURN_NOTE_METADATA_KEY

        await world.bind()
        world.response.metadata[TURN_NOTE_METADATA_KEY] = _reply_note()
        await world.handler.handle_message(turn_context("plan the week"), Channel())
        del world.response.metadata[TURN_NOTE_METADATA_KEY]
        await world.handler.handle_message(turn_context("and the next one?", turn_id="slack:E2"), Channel())
        note = await self._note(world)
        assert note.reply_purpose == _reply_note().reply_purpose and note.missed_at is not None

    async def test_the_late_long_turn_answers_note_is_stored(self, world):
        from src.domain.project_turn_keys import TURN_NOTE_METADATA_KEY

        await world.bind()
        world.response.metadata[TURN_NOTE_METADATA_KEY] = _reply_note()
        TestLongTurnLateAnswer._long_turns(world, world.response)
        await world.handler.handle_message(turn_context(OWN, turn_id="slack:E1", event_time=100.1), _LateChannel())
        note = await self._note(world)
        assert note is not None and note.next_step == _reply_note().next_step

    async def test_a_fallback_turn_leaves_the_note_and_moves_nothing_else_of_it(self, world):
        from src.domain.project_turn_keys import TURN_NOTE_METADATA_KEY

        await world.bind()
        world.response.metadata[TURN_NOTE_METADATA_KEY] = _reply_note()
        await world.handler.handle_message(turn_context("plan the week"), Channel())
        before = await self._note(world)
        TestFallbackAnswer()._with_fallback(world)
        world.response = AgentResponse.failure(task_id="t1", agent_id="smart", error="provider down")
        await world.handler.handle_message(turn_context("and the next one?", turn_id="slack:E2"), Channel())
        assert await self._note(world) == before and before.missed_at is None

    @pytest.mark.parametrize("command", ["new", "reset"])
    async def test_the_owners_new_clears_the_note_before_its_fold_is_queued(self, world, command):
        from src.domain.project_turn_keys import TURN_NOTE_METADATA_KEY

        await world.bind()
        TestFoldTriggers._folds(world)
        world.response.metadata[TURN_NOTE_METADATA_KEY] = _reply_note()
        await world.handler.handle_message(turn_context("plan the week"), Channel())
        assert await self._note(world) is not None
        await world.handler.handle_command(command, turn_context(f"${command}"), Channel())
        project = await world.projects.get_project(OWNER, SLUG)
        assert project.turn_note is None and project.session.note_cleared_at is not None

    async def test_a_members_new_clears_nothing(self, world):
        from src.domain.project_turn_keys import TURN_NOTE_METADATA_KEY

        await world.bind()
        TestFoldTriggers._folds(world)
        world.response.metadata[TURN_NOTE_METADATA_KEY] = _reply_note()
        await world.handler.handle_message(turn_context("plan the week"), Channel())
        await world.handler.handle_command("new", turn_context("$new", user_id=MEMBER), Channel())
        assert await self._note(world) is not None


class TestTheTurnsHints:
    """What the run's request carried of hints reaches the store with the turn, and only when there was some."""

    @pytest.mark.parametrize("hints, stored", [("### hint one", {1: "### hint one"}), (None, {}), ("", {}), (7, {})])
    async def test_they_are_stored_beside_the_owners_turn(self, world, hints, stored):
        from src.domain.project_turn_keys import TURN_HINTS_METADATA_KEY

        await world.bind()
        if hints is not None:
            world.response.metadata[TURN_HINTS_METADATA_KEY] = hints
        await world.handler.handle_message(turn_context("plan the week"), Channel())
        [turn] = await world.turns()
        assert turn.answer and await world.projects._store.load_turn_hints(OWNER, SLUG, [turn.seq]) == stored
