"""A tutor call sent to the learner's project by asking Lelik (domain/voice_call_to_project.py), and the record of a turn
the caller cut. The relay answers `send_call_to_project` at once, marks the call, owes the reply that tells the learner,
and reports the mark with the call's end; a call of a response the caller cut is not run. A barged-in turn records only
what was played up to the cut, and says it was interrupted: the project's file is built from these turns."""
from typing import Any, List, Tuple

from src.domain.voice_call_buffer import VoiceCallBuffer
from src.domain.voice_call_to_project import SEND_CALL_TO_PROJECT, SEND_CALL_TO_PROJECT_OK
from src.ports.realtime_session_port import RealtimeSessionEvent as E
from src.services.voice_session_service import _CANCELLED_TOOL_CALL
from tests.unit.services.test_voice_session_lesson_note import _hold, _opening, _run, _session
from tests.unit.services.test_voice_session_live_text import (
    LELIK_FIRST,
    LELIK_SECOND,
    LELIK_THIRD,
    _Call,
)

_OK = f"result p1={SEND_CALL_TO_PROJECT_OK}"


def _send(call_id="p1"):
    return E(type="tool_call", payload={"call_id": call_id, "name": SEND_CALL_TO_PROJECT, "arguments": "{}"})


def _reported_mark(control) -> Any:
    return control.submit_transcript.await_args.kwargs.get("send_to_project")


class TestAsked:
    async def test_the_call_is_answered_at_once_marked_and_the_reply_follows_the_response(self):
        order: List[str] = []

        async def events():
            for e in _opening():
                yield e
            yield E(type="response_created", payload={})
            yield E(type="model_transcript", payload={"text": "a line"})
            yield _send()
            order.append("next event")
            yield E(type="response_done", payload={})
            await _hold()
            yield  # pragma: no cover

        control, state = await _run(_session(events, order))

        # The pickup's create; the answer before the loop takes its next event; then the owed reply once the response
        # ended (never a create during an active response).
        assert order == ["create", _OK, "next event", "create"]
        control.delegate.assert_not_awaited()
        assert state.send_to_project is True
        assert _reported_mark(control) is True

    async def test_asking_twice_answers_both_and_marks_the_call_once_with_one_reply(self):
        order: List[str] = []

        async def events():
            for e in _opening():
                yield e
            yield E(type="response_created", payload={})
            yield _send("p1")
            yield _send("p2")
            yield E(type="response_done", payload={})
            await _hold()
            yield  # pragma: no cover

        control, _ = await _run(_session(events, order))

        assert order == ["create", _OK, f"result p2={SEND_CALL_TO_PROJECT_OK}", "create"]
        assert _reported_mark(control) is True

    async def test_a_call_in_a_response_the_caller_cut_is_not_run_and_marks_nothing(self):
        order: List[str] = []

        async def events():
            for e in _opening():
                yield e
            yield E(type="response_created", payload={})
            yield E(type="speech_started", payload={})   # relay-owned turns: the barge-in cancels the response
            yield _send()
            yield E(type="response_done", payload={})
            await _hold()
            yield  # pragma: no cover

        session = _session(events, order)
        session.cancel_response.side_effect = lambda: order.append("cancel")
        control, state = await _run(session, voice=None)

        assert order == ["create", "cancel", f"result p1={_CANCELLED_TOOL_CALL}"]
        assert state.send_to_project is False
        assert "send_to_project" not in control.submit_transcript.await_args.kwargs

    async def test_a_call_never_asked_reports_no_mark(self):
        async def events():
            for e in _opening():
                yield e
            await _hold()
            yield  # pragma: no cover

        control, _ = await _run(_session(events, []))

        assert "send_to_project" not in control.submit_transcript.await_args.kwargs


class TestTurnRecord:
    """Relay-owned turns (the barge-in cancels the response) with the live text on, as a tutor web call has."""

    @staticmethod
    async def _call_with_buffer() -> Tuple[_Call, List[VoiceCallBuffer]]:
        call = await _Call("tutor", provider="openai").start()
        reported: List[VoiceCallBuffer] = []

        async def submit_transcript(**kwargs: Any) -> None:
            reported.append(kwargs["buffer"])

        call.service._control_plane.submit_transcript = submit_transcript  # type: ignore[method-assign]
        return call, reported

    async def test_a_barged_in_turn_records_what_was_played_and_says_it_was_interrupted(self):
        call, reported = await self._call_with_buffer()
        await call.says("response_done")            # the pickup's response
        await call.says("response_created")
        await call.audio(1600)
        await call.delta(LELIK_FIRST, 0)
        await call.delta(LELIK_SECOND, 100)          # starts at byte 800
        await call.says("model_transcript", text=LELIK_FIRST + LELIK_SECOND + LELIK_THIRD)
        await call.play(400)                         # the first phrase was heard, the second was not
        await call.says("speech_started", item_id="item-u1")
        await call.says("response_done")
        await call.end()

        turn = reported[0].turns[-1]
        assert turn.response_text == LELIK_FIRST
        assert turn.finish_reason == "interrupted"

    async def test_a_turn_that_ran_to_its_end_keeps_its_whole_text(self):
        call, reported = await self._call_with_buffer()
        await call.says("response_done")
        await call.says("response_created")
        await call.audio(1600)
        await call.delta(LELIK_FIRST, 0)
        await call.says("model_transcript", text=LELIK_FIRST + LELIK_SECOND)
        await call.says("response_done")
        await call.end()

        turn = reported[0].turns[-1]
        assert turn.response_text == LELIK_FIRST + LELIK_SECOND
        assert turn.finish_reason == "completed"


async def test_a_barged_in_turn_without_live_text_keeps_the_provider_text_and_says_it_was_interrupted():
    order: List[str] = []

    async def events():
        for e in _opening():
            yield e
        yield E(type="response_created", payload={})
        yield E(type="model_transcript", payload={"text": "a line"})
        yield E(type="speech_started", payload={})
        yield E(type="response_done", payload={})
        await _hold()
        yield  # pragma: no cover

    control, _ = await _run(_session(events, order), voice=None)

    turn = control.submit_transcript.await_args.kwargs["buffer"].turns[-1]
    assert (turn.response_text, turn.finish_reason) == ("a line", "interrupted")
