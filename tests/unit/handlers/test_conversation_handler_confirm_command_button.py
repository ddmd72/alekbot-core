"""ConversationHandler: on Slack the command of a command confirmed by code carries the confirm button, the owner being
the turn's Slack user (decision confirm_command_button.md): after a turn's erase request, in the memory and skill
previews, and on the `$drive-notes erase-all` request; the typed command answers from the same registry the button does.
Without the composition's registry (no click path answers the button) the command goes alone, as before.

The button goes out through the real `InteractiveMessageRouter` and `SlackInteractiveMessageAdapter`, mocked at the
slack_sdk client boundary only; the drafts are the real MemoryFactService's on the in-memory stores. Alex Doe is
`usr-1`, Slack `U1`."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.adapters.slack.binding_codec import decode
from src.adapters.slack.interactive_message_adapter import SlackInteractiveMessageAdapter
from src.domain.agent import AgentResponse, DeliveryItem
from src.domain.drive_note import DRIVE_NOTE_ERASE_DELIVERY, EraseRequestReceipt
from src.domain.memory_fact import MEMORY_PREVIEW_DELIVERY, MemoryFactDraft, ProposedFact
from src.domain.messaging import MessageContext, SmartResponse
from src.domain.prompt_v3.security import RiskLevel, ValidationResult
from src.domain.settings import ConsolidationSettings
from src.domain.ui_messages import UIMessage
from src.handlers.command_services import CommandServices
from src.handlers.conversation_handler import ConversationHandler
from src.infrastructure.interactive_message_router import InteractiveMessageRouter
from src.locales import en
from src.ports.security_port import SecurityPort
from src.services.command_confirmation.registry import command_confirmations
from src.services.localization_service import LocalizationService
from src.services.memory_fact_service import MemoryFactService
from tests.unit.handlers.test_conversation_handler_drive_notes_command import U as NOTES_USER
from tests.unit.handlers.test_conversation_handler_drive_notes_command import Env
from tests.unit.services.memory_fact_fakes import InMemoryMemoryFactDraftRepository, InMemorySessionStore

USER = "usr-1"
ERASE = EraseRequestReceipt(scope="one", code="c0ffee", note_count=1, path="R&D/Tom's plan.docx", version_count=2)
FACT = ProposedFact(text="Clara Moreira's birthday gift is a cookbook.", source="chat")


def _en(message: UIMessage, **fmt) -> str:
    template = en.UI_STRINGS[message.value]
    return template.format(**fmt) if fmt else template


def _passes(text, context, zone=None):
    return ValidationResult(sanitized_text=text, risk_level=RiskLevel.SAFE, risk_score=0.0, patterns_detected=[],
                            action_taken="passed", metadata={})


def _slack_client() -> MagicMock:
    c = MagicMock()
    c.chat_postMessage = AsyncMock(return_value={"ok": True, "channel": "D1", "ts": "1761295900.000200"})
    return c


def _channel() -> MagicMock:
    ch = MagicMock()
    ch.platform, ch.channel_id, ch.language = "slack", "D1", "en"
    for name in ("send_status", "send_message", "send_chunked_message", "update_message", "send_rich_content",
                 "update_status_with_phrase_and_dots", "send_file", "send_literal"):
        setattr(ch, name, AsyncMock())
    ch.send_status_with_phrase = AsyncMock(return_value=("m1", "thinking"))
    ch.get_status_phrase = AsyncMock(return_value="processing")
    ch.max_message_length = 4000
    ch.supports_message_editing = True
    return ch


def _context(text: str, user: str = USER) -> MessageContext:
    return MessageContext(text=text, session_id=f"{user}:D1", user_id=user, account_id="acc-1", language="en",
                          attachments=[], metadata={"slack_user_id": "U1"})


class World:
    def __init__(self, *, registry: bool = True, response=None, drive_notes=None) -> None:
        self.drafts = InMemoryMemoryFactDraftRepository()
        self.sessions = InMemorySessionStore()
        security = AsyncMock(spec=SecurityPort)
        security.validate.side_effect = _passes
        memory = MemoryFactService(self.drafts, security, self.sessions)
        self.client = _slack_client()
        confirmations = command_confirmations(memory_facts=memory, skills=None, drive_notes=drive_notes,
                                              sessions=lambda: self.sessions)  # type: ignore[arg-type, return-value]
        factory = MagicMock()
        factory.ensure_agents_for_user = AsyncMock()
        factory.get_session_store = MagicMock(return_value=self.sessions)
        factory.user_repo.get_user = AsyncMock(return_value=None)
        coordinator = MagicMock()
        coordinator.route_message = AsyncMock(return_value=response)
        self.handler = ConversationHandler(
            coordinator=coordinator, agent_factory=factory,
            global_config=ConsolidationSettings(threshold=50, batch_size=30),
            localization=LocalizationService(FileLocalizationAdapter()),
            commands=CommandServices(
                memory_facts=memory, drive_notes=drive_notes,
                task_send_buttons=InteractiveMessageRouter({"slack": SlackInteractiveMessageAdapter(self.client)}),
                confirmations=confirmations if registry else None))

    def button(self):
        """The one posted confirm button message: (its prompt text, its binding id, its button label)."""
        prompt, actions = self.client.chat_postMessage.call_args.kwargs["blocks"]
        [button] = actions["elements"]
        return prompt["text"]["text"], decode(actions["block_id"]).id, button["text"]["text"]


async def test_a_turns_erase_request_posts_its_command_with_the_turns_slack_user_as_the_owner():
    response = AgentResponse.success(task_id="t", agent_id="smart", result=SmartResponse(text="Noted."),
                                     delivery_items=[DeliveryItem(type=DRIVE_NOTE_ERASE_DELIVERY,
                                                                  data=ERASE.delivery_data())])
    world = World(response=response)
    channel = _channel()

    await world.handler.handle_message(_context("erase the note on Tom's plan"), channel)

    assert world.button() == ("`$drive-notes erase c0ffee`", "U1:drive-notes:erase:c0ffee",
                              _en(UIMessage.CONFIRM_ERASE_NOTES_BUTTON))
    assert "`$drive-notes erase c0ffee`" not in [c.args[0] for c in channel.send_message.await_args_list]


async def test_the_memory_preview_posts_its_save_command_with_the_button():
    world = World()
    item = DeliveryItem(type=MEMORY_PREVIEW_DELIVERY,
                        data={"facts": [FACT.model_dump()], "command": "$memory save ab12"})

    await world.handler._deliver_item(item, _channel(), "T1", USER, owner_platform_id="U1")

    assert world.button() == ("`$memory save ab12`", "U1:memory:save:ab12", _en(UIMessage.CONFIRM_SAVE_FACTS_BUTTON))
    assert world.client.chat_postMessage.call_args.kwargs["thread_ts"] == "T1"


async def test_without_the_compositions_registry_no_button_is_offered():
    world = World(registry=False)
    channel = _channel()
    item = DeliveryItem(type=MEMORY_PREVIEW_DELIVERY,
                        data={"facts": [FACT.model_dump()], "command": "$memory save ab12"})

    await world.handler._deliver_item(item, channel, None, USER, owner_platform_id="U1")

    world.client.chat_postMessage.assert_not_called()
    assert channel.send_message.await_args_list[-1].args == ("`$memory save ab12`", None)


async def test_the_erase_all_request_posts_its_command_with_the_button():
    env = Env()
    nid = env.put(1)
    world = World(drive_notes=env.service)
    channel = _channel()

    await world.handler.handle_command("drive-notes erase-all", _context("$drive-notes erase-all", NOTES_USER), channel)

    prompt, binding, _ = world.button()
    assert prompt == "`$drive-notes erase-all c0ffe0`" and binding == "U1:drive-notes:erase-all:c0ffe0"
    assert channel.send_message.await_args_list[0].args[0] == _en(UIMessage.DRIVE_NOTE_ERASE_ALL_REQUEST, count=1,
                                                                   minutes=10)
    assert not env.notes.notes[(NOTES_USER, nid)].erase_pending      # nothing is erased before the press


@pytest.mark.parametrize("registry", [True, False])
async def test_the_typed_command_confirms_through_the_registry(registry):
    world = World(registry=registry)
    await world.drafts.create_draft(USER, "ab12", MemoryFactDraft(facts=[FACT]))
    channel = _channel()

    await world.handler.handle_command("memory save ab12", _context("$memory save ab12"), channel)

    channel.send_message.assert_awaited_once_with(_en(UIMessage.MEMORY_SAVED, count=1), thread_id=None)
    assert await world.drafts.get_draft(USER, "ab12") is None
    assert len(world.sessions.sessions[f"{USER}:D1"]) == 2
