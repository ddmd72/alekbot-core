"""A project draft's file upload is retried on a transient failure and, when it still fails, the text goes inline so
the stored draft can still be saved by its code (the incident: Slack answered 500 `cbfail` on `files_upload_v2` and
the owner got no Save button). Fakes at the channel; the long-text case runs the real Slack `send_literal` over a
mocked slack_sdk client."""
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.adapters.slack.response_channel import SLACK_CHUNK_SIZE, SlackResponseChannel
from src.domain.exceptions import ChannelFileUploadTransient
from src.domain.project_draft import DraftOrigin, ProjectDraft, ProjectDraftKind
from src.domain.project_draft_receipt import draft_data
from src.domain.project_owner_text import OwnerTextPayload
from src.domain.ui_messages import UIMessage
from src.services import user_notification_service as module
from src.services.user_notification_service import post_project_draft_to

EN = FileLocalizationAdapter()
FALLBACK_LINE = EN.get_ui_string("en", UIMessage.PROJECT_DRAFT_FILE_FALLBACK)


def _data(text: str) -> dict:
    return draft_data(ProjectDraft(user_id="usr-1", slug="garden-plan", kind=ProjectDraftKind.BRIEF,
                                   reason="You set the purpose today.", origin=DraftOrigin.FOLD, generation=1,
                                   payload=OwnerTextPayload(text=text, base="0", heading="Brief")), "ab12")


def _strings(message: UIMessage) -> str:
    return EN.get_ui_string("en", message)


class Channel:
    """Fails the first `failures` uploads with `error`, then accepts files."""

    platform, channel_id = "telegram", "C0PROJ1"

    def __init__(self, failures: int = 0, error: Exception = ChannelFileUploadTransient("500 cbfail")) -> None:
        self.posts, self.attempts, self.failures, self.error = [], 0, failures, error

    async def send_file(self, content: bytes, filename: str, title: str, thread_id=None) -> None:
        self.attempts += 1
        if self.attempts <= self.failures:
            raise self.error
        self.posts.append(("file", filename, content.decode("utf-8")))

    async def send_literal(self, text: str, thread_id=None) -> None:
        self.posts.append(("literal", text))

    async def send_message(self, text: str, thread_id=None) -> None:
        self.posts.append(("message", text))


@pytest.fixture(autouse=True)
def waits(monkeypatch):
    slept = []
    monkeypatch.setattr(module.asyncio, "sleep", AsyncMock(side_effect=lambda delay: slept.append(delay)))
    return slept


async def test_a_transient_failure_then_success_delivers_one_file_and_the_command(waits):
    channel = Channel(failures=1)
    await post_project_draft_to(channel, _data("Purpose: plan the garden.\n"), _strings, None)
    assert channel.attempts == 2 and waits == [1.0]
    assert [p[0] for p in channel.posts] == ["file", "literal", "message"]
    assert channel.posts[-1] == ("message", "`$project save ab12`")


async def test_three_transient_failures_send_the_text_inline_then_the_command(waits):
    channel = Channel(failures=3)
    text = "Purpose: plan the garden.\nOut of scope: the shed.\n"
    await post_project_draft_to(channel, _data(text), _strings, None)
    assert channel.attempts == 3 and waits == [1.0, 3.0]
    assert channel.posts[0] == ("message", FALLBACK_LINE)
    assert channel.posts[1] == ("literal", text)
    assert channel.posts[2][0] == "literal" and "garden-plan" in channel.posts[2][1]
    assert channel.posts[3] == ("message", "`$project save ab12`")
    assert all(post[0] != "file" for post in channel.posts)


async def test_a_permanent_failure_is_not_retried_and_falls_back(waits):
    channel = Channel(failures=5, error=RuntimeError("channel_not_found"))
    await post_project_draft_to(channel, _data("Purpose: plan the garden.\n"), _strings, None)
    assert channel.attempts == 1 and waits == []
    assert [p[0] for p in channel.posts] == ["message", "literal", "literal", "message"]
    assert channel.posts[-1] == ("message", "`$project save ab12`")


async def test_the_fallback_is_logged_once_at_warning_with_its_cause(caplog):
    caplog.set_level("WARNING")
    await post_project_draft_to(Channel(failures=3), _data("Purpose: plan the garden.\n"), _strings, None)
    fallback = [r for r in caplog.records if "goes inline" in r.getMessage()]
    assert len(fallback) == 1 and fallback[0].levelname == "WARNING" and "cbfail" in fallback[0].getMessage()


async def test_when_the_inline_text_fails_too_the_delivery_fails_and_no_command_is_sent():
    channel = Channel(failures=3)

    async def broken_literal(text: str, thread_id=None) -> None:
        raise RuntimeError("slack down")

    channel.send_literal = broken_literal
    with pytest.raises(RuntimeError):
        await post_project_draft_to(channel, _data("Purpose: plan the garden.\n"), _strings, None)
    assert all("$project save" not in post[1] for post in channel.posts)


async def test_a_long_text_is_split_across_messages_in_order_never_cut():
    paragraphs = [f"Step {i}: prepare bed {i} for the community garden." for i in range(200)]
    text = "\n".join(paragraphs) + "\n"
    assert len(text) > 3 * SLACK_CHUNK_SIZE
    client = MagicMock()
    client.files_upload_v2 = AsyncMock(side_effect=ChannelFileUploadTransient("500 cbfail"))
    client.chat_postMessage = AsyncMock(return_value={"ok": True, "channel": "C0PROJ1", "ts": "1764400000.000100"})
    channel = SlackResponseChannel(client, "C0PROJ1", "xoxb-test")
    channel.language = "en"
    await post_project_draft_to(channel, _data(text), _strings, None)
    sent = [call.kwargs["text"] for call in client.chat_postMessage.call_args_list]
    assert sent[0] == FALLBACK_LINE
    body = sent[1:-2]
    assert len(body) >= 3 and all(len(chunk) <= SLACK_CHUNK_SIZE for chunk in body)
    assert "".join(body).replace("\n", "") == text.replace("\n", "")
    assert sent[-1] == "`$project save ab12`"


async def test_the_draft_file_is_uploaded_in_the_thread_the_draft_was_posted_in():
    class ThreadChannel(Channel):
        async def send_file(self, content: bytes, filename: str, title: str, thread_id=None) -> None:
            self.posts.append(("file-thread", thread_id))

    channel = ThreadChannel()
    await post_project_draft_to(channel, _data("Purpose: plan the garden.\n"), _strings, None,
                                thread_id="1729760000.000100")
    assert ("file-thread", "1729760000.000100") in channel.posts
