import pytest
from unittest.mock import AsyncMock, MagicMock

from src.adapters.http_call_control_plane_adapter import HttpCallControlPlaneAdapter
from src.domain.voice_call_buffer import VoiceCallBuffer
from src.domain.voice_call_pace import CallPace
from src.domain.voice_pace import VoicePace
from src.domain.voice_text_view import TextMark, marks_from_record
from src.domain.voice_pause import WaitingPause


@pytest.mark.asyncio
async def test_fetch_session_config_sends_oidc_bearer_token():
    fake_response = MagicMock()
    fake_response.json.return_value = {"instructions": "you are Lelik", "user_id": "u1"}
    fake_response.raise_for_status = MagicMock()
    fake_client = AsyncMock()
    fake_client.post.return_value = fake_response

    adapter = HttpCallControlPlaneAdapter(
        main_service_url="https://main.example.com",
        id_token_provider=lambda: "fake-oidc-token",
        http_client=fake_client,
    )

    config = await adapter.fetch_session_config(ticket="ticket-123")

    assert config == {"instructions": "you are Lelik", "user_id": "u1"}
    fake_client.post.assert_awaited_once()
    call = fake_client.post.await_args
    assert call.args[0] == "https://main.example.com/voice/session-config"
    assert call.kwargs["headers"] == {"Authorization": "Bearer fake-oidc-token"}
    assert call.kwargs["json"] == {"ticket": "ticket-123"}


@pytest.mark.asyncio
async def test_submit_transcript_posts_buffer_payload():
    fake_response = MagicMock()
    fake_response.raise_for_status = MagicMock()
    fake_client = AsyncMock()
    fake_client.post.return_value = fake_response

    adapter = HttpCallControlPlaneAdapter(
        main_service_url="https://main.example.com",
        id_token_provider=lambda: "fake-oidc-token",
        http_client=fake_client,
    )
    buffer = VoiceCallBuffer(call_id="c1", turns=[], usage_by_model={"gpt-realtime-2.1": {"audio_input_tokens": 10}}, transcript_text="hi")

    await adapter.submit_transcript(call_id="c1", user_id="u1", account_id="a1", buffer=buffer)

    call = fake_client.post.await_args
    assert call.args[0] == "https://main.example.com/voice/submit-transcript"
    assert call.kwargs["json"]["call_id"] == "c1"
    assert call.kwargs["json"]["user_id"] == "u1"
    assert call.kwargs["json"]["account_id"] == "a1"
    assert call.kwargs["json"]["usage_by_model"] == {"gpt-realtime-2.1": {"audio_input_tokens": 10}}


@pytest.mark.asyncio
@pytest.mark.parametrize("place", [None, "", "nearest street address 12 Oak Street, Springfield"])
async def test_submit_transcript_carries_the_call_place_only_when_there_is_one(place):
    """Where the call was made from (words, never coordinates), sent with a kept call note to the memory inbox."""
    fake_client = AsyncMock()
    fake_client.post.return_value = MagicMock()
    adapter = HttpCallControlPlaneAdapter("https://main.example.com", lambda: "tok", http_client=fake_client)
    buffer = VoiceCallBuffer(call_id="c1", turns=[], usage_by_model={}, transcript_text="")

    await adapter.submit_transcript(call_id="c1", user_id="u1", account_id="a1", buffer=buffer, call_place=place)

    payload = fake_client.post.await_args.kwargs["json"]
    if place:
        assert payload["call_place"] == place
    else:
        assert "call_place" not in payload


@pytest.mark.asyncio
@pytest.mark.parametrize("send", [False, True])
async def test_submit_transcript_carries_the_send_to_project_mark_only_when_set(send):
    """The learner asked Lelik to send the tutor call to their project: the main service sends the call's turns there."""
    fake_client = AsyncMock()
    fake_client.post.return_value = MagicMock()
    adapter = HttpCallControlPlaneAdapter("https://main.example.com", lambda: "tok", http_client=fake_client)
    buffer = VoiceCallBuffer(call_id="c1", turns=[], usage_by_model={}, transcript_text="")

    await adapter.submit_transcript(call_id="c1", user_id="u1", account_id="a1", buffer=buffer, send_to_project=send)

    payload = fake_client.post.await_args.kwargs["json"]
    if send:
        assert payload["send_to_project"] is True
    else:
        assert "send_to_project" not in payload


@pytest.mark.asyncio
@pytest.mark.parametrize("pace, pause", [(None, None), (CallPace(VoicePace.SLOW), None), (None, WaitingPause.LONG)])
async def test_submit_transcript_carries_the_pace_and_the_pause_only_when_there_is_one_to_tell(pace, pause):
    fake_client = AsyncMock()
    fake_client.post.return_value = MagicMock()
    adapter = HttpCallControlPlaneAdapter("https://main.example.com", lambda: "tok", http_client=fake_client)
    buffer = VoiceCallBuffer(call_id="c1", turns=[], usage_by_model={}, transcript_text="")

    await adapter.submit_transcript(call_id="c1", user_id="u1", account_id="a1", buffer=buffer, pace=pace,
                                    pause=pause)

    payload = fake_client.post.await_args.kwargs["json"]
    assert CallPace.from_record(payload.get("pace")) == pace and ("pace" in payload) is (pace is not None)
    assert payload.get("voice_pause") == (pause.value if pause is not None else None)


@pytest.mark.asyncio
@pytest.mark.parametrize("marks", [(), (TextMark(1, False, True), TextMark(1, True, False))])
async def test_submit_transcript_carries_where_the_calls_text_was_away_only_when_it_was(marks):
    fake_client = AsyncMock()
    fake_client.post.return_value = MagicMock()
    adapter = HttpCallControlPlaneAdapter("https://main.example.com", lambda: "tok", http_client=fake_client)
    buffer = VoiceCallBuffer(call_id="c1", turns=[], usage_by_model={}, transcript_text="")

    await adapter.submit_transcript(call_id="c1", user_id="u1", account_id="a1", buffer=buffer, text_marks=marks)

    payload = fake_client.post.await_args.kwargs["json"]
    assert marks_from_record(payload.get("text_view")) == marks and ("text_view" in payload) is bool(marks)
