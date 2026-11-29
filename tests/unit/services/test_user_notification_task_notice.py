"""`UserNotificationService.post_task_receipt` posts the show-only notice of an external task a reminder's run queued
(owner's decision 2026-11-24), called by the create itself; `notify` posts a turn's answer and never a receipt item, so
the notice is posted once; and `notify` keeps out of history the alert text a caller asks it to (`system_alert_history`).

The real service over a recording channel and a coordinator stub that answers like Smart: a text and delivery items.
Assertions are on what reached the channel, in order, and on the history pair. The real-stack path
(a reminder's run through Smart and the task specialist) is `tests/unit/infrastructure/test_external_task_reminder_notice.py`.
Alex Doe is `usr-1`; the worker is `research`.
"""
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.adapters.slack.interactive_message_adapter import SlackInteractiveMessageAdapter
from src.domain.agent import AgentResponse, DeliveryItem
from src.domain.external_task import ExternalTaskStatus
from src.domain.external_task_receipt import EXTERNAL_TASK_RECEIPT_DELIVERY, receipt_data
from src.domain.external_task_views import CreatedTask
from src.domain.messaging import SmartResponse
from src.domain.notification import NotificationChannel
from src.domain.notification_kind import NotificationKind
from src.domain.settings import ConsolidationSettings
from src.domain.ui_messages import UIMessage
from src.handlers.command_services import CommandServices
from src.handlers.conversation_handler import ConversationHandler
from src.infrastructure.interactive_message_router import InteractiveMessageRouter
from src.infrastructure.notification_sla import NOTIFICATION_SLA
from src.services.localization_service import LocalizationService
from src.services.user_notification_service import UserNotificationService
from tests.support.external_task_world import NOTE, TEXT, TITLE

ANSWER = "The irrigation comparison went to research."
QUEUED = receipt_data(CreatedTask(task_id="t1", status=ExternalTaskStatus.QUEUED, label="research", title=TITLE,
                                  text=TEXT, note=NOTE))


class Channel:
    def __init__(self, broken_file: bool = False) -> None:
        self.posts = []
        self.broken_file = broken_file

    async def send_long_text(self, text: str, link_list=None) -> None:
        self.posts.append(("text", text))

    async def send_file(self, content: bytes, filename: str, title: str, thread_id=None) -> None:
        if self.broken_file:
            raise RuntimeError("upload failed")
        self.posts.append(("file", filename))

    async def send_literal(self, text: str, thread_id=None) -> None:
        self.posts.append(("literal", text))


class Bot:
    def __init__(self, text: str, items) -> None:
        self.text, self.items = text, items

    async def route_message(self, message) -> AgentResponse:
        return AgentResponse.success(task_id=message.task_id, agent_id=message.recipient,
                                     result=SmartResponse(text=self.text), delivery_items=self.items)


def _service(bot: Bot, channel: Channel, *, localized: bool = True, sessions=None) -> UserNotificationService:
    state = AsyncMock()
    state.get_primary.return_value = NotificationChannel(user_id="usr-1", platform="slack", channel_id="C-garden",
                                                         updated_at=datetime(2026, 11, 23, tzinfo=timezone.utc))
    factory = MagicMock()
    factory.create.return_value = channel
    return UserNotificationService(
        state_repo=state, channel_factory=factory, coordinator=bot, notification_sla=NOTIFICATION_SLA,
        session_store=sessions, localization=LocalizationService(FileLocalizationAdapter()) if localized else None)


async def _notify(service: UserNotificationService, **kw):
    return await service.notify("usr-1", "acc-1", "alert", kind=NotificationKind.REMINDER, **kw)


async def test_a_turns_answer_is_posted_alone_receipt_and_other_items_are_left_alone():
    channel = Channel()
    other = DeliveryItem(type="document", data={"filename": "x.pdf"})
    result = await _notify(_service(Bot(ANSWER, [other, DeliveryItem(EXTERNAL_TASK_RECEIPT_DELIVERY, QUEUED)]), channel))
    assert result.delivered and result.sent
    assert channel.posts == [("text", ANSWER)]                  # the create posted the receipt: never posted twice


async def test_the_turn_stands_without_localization_or_a_working_file_and_a_receipt_item_alone_posts_nothing():
    unlocalized = Channel()
    result = await _notify(_service(Bot("", [DeliveryItem(EXTERNAL_TASK_RECEIPT_DELIVERY, QUEUED)]), unlocalized,
                                    localized=False))
    assert result.delivered and not result.sent and unlocalized.posts == []
    for channel, localized in ((Channel(), False), (Channel(broken_file=True), True)):
        result = await _notify(_service(Bot(ANSWER, [DeliveryItem(EXTERNAL_TASK_RECEIPT_DELIVERY, QUEUED)]), channel,
                                        localized=localized))
        assert result.delivered and result.sent and channel.posts == [("text", ANSWER)]


async def test_history_keeps_the_alert_a_caller_names_in_place_of_the_turns_alert():
    sessions = MagicMock()
    sessions.append_messages_batch = AsyncMock()
    await _notify(_service(Bot(ANSWER, []), Channel(), sessions=sessions),
                  system_alert_summary="label", system_alert_history="alert without the note")
    user, _ = sessions.append_messages_batch.await_args.kwargs["messages"]
    assert (user.parts[0].text, user.parts[0].full_text) == ("label", "alert without the note")


# --- post_task_receipt: the create of a reminder's task posts its receipt itself --------------------------------------

async def test_a_receipt_is_posted_to_the_named_channel_as_its_file_then_its_literal_message():
    channel, factory = Channel(), MagicMock()
    factory.create.side_effect = lambda platform, channel_id: channel if channel_id == "C-beds" else None
    service = UserNotificationService(
        state_repo=AsyncMock(), channel_factory=factory, coordinator=Bot("", []), notification_sla=NOTIFICATION_SLA,
        localization=LocalizationService(FileLocalizationAdapter()))
    posted = await service.post_task_receipt("usr-1", "acc-1", QUEUED, channel_id_override="C-beds",
                                             platform_override="slack")
    assert posted is True                                       # only the named channel exists: it went there
    [(filed, filename), (lit, message)] = channel.posts
    assert (filed, filename, lit) == ("file", "task-t1.txt", "literal")
    assert "t1" in message and "$task send" not in message


async def test_without_localization_or_when_the_file_fails_no_receipt_is_posted():
    unlocalized = Channel()
    assert await _service(Bot("", []), unlocalized, localized=False).post_task_receipt(
        "usr-1", "acc-1", QUEUED) is False
    assert unlocalized.posts == []
    broken = Channel(broken_file=True)
    assert await _service(Bot("", []), broken).post_task_receipt("usr-1", "acc-1", QUEUED) is False
    assert broken.posts == []                                   # no message without its file



async def test_a_receipt_that_cannot_be_rendered_is_not_posted_and_its_text_is_not_logged(monkeypatch):
    import src.services.user_notification_service as module
    errors = []

    def cannot_render(data, strings):
        raise ValueError(f"cannot render {TEXT}")

    monkeypatch.setattr(module, "render_external_task_receipt", cannot_render)
    monkeypatch.setattr(module.logger, "error", errors.append)
    channel = Channel()
    assert await _service(Bot("", []), channel).post_task_receipt("usr-1", "acc-1", QUEUED) is False
    assert channel.posts == []                                  # nothing is posted
    [logged] = errors
    assert "ValueError" in logged and TEXT not in logged and TITLE not in logged


# --- a voice request's held receipt: the notice, then the command with the «Send» button, the chat turn's own path ------
# The real `InteractiveMessageRouter` and `SlackInteractiveMessageAdapter`, mocked at the slack_sdk client only; the same
# receipt delivered by the real `ConversationHandler` is the reference. The task is Alex's heat-pump search (`t2`).

HELD = receipt_data(CreatedTask(task_id="t2", status=ExternalTaskStatus.HELD, label="research",
                                title="Heat pumps in Springfield",
                                text="Find heat pump installers in Springfield and what each charges",
                                note="Alex asked for this during a call; list the shops with prices.", code="c0ffee"))
SEND_EN = FileLocalizationAdapter().get_ui_string("en", UIMessage.EXTERNAL_TASK_SEND_BUTTON)


class CommandChannel(Channel):
    """A recording channel that also takes the command message: platform, id and language as a chat turn's channel."""

    def __init__(self, platform: str = "slack") -> None:
        super().__init__()
        self.platform, self.channel_id, self.language = platform, "C-garden", "en"

    async def send_message(self, text: str, thread_id=None, link_list=None) -> None:
        self.posts.append(("message", text))


def _slack_client() -> MagicMock:
    client = MagicMock()
    client.chat_postMessage = AsyncMock(return_value={"ok": True, "channel": "C-garden", "ts": "1764400000.000100"})
    return client


def _held_service(channel: CommandChannel, buttons, *, sessions=None) -> UserNotificationService:
    factory = MagicMock()
    factory.create.side_effect = lambda platform, channel_id: channel if channel_id == "C-garden" else None
    return UserNotificationService(
        state_repo=AsyncMock(), channel_factory=factory, coordinator=Bot("", []), notification_sla=NOTIFICATION_SLA,
        session_store=sessions, localization=LocalizationService(FileLocalizationAdapter()), task_send_buttons=buttons)


async def _post_held(service: UserNotificationService, platform: str = "slack") -> bool:
    return await service.post_task_receipt("usr-1", "acc-1", HELD, channel_id_override="C-garden",
                                           platform_override=platform)


async def test_a_held_receipt_posts_its_notice_then_the_button_message_the_chat_turn_posts_for_the_same_task():
    voice_client, chat_client = _slack_client(), _slack_client()
    sessions = MagicMock()
    sessions.append_messages_batch = AsyncMock()
    voice = CommandChannel()

    posted = await _post_held(_held_service(
        voice, InteractiveMessageRouter({"slack": SlackInteractiveMessageAdapter(voice_client)}), sessions=sessions))

    assert posted is True
    [(filed, filename), (lit, message)] = voice.posts               # the command went as the button message
    assert (filed, filename, lit) == ("file", "task-t2.txt", "literal") and "t2" in message
    assert "c0ffee" not in message
    chat = CommandChannel()
    handler = ConversationHandler(
        coordinator=MagicMock(), agent_factory=MagicMock(), global_config=ConsolidationSettings(threshold=50, batch_size=30),
        localization=LocalizationService(FileLocalizationAdapter()),
        commands=CommandServices(task_send_buttons=InteractiveMessageRouter(
            {"slack": SlackInteractiveMessageAdapter(chat_client)})))
    await handler._deliver_item(DeliveryItem(EXTERNAL_TASK_RECEIPT_DELIVERY, HELD), chat, None, "usr-1")
    assert chat.posts == voice.posts                                 # the same notice, byte for byte
    assert voice_client.chat_postMessage.call_args == chat_client.chat_postMessage.call_args
    blocks = voice_client.chat_postMessage.call_args.kwargs["blocks"]
    assert blocks[0]["text"]["text"] == "`$task send c0ffee`"
    assert [(b["action_id"], b["text"]["text"]) for b in blocks[1]["elements"]] == [("c0ffee", SEND_EN)]
    sessions.append_messages_batch.assert_not_awaited()             # not in history, like the chat turn's receipt


@pytest.mark.parametrize("platform,buttons,client", [
    ("telegram", True, None),       # no buttons on Telegram
    ("slack", False, None),         # no button port wired
    ("slack", True, "broken"),      # the button post fails
], ids=["telegram", "no_port", "button_failed"])
async def test_without_a_button_the_held_receipt_posts_the_plain_command_after_its_notice(platform, buttons, client):
    slack = _slack_client()
    if client == "broken":
        slack.chat_postMessage.side_effect = RuntimeError("slack down")
    channel = CommandChannel(platform)
    router = InteractiveMessageRouter({"slack": SlackInteractiveMessageAdapter(slack)}) if buttons else None

    assert await _post_held(_held_service(channel, router), platform) is True

    assert [kind for kind, _ in channel.posts] == ["file", "literal", "message"]
    assert channel.posts[-1] == ("message", "`$task send c0ffee`")


async def test_a_held_receipt_whose_file_fails_posts_no_command_and_no_button():
    slack, channel = _slack_client(), CommandChannel()
    channel.broken_file = True

    assert await _post_held(_held_service(
        channel, InteractiveMessageRouter({"slack": SlackInteractiveMessageAdapter(slack)}))) is False

    assert channel.posts == [] and slack.chat_postMessage.call_count == 0


async def test_with_no_stored_channel_a_receipt_posts_nothing_and_says_so():
    channel, factory, state = CommandChannel(), MagicMock(), AsyncMock()
    state.get_primary.return_value = None                           # no primary, no last active, no override
    state.get.return_value = None
    factory.create.return_value = channel
    service = UserNotificationService(
        state_repo=state, channel_factory=factory, coordinator=Bot("", []), notification_sla=NOTIFICATION_SLA,
        localization=LocalizationService(FileLocalizationAdapter()))

    assert await service.post_task_receipt("usr-1", "acc-1", HELD) is False
    assert channel.posts == [] and factory.create.call_count == 0


async def test_when_no_channel_can_be_made_for_the_platform_a_receipt_posts_nothing_and_says_so():
    slack, channel = _slack_client(), CommandChannel()
    service = _held_service(channel, InteractiveMessageRouter({"slack": SlackInteractiveMessageAdapter(slack)}))

    assert await service.post_task_receipt("usr-1", "acc-1", HELD, channel_id_override="C-elsewhere",
                                           platform_override="slack") is False      # the factory makes no channel
    assert channel.posts == [] and slack.chat_postMessage.call_count == 0
