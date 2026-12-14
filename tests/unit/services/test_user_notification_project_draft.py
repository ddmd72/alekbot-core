"""A project draft (today's kinds: the owner texts) reaches the owner the same way from the fold (`UserNotificationService.post_project_draft`)
and from a chat turn (`ConversationHandler`'s delivery of the tool's item): the exact text as a file, the literal
message with the reason, then the `$project save` command carrying the Save button on Slack (decision
project_owner_texts_by_draft.md). The real `InteractiveMessageRouter` and `SlackInteractiveMessageAdapter`, mocked at the
slack_sdk client only; assertions on what reached the channel, in order, and on the posted blocks. Also: a fold's
notice goes to the overrides it names."""
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.adapters.slack.interactive_message_adapter import SlackInteractiveMessageAdapter
from src.domain.agent import DeliveryItem
from src.domain.notification import NotificationChannel
from src.domain.project_draft import DraftOrigin, ProjectDraft, ProjectDraftKind
from src.domain.project_draft_receipt import PROJECT_DRAFT_DELIVERY, draft_data
from src.domain.project_owner_text import OwnerTextPayload
from src.domain.settings import ConsolidationSettings
from src.domain.ui_messages import UIMessage
from src.handlers.command_services import CommandServices
from src.handlers.conversation_handler import ConversationHandler
from src.infrastructure.interactive_message_router import InteractiveMessageRouter
from src.infrastructure.notification_sla import NOTIFICATION_SLA
from src.services.localization_service import LocalizationService
from src.services.user_notification_service import UserNotificationService

TEXT = "Purpose: plan the community garden.\nOut of scope: the shed.\n"
DATA = draft_data(ProjectDraft(user_id="usr-1", slug="garden-plan", kind=ProjectDraftKind.BRIEF,
                               reason="You set the purpose today.", origin=DraftOrigin.FOLD, generation=1,
                               payload=OwnerTextPayload(text=TEXT, base="0", heading="Brief")), "ab12")
EN = FileLocalizationAdapter()


class Channel:
    def __init__(self, platform: str = "slack", channel_id: str = "C0PROJ1", broken_file: bool = False,
                 broken_literal: bool = False) -> None:
        self.posts = []
        self.platform, self.channel_id, self.language = platform, channel_id, "en"
        self.broken_file, self.broken_literal = broken_file, broken_literal

    async def send_file(self, content: bytes, filename: str, title: str, thread_id=None) -> None:
        if self.broken_file:
            raise RuntimeError("upload failed")
        self.posts.append(("file", filename, content.decode("utf-8")))

    async def send_literal(self, text: str, thread_id=None) -> None:
        if self.broken_literal:
            raise RuntimeError("post failed")
        self.posts.append(("literal", text))

    async def send_message(self, text: str, thread_id=None, link_list=None) -> None:
        self.posts.append(("message", text))

    async def send_long_text(self, text: str, link_list=None) -> None:
        self.posts.append(("text", text))


def _client() -> MagicMock:
    client = MagicMock()
    client.chat_postMessage = AsyncMock(return_value={"ok": True, "channel": "C0PROJ1", "ts": "1764400000.000100"})
    return client


def _service(channel: Channel, buttons=None) -> UserNotificationService:
    state = AsyncMock()
    state.get_primary.return_value = NotificationChannel(user_id="usr-1", platform="slack", channel_id="D0MAIN",
                                                         updated_at=datetime(2026, 12, 2, tzinfo=timezone.utc))
    factory = MagicMock()
    factory.create.side_effect = lambda platform, channel_id: channel if channel_id == channel.channel_id else None
    return UserNotificationService(
        state_repo=state, channel_factory=factory, coordinator=MagicMock(), notification_sla=NOTIFICATION_SLA,
        localization=LocalizationService(FileLocalizationAdapter()), task_send_buttons=buttons)


async def test_a_fold_draft_goes_to_the_project_channel_as_the_chat_turn_posts_it_with_the_save_button():
    fold_client, chat_client = _client(), _client()
    fold_channel = Channel()
    posted = await _service(fold_channel, InteractiveMessageRouter(
        {"slack": SlackInteractiveMessageAdapter(fold_client)})).post_project_draft(
        "usr-1", DATA, channel_id="C0PROJ1")
    assert posted is True
    [(filed, filename, content), (lit, message)] = fold_channel.posts
    assert (filed, filename, content, lit) == ("file", "garden-plan-brief.md", TEXT, "literal")
    assert message.split("\n")[1] == "Why: You set the purpose today." and "ab12" not in message
    blocks = fold_client.chat_postMessage.call_args.kwargs["blocks"]
    assert blocks[0]["text"]["text"] == "`$project save ab12`"
    assert [(b["action_id"], b["text"]["text"]) for b in blocks[1]["elements"]] == [
        ("ab12", EN.get_ui_string("en", UIMessage.PROJECT_DRAFT_SAVE_BUTTON))]

    chat = Channel()
    handler = ConversationHandler(
        coordinator=MagicMock(), agent_factory=MagicMock(),
        global_config=ConsolidationSettings(threshold=50, batch_size=30),
        localization=LocalizationService(FileLocalizationAdapter()),
        commands=CommandServices(task_send_buttons=InteractiveMessageRouter(
            {"slack": SlackInteractiveMessageAdapter(chat_client)})))
    await handler._deliver_item(DeliveryItem(PROJECT_DRAFT_DELIVERY, DATA), chat, None, "usr-1")
    assert chat.posts == fold_channel.posts
    assert chat_client.chat_postMessage.call_args == fold_client.chat_postMessage.call_args


async def test_without_a_project_channel_the_draft_goes_to_the_main_chat_and_without_buttons_the_command_alone():
    main = Channel(channel_id="D0MAIN")
    assert await _service(main).post_project_draft("usr-1", DATA, channel_id=None) is True
    assert [p[0] for p in main.posts] == ["file", "literal", "message"]
    assert main.posts[-1] == ("message", "`$project save ab12`")


@pytest.mark.parametrize("platform", ["telegram", "slack"])
async def test_a_button_that_cannot_be_posted_leaves_the_command_alone(platform):
    client = _client()
    client.chat_postMessage = AsyncMock(side_effect=RuntimeError("slack down"))
    channel = Channel(platform=platform)
    buttons = InteractiveMessageRouter({"slack": SlackInteractiveMessageAdapter(client)})
    assert await _service(channel, buttons).post_project_draft("usr-1", DATA, channel_id="C0PROJ1") is True
    assert channel.posts[-1] == ("message", "`$project save ab12`")


def _chat_handler() -> ConversationHandler:
    return ConversationHandler(
        coordinator=MagicMock(), agent_factory=MagicMock(),
        global_config=ConsolidationSettings(threshold=50, batch_size=30),
        localization=LocalizationService(FileLocalizationAdapter()))


async def test_when_the_file_fails_its_text_goes_inline_and_the_draft_stays_saveable():
    # A file that cannot be uploaded no longer loses the draft (fix 42c966fcf): the owner is told the file did not
    # upload, gets the exact text inline, then the same literal message and command a delivered file is followed by.
    whole = Channel()
    assert await _service(whole).post_project_draft("usr-1", DATA, channel_id="C0PROJ1") is True
    broken = Channel(broken_file=True)
    assert await _service(broken).post_project_draft("usr-1", DATA, channel_id="C0PROJ1") is True
    assert broken.posts == [("message", EN.get_ui_string("en", UIMessage.PROJECT_DRAFT_FILE_FALLBACK)),
                            ("literal", TEXT)] + whole.posts[1:]
    assert broken.posts[-1] == ("message", "`$project save ab12`")
    chat = Channel(broken_file=True)
    await _chat_handler()._deliver_item(DeliveryItem(PROJECT_DRAFT_DELIVERY, DATA), chat, None, "usr-1")
    assert chat.posts == broken.posts


async def test_when_the_inline_text_fails_too_the_owner_is_told_and_no_command_is_sent():
    broken = Channel(broken_file=True, broken_literal=True)
    assert await _service(broken).post_project_draft("usr-1", DATA, channel_id="C0PROJ1") is False
    assert broken.posts == [("message", EN.get_ui_string("en", UIMessage.PROJECT_DRAFT_FILE_FALLBACK)),
                            ("message", EN.get_ui_string("en", UIMessage.PROJECT_DRAFT_DELIVERY_FAILED))]
    chat = Channel(broken_file=True, broken_literal=True)
    handler = ConversationHandler(
        coordinator=MagicMock(), agent_factory=MagicMock(),
        global_config=ConsolidationSettings(threshold=50, batch_size=30),
        localization=LocalizationService(FileLocalizationAdapter()))
    await handler._deliver_item(DeliveryItem(PROJECT_DRAFT_DELIVERY, DATA), chat, None, "usr-1")
    assert chat.posts == broken.posts


async def test_without_localization_or_a_channel_nothing_is_posted():
    channel = Channel()
    service = _service(channel)
    service._localization = None
    assert await service.post_project_draft("usr-1", DATA, channel_id="C0PROJ1") is False
    assert await _service(Channel(channel_id="C0OTHER")).post_project_draft(
        "usr-1", DATA, channel_id="C0PROJ1") is False
    assert channel.posts == []


async def test_a_ui_notice_goes_to_the_overrides_it_names():
    project = Channel()
    service = _service(project)
    assert await service.notify_ui_notice("usr-1", "acc-1", UIMessage.PROJECT_FOLD_STUCK, slug="garden-plan",
                                          channel_id_override="C0PROJ1", platform_override="slack") is True
    assert project.posts == [("literal", EN.get_ui_string("en", UIMessage.PROJECT_FOLD_STUCK).format(
        slug="garden-plan"))]


async def test_a_draft_made_in_a_thread_gets_its_save_button_in_that_thread():
    client = _client()
    chat = Channel()
    handler = ConversationHandler(
        coordinator=MagicMock(), agent_factory=MagicMock(),
        global_config=ConsolidationSettings(threshold=50, batch_size=30),
        localization=LocalizationService(FileLocalizationAdapter()),
        commands=CommandServices(task_send_buttons=InteractiveMessageRouter(
            {"slack": SlackInteractiveMessageAdapter(client)})))
    await handler._deliver_item(DeliveryItem(PROJECT_DRAFT_DELIVERY, DATA), chat, "1764400000.000100", "usr-1")
    assert [p[0] for p in chat.posts] == ["file", "literal"]
    sent = client.chat_postMessage.call_args.kwargs
    assert sent["thread_ts"] == "1764400000.000100" and sent["blocks"][0]["text"]["text"] == "`$project save ab12`"


async def test_an_unreadable_main_chat_posts_nothing_for_a_project_without_a_channel():
    main = Channel(channel_id="D0MAIN")
    service = _service(main)
    service._state_repo.get_primary.side_effect = RuntimeError("store down")
    assert await service.post_project_draft("usr-1", DATA, channel_id=None) is False
    assert main.posts == []


class SilentChannel(Channel):
    """A channel whose every post fails: the file and the failure notice alike."""

    async def send_message(self, text: str, thread_id=None, link_list=None) -> None:
        raise RuntimeError("channel gone")


async def test_when_the_failure_notice_fails_too_nothing_is_raised_and_nothing_was_posted(caplog):
    fold = SilentChannel(broken_file=True)
    assert await _service(fold).post_project_draft("usr-1", DATA, channel_id="C0PROJ1") is False
    assert fold.posts == [] and "failure notice not posted" in caplog.text
    chat = SilentChannel(broken_file=True)
    handler = ConversationHandler(
        coordinator=MagicMock(), agent_factory=MagicMock(),
        global_config=ConsolidationSettings(threshold=50, batch_size=30),
        localization=LocalizationService(FileLocalizationAdapter()))
    await handler._deliver_item(DeliveryItem(PROJECT_DRAFT_DELIVERY, DATA), chat, None, "usr-1")
    assert chat.posts == [] and "failure notice also failed" in caplog.text


async def test_a_chat_draft_button_names_the_asking_owner():
    client = _client()
    handler = ConversationHandler(
        coordinator=MagicMock(), agent_factory=MagicMock(),
        global_config=ConsolidationSettings(threshold=50, batch_size=30),
        localization=LocalizationService(FileLocalizationAdapter()),
        commands=CommandServices(task_send_buttons=InteractiveMessageRouter(
            {"slack": SlackInteractiveMessageAdapter(client)})))
    await handler._deliver_item(DeliveryItem(PROJECT_DRAFT_DELIVERY, DATA), Channel(), None, "usr-1",
                                owner_platform_id="U0OWNER")
    assert "U0OWNER:" in repr(client.chat_postMessage.call_args.kwargs)
