"""Kills user_notification_service mutant 908c72a1 (kwarg-drop): the receipt's file is posted in the thread the receipt
goes to, not in the channel's main flow."""
from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.domain.ui_messages import UIMessage
from src.services.user_notification_service import post_task_receipt_to
from tests.unit.services.test_user_notification_task_notice import QUEUED


class ThreadChannel:
    def __init__(self) -> None:
        self.posts = []

    async def send_file(self, content: bytes, filename: str, title: str, thread_id=None) -> None:
        self.posts.append(("file", thread_id))

    async def send_literal(self, text: str, thread_id=None) -> None:
        self.posts.append(("literal", thread_id))


async def test_the_receipt_file_goes_to_the_thread_of_the_receipt():
    channel = ThreadChannel()
    localization = FileLocalizationAdapter()

    def strings(message: UIMessage) -> str:
        return localization.get_ui_string("en", message)

    await post_task_receipt_to(channel, QUEUED, strings, None, thread_id="1729760000.000100")

    assert channel.posts == [("file", "1729760000.000100"), ("literal", "1729760000.000100")]
