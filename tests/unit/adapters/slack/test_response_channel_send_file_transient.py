"""SlackResponseChannel.send_file tells a transient upload failure (Slack 5xx, a timeout, a lost connection) from a
permanent one: the first is raised as `ChannelFileUploadTransient` so a caller can retry without knowing slack_sdk;
everything else is raised as it came."""
import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest
from slack_sdk.errors import SlackApiError, SlackRequestError

from src.adapters.slack.response_channel import SlackResponseChannel, is_transient_upload_error
from src.domain.exceptions import ChannelFileUploadTransient


def _channel(error: BaseException):
    client = MagicMock()
    client.files_upload_v2 = AsyncMock(side_effect=error)
    return SlackResponseChannel(client, "C0PROJ1", "xoxb-test")


def _api_error(status: int) -> SlackApiError:
    response = MagicMock()
    response.status_code = status
    return SlackApiError("failed", response)


TRANSIENT = [
    SlackRequestError("Failed to upload a file (status: 500, body: internal error: cbfail)"),
    SlackRequestError("Failed to upload a file (status: 503, body: unavailable)"),
    _api_error(502),
    asyncio.TimeoutError(),
    ConnectionResetError("reset"),
]
PERMANENT = [
    SlackRequestError("Failed to upload a file (status: 400, body: bad request)"),
    SlackRequestError("Failed to upload a file"),
    _api_error(403),
    SlackApiError("channel_not_found", {"status_code": 200, "error": "channel_not_found"}),
    RuntimeError("boom"),
]


@pytest.mark.parametrize("error", TRANSIENT, ids=lambda e: f"{type(e).__name__}:{e}"[:60])
async def test_a_transient_upload_failure_is_raised_as_the_domain_type_with_its_cause(error):
    assert is_transient_upload_error(error)
    with pytest.raises(ChannelFileUploadTransient) as raised:
        await _channel(error).send_file(b"x", "garden-plan-brief.md", "Brief")
    assert raised.value.__cause__ is error


@pytest.mark.parametrize("error", PERMANENT, ids=lambda e: f"{type(e).__name__}:{e}"[:60])
async def test_any_other_upload_failure_is_raised_as_it_came(error):
    assert not is_transient_upload_error(error)
    with pytest.raises(type(error)) as raised:
        await _channel(error).send_file(b"x", "garden-plan-brief.md", "Brief")
    assert raised.value is error
