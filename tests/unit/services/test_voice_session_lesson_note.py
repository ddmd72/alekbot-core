"""A tutor call's `lesson_note` (domain/coaching_types/learning/voice_lesson_note.py): the relay answers it at once with
"ok", before anything
else, never delegates it and never starts a response for it; the note is kept on the call and reaches the page as a
`note` line. A response that only wrote a note owes the caller a reply; one that spoke owes nothing."""
import asyncio
import json
from typing import List
from unittest.mock import AsyncMock, MagicMock

from src.domain.call_local_tool import CALL_LOCAL_TOOLS_FIELD, Collect
from src.domain.coaching_types.learning.voice_lesson_note import LESSON_NOTE, LESSON_NOTE_OK, NOTE
from src.domain.voice_playback_tracker import PlaybackTracker
from src.domain.voice_provider_profile import VOICE_PROVIDER_PROFILES
from src.ports.realtime_session_port import RealtimeSessionEvent as E
from src.services.voice_session_service import VoiceSessionService, _CallState
from tests.unit.services.test_voice_session_live_text import _Call, _lines

_XAI = VOICE_PROVIDER_PROFILES["xai"].session
_TOOLS = [{"name": "delegate_to_specialist", "description": "d", "parameters": {"type": "object"}}]
# The call carries `lesson_note` as a call-local tool (COACHING_PLATFORM_RFC §6.6): the relay no longer answers it by
# name from a config without the key (P8).
_NOTE_CONFIG = {CALL_LOCAL_TOOLS_FIELD: [Collect({"name": LESSON_NOTE}, (NOTE,), LESSON_NOTE_OK).to_config()]}
_NOTE_ONE = "note one"
_NOTE_TWO = "note two"


def _note(text=_NOTE_ONE, call_id="n1"):
    return E(type="tool_call", payload={"call_id": call_id, "name": LESSON_NOTE,
                                        "arguments": json.dumps({"note": text})})


def _delegation(call_id="c1"):
    return E(type="tool_call", payload={"call_id": call_id, "name": "delegate_to_specialist",
                                        "arguments": json.dumps({"intent": "search_web", "query": "a line"})})


def _opening():
    return [E(type="response_created", payload={}), E(type="response_done", payload={})]


async def _hold():
    await asyncio.sleep(10)


def _session(events, order: List[str]):
    session = AsyncMock()
    session.receive_events = MagicMock(return_value=events())
    session.request_response.side_effect = lambda: order.append("create")
    session.submit_tool_result.side_effect = lambda call_id, output: order.append(f"result {call_id}={output}")
    return session


async def _run(session, seconds=0.3, voice=_XAI):
    """One tutor call (xAI turns by default; `voice=None`: the legacy relay-owned session, whose barge-in cancels the
    active response); returns the control plane mock and the call's state."""
    control = AsyncMock()
    config = {"instructions": "you are Lelik", "user_id": "u1", "account_id": "a1", "tools": _TOOLS, "mode": "tutor",
              **_NOTE_CONFIG}
    if voice is not None:
        config["voice"] = voice.to_dict()
    control.fetch_session_config.return_value = config
    control.delegate.side_effect = AsyncMock(return_value="an answer")
    states: List[_CallState] = []
    service = VoiceSessionService(realtime_session_factory=MagicMock(return_value=session), control_plane=control,
                                  alert_sink=AsyncMock())
    consume = service._consume_events

    async def spy(*args, **kwargs):
        states.append(args[-1])
        return await consume(*args, **kwargs)

    service._consume_events = spy  # type: ignore[method-assign]

    async def inbound():
        await asyncio.sleep(seconds)
        return
        yield  # pragma: no cover

    await service.handle_call(ticket="t1", inbound_audio=inbound(), send_outbound_audio=AsyncMock(),
                              clear_outbound_audio=AsyncMock(), playback=PlaybackTracker())
    return control, states[0]


class TestAnswer:
    async def test_a_note_is_answered_ok_first_and_never_delegated(self):
        order: List[str] = []

        async def events():
            for e in _opening():
                yield e
            yield E(type="response_created", payload={})
            yield E(type="model_transcript", payload={"text": "a line"})
            yield _note()
            order.append("next event")
            yield E(type="response_done", payload={})
            await _hold()
            yield  # pragma: no cover

        control, state = await _run(_session(events, order))

        # The pickup's create, then the note's answer before the loop takes its next event; no reply for it.
        assert order == ["create", "result n1=ok", "next event"]
        control.delegate.assert_not_awaited()
        assert state.notes == [_NOTE_ONE]

    async def test_a_note_in_a_response_the_caller_cut_is_answered_and_kept(self):
        order: List[str] = []

        async def events():
            for e in _opening():
                yield e
            yield E(type="response_created", payload={})
            yield E(type="speech_started", payload={})   # relay-owned turns: the barge-in cancels the response
            yield _note()
            yield E(type="response_done", payload={})
            await _hold()
            yield  # pragma: no cover

        session = _session(events, order)
        session.cancel_response.side_effect = lambda: order.append("cancel")
        control, state = await _run(session, voice=None)

        # Answered "ok" (not the cancelled-call text), and no reply of its own: the caller's turn gets the reply.
        assert order == ["create", "cancel", "result n1=ok"]
        control.delegate.assert_not_awaited()
        assert state.notes == [_NOTE_ONE]

    async def test_an_empty_or_malformed_note_is_answered_and_keeps_nothing(self):
        order: List[str] = []

        async def events():
            for e in _opening():
                yield e
            yield E(type="response_created", payload={})
            yield E(type="model_transcript", payload={"text": "a line"})
            yield _note(text="   ", call_id="n1")
            yield E(type="tool_call", payload={"call_id": "n2", "name": LESSON_NOTE, "arguments": "{not json"})
            yield E(type="response_done", payload={})
            await _hold()
            yield  # pragma: no cover

        control, state = await _run(_session(events, order))

        assert order == ["create", "result n1=ok", "result n2=ok"]
        assert state.notes == []


class TestSpeech:
    async def test_a_response_that_spoke_with_its_note_starts_no_reply(self):
        order: List[str] = []

        async def events():
            for e in _opening():
                yield e
            yield E(type="response_created", payload={})
            yield E(type="audio_delta", payload={"frame": MagicMock(), "item_id": "a1"})
            yield _note()
            yield E(type="model_transcript", payload={"text": "a line"})
            yield E(type="response_done", payload={})
            await _hold()
            yield  # pragma: no cover

        await _run(_session(events, order))

        assert order == ["create", "result n1=ok"]

    async def test_a_response_that_only_wrote_a_note_owes_a_reply_started_after_its_end(self):
        order: List[str] = []

        async def events():
            for e in _opening():
                yield e
            yield E(type="response_created", payload={})
            yield _note()
            order.append("done")
            yield E(type="response_done", payload={})
            await _hold()
            yield  # pragma: no cover

        await _run(_session(events, order))

        assert order == ["create", "result n1=ok", "done", "create"]

    async def test_a_note_beside_a_delegation_adds_no_reply_of_its_own(self):
        order: List[str] = []

        async def events():
            for e in _opening():
                yield e
            yield E(type="response_created", payload={})
            yield _note()
            yield _delegation()
            yield E(type="response_done", payload={})
            await _hold()
            yield  # pragma: no cover

        await _run(_session(events, order))

        # The note's answer, the delegation's answer and the one reply that speaks it.
        assert order == ["create", "result n1=ok", "result c1=an answer", "create"]

    async def test_a_silent_note_while_the_caller_speaks_waits_for_their_turn_and_replies_once(self):
        order: List[str] = []

        async def events():
            for e in _opening():
                yield e
            yield E(type="response_created", payload={})
            yield _note()
            yield E(type="speech_started", payload={})
            yield E(type="response_done", payload={})
            order.append("turn")
            yield E(type="speech_stopped", payload={})
            yield E(type="response_created", payload={})   # xAI replies to the caller's turn itself
            yield E(type="turn_committed", payload={})
            yield E(type="audio_delta", payload={"frame": MagicMock(), "item_id": "a2"})
            yield E(type="response_done", payload={})
            await _hold()
            yield  # pragma: no cover

        await _run(_session(events, order))

        assert order == ["create", "result n1=ok", "turn"]


async def test_the_note_reaches_the_page_as_a_note_line_after_the_reply_that_carried_it():
    call = await _Call("tutor", extra=_NOTE_CONFIG).start()
    answered: List[tuple] = []

    async def submit(call_id, output):
        answered.append((call_id, output))

    call.provider.submit_tool_result = submit  # type: ignore[method-assign]
    await call.says("response_created")
    await call.audio(800)
    await call.delta("a line", 0)
    await call.says("tool_call", call_id="n1", name=LESSON_NOTE, arguments=json.dumps({"note": _NOTE_ONE}))
    await call.says("tool_call", call_id="n2", name=LESSON_NOTE, arguments=json.dumps({"note": _NOTE_TWO}))
    await call.says("response_done")
    await call.play(800)
    await call.end()

    assert answered == [("n1", "ok"), ("n2", "ok")]
    notes = [frame for frame in _lines(call.page) if frame.get("kind") == "note"]
    assert [(f["line"], f["op"], f["who"], f["text"]) for f in notes] == [
        ("l2", "set", "lelik", _NOTE_ONE), ("l3", "set", "lelik", _NOTE_TWO)]
    ends = {f["line"]: f["status"] for f in _lines(call.page) if f["op"] == "end"}
    assert ends == {"l1": "done", "l2": "done", "l3": "done"}
    # The reply's own text stays on its line.
    assert [f["text"] for f in _lines(call.page) if f["line"] == "l1" and f["op"] != "end"] == ["a line"]
