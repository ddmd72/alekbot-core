"""Edges of `UserNotificationService.post_closed_project_reminders` / `_active_primary` (no localization, no primary
chat, an inactive owner, a failed primary read, no channel, a failed send, no session store, a failed pair append), and
two small branches of the draft/receipt posts: a draft with no file, and a receipt whose data carries no Send button.
Fakes record what was sent and what the session store holds."""
from datetime import datetime, timezone
from typing import Any, List, Optional

from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.domain.notification import NotificationChannel
from src.domain.messaging import session_id_for
from src.domain.project_close_reminders import CloseReminder
from src.services.localization_service import LocalizationService
from src.services.user_notification_service import (UserNotificationService, post_project_draft_to,
                                                    post_task_receipt_to)
from tests.unit.services.test_user_notification_task_notice import QUEUED

USER = "usr-1"
SLUG = "garden-shed"
ONE = [CloseReminder(text="Order roofing felt", when="2026-12-10 09:00")]
EN = FileLocalizationAdapter()


def strings(message):
    return EN.get_ui_string("en", message)


class State:
    def __init__(self, primary: Optional[NotificationChannel], broken: bool = False) -> None:
        self.primary, self.broken = primary, broken

    async def get_primary(self, user_id: str) -> Optional[NotificationChannel]:
        if self.broken:
            raise RuntimeError("firestore down")
        return self.primary


class Channel:
    def __init__(self, broken: bool = False) -> None:
        self.posts: List[str] = []
        self.broken = broken

    async def send_literal(self, text: str, thread_id=None) -> None:
        if self.broken:
            raise RuntimeError("slack down")
        self.posts.append(text)


class Factory:
    def __init__(self, channel: Optional[Channel]) -> None:
        self.channel = channel

    def create(self, platform: str, channel_id: str) -> Optional[Channel]:
        return self.channel


class Store:
    def __init__(self, broken: bool = False) -> None:
        self.appended: List[Any] = []
        self.broken = broken

    async def append_messages_batch(self, session_id, messages, owner_id=None, *, raise_on_error=False) -> None:
        if self.broken:
            raise RuntimeError("write failed")
        self.appended.append((session_id, messages))


class Inactive:
    def __init__(self, inactive: bool) -> None:
        self.inactive = inactive

    async def is_inactive(self, user_id: str) -> bool:
        return self.inactive


PRIMARY = NotificationChannel(user_id=USER, platform="slack", channel_id="D0MAIN",
                              updated_at=datetime(2026, 12, 2, tzinfo=timezone.utc))


def service(*, state=None, channel=None, store=None, localized=True, inactive=None) -> UserNotificationService:
    return UserNotificationService(
        state_repo=state or State(PRIMARY), channel_factory=Factory(channel), coordinator=None, notification_sla={},
        session_store=store, localization=LocalizationService(EN) if localized else None, inactive_users=inactive)


async def test_without_localization_nothing_is_posted_or_stored():
    channel, store = Channel(), Store()
    assert await service(channel=channel, store=store, localized=False).post_closed_project_reminders(
        USER, SLUG, ONE) is False
    assert channel.posts == [] and store.appended == []


async def test_without_a_primary_chat_nothing_is_posted():
    channel, store = Channel(), Store()
    assert await service(state=State(None), channel=channel, store=store).post_closed_project_reminders(
        USER, SLUG, ONE) is False
    assert channel.posts == [] and store.appended == []


async def test_an_inactive_owner_gets_nothing():
    channel, store = Channel(), Store()
    assert await service(channel=channel, store=store, inactive=Inactive(True)).post_closed_project_reminders(
        USER, SLUG, ONE) is False
    assert channel.posts == [] and store.appended == []


async def test_an_active_owner_is_posted_to_when_the_lock_check_is_wired():
    channel = Channel()
    assert await service(channel=channel, store=Store(), inactive=Inactive(False)).post_closed_project_reminders(
        USER, SLUG, ONE) is True
    assert len(channel.posts) == 1 and "Order roofing felt" in channel.posts[0]


async def test_a_failed_primary_read_posts_nothing():
    channel, store = Channel(), Store()
    assert await service(state=State(PRIMARY, broken=True), channel=channel, store=store
                         ).post_closed_project_reminders(USER, SLUG, ONE) is False
    assert channel.posts == [] and store.appended == []


async def test_a_channel_the_factory_cannot_create_posts_nothing():
    store = Store()
    assert await service(channel=None, store=store).post_closed_project_reminders(USER, SLUG, ONE) is False
    assert store.appended == []


async def test_a_failed_send_returns_false_and_stores_no_pair():
    store = Store()
    assert await service(channel=Channel(broken=True), store=store).post_closed_project_reminders(
        USER, SLUG, ONE) is False
    assert store.appended == []


async def test_without_a_session_store_the_message_is_posted_and_no_pair_exists():
    channel = Channel()
    assert await service(channel=channel, store=None).post_closed_project_reminders(USER, SLUG, ONE) is True
    assert len(channel.posts) == 1


async def test_a_pair_that_cannot_be_stored_still_counts_as_posted():
    channel, store = Channel(), Store(broken=True)
    assert await service(channel=channel, store=store).post_closed_project_reminders(USER, SLUG, ONE) is True
    assert len(channel.posts) == 1 and store.appended == []


class DraftChannel:
    platform = "slack"
    channel_id = "C0SHED"

    def __init__(self) -> None:
        self.posts: List[tuple] = []

    async def send_file(self, content, filename, title, thread_id=None) -> None:
        self.posts.append(("file", filename))

    async def send_literal(self, text: str, thread_id=None) -> None:
        self.posts.append(("literal", text))

    async def send_message(self, text: str, thread_id=None, link_list=None) -> None:
        self.posts.append(("message", text))


async def test_a_draft_without_text_posts_no_file_and_the_command_alone_without_buttons():
    channel = DraftChannel()
    data = {"slug": SLUG, "kind": "bind", "reason": "You asked to bind it.", "code": "ab12", "text": "",
            "channel": True, "reopens": False}
    await post_project_draft_to(channel, data, strings, None)
    assert [p[0] for p in channel.posts] == ["literal", "message"]
    assert channel.posts[-1] == ("message", "`$project save ab12`")


async def test_a_receipt_without_a_send_button_sends_the_command_alone():
    class Buttons:
        def __init__(self) -> None:
            self.calls: List[tuple] = []

        async def post(self, platform, channel_id, message) -> None:
            self.calls.append(("post", channel_id))

        async def post_reply(self, platform, channel_id, message, thread_id) -> None:
            self.calls.append(("reply", channel_id))

    class ReceiptChannel(DraftChannel):
        pass

    channel, buttons = ReceiptChannel(), Buttons()
    data = {**QUEUED, "status": "held", "task_id": None, "command": "$task send ab12"}
    await post_task_receipt_to(channel, data, strings, buttons)
    assert buttons.calls == []
    assert channel.posts[-1] == ("message", "`$task send ab12`")


async def test_a_receipt_button_in_a_thread_is_posted_as_a_reply_there():
    class Buttons:
        def __init__(self) -> None:
            self.calls: List[tuple] = []

        async def post(self, platform, channel_id, message) -> None:
            self.calls.append(("post", channel_id))

        async def post_reply(self, platform, channel_id, message, thread_id) -> None:
            self.calls.append(("reply", channel_id, thread_id))

    channel, buttons = DraftChannel(), Buttons()
    data = {**QUEUED, "status": "held", "task_id": "t1", "command": "$task send ab12"}
    await post_task_receipt_to(channel, data, strings, buttons, thread_id="1729760000.000100")
    assert buttons.calls == [("reply", "C0SHED", "1729760000.000100")]
    assert [p[0] for p in channel.posts] == ["file", "literal"]       # the button replaced the plain command


async def test_the_reminders_pair_is_stored_for_its_owner_in_the_primary_session():
    class OwnerStore(Store):
        async def append_messages_batch(self, session_id, messages, owner_id=None, *, raise_on_error=False) -> None:
            self.appended.append((session_id, owner_id, raise_on_error))

    store = OwnerStore()
    assert await service(channel=Channel(), store=store).post_closed_project_reminders(USER, SLUG, ONE) is True
    assert store.appended == [(session_id_for(USER, PRIMARY.channel_id), USER, True)]


async def test_a_pair_that_cannot_be_stored_is_logged_as_an_error(caplog):
    caplog.set_level("ERROR")
    assert await service(channel=Channel(), store=Store(broken=True)).post_closed_project_reminders(
        USER, SLUG, ONE) is True
    assert any("not stored" in r.getMessage() for r in caplog.records)
