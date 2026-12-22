"""A lesson call's `learnt_phrases` (domain/coaching_types/learning/voice_learnt_phrases.py): the relay answers it at
once from the learnt list
the call's config carried, never delegates it, owes the reply that speaks it, gives a phrase once per call and reports
nothing of it with the call's end. A call whose config carries no list (an unbound tutor call) has no such tool: the
name goes the delegation's way, as any other."""
import asyncio
import json
from datetime import date
from typing import List, Optional
from unittest.mock import AsyncMock, MagicMock

from src.domain.coaching_types.learning.voice_learnt_phrases import (
    ANSWER_CAP, LEARNT_FIELD, LEARNT_PHRASES, LearntList, LearntPhrase, answer, learnt_phrases_tool,
)
from src.domain.call_local_tool import CALL_LOCAL_TOOLS_FIELD
from src.domain.voice_playback_tracker import PlaybackTracker
from src.ports.realtime_session_port import RealtimeSessionEvent as E
from src.services.voice_session_service import VoiceSessionService, _CallState
from tests.unit.services.test_voice_session_lesson_note import _TOOLS, _XAI, _hold, _opening, _session

DAY = date(2026, 3, 2)
LEARNT = LearntList(DAY, tuple(LearntPhrase(f"das Training {n}", "the workout", "Gym", DAY, DAY, n % 3, 0, n == 5)
                               for n in range(1, ANSWER_CAP + 4)))


async def _run(session, learnt: Optional[dict]):
    control = AsyncMock()
    # The call's list as the call-local tool the main service writes (COACHING_PLATFORM_RFC §6.6; the older key is no
    # longer written nor read, P8).
    # A list that does not read is carried as an unreadable entry of the same data.
    parsed = LearntList.from_config(learnt) if learnt is not None else None
    entry = learnt_phrases_tool(parsed).to_config() if parsed is not None else {"kind": "serve_list", **(learnt or {})}
    config = {"instructions": "you are Lelik", "user_id": "u1", "account_id": "a1", "tools": _TOOLS, "mode": "tutor",
              "voice": _XAI.to_dict(), **({CALL_LOCAL_TOOLS_FIELD: [entry]} if learnt is not None else {})}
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
        await asyncio.sleep(0.3)
        return
        yield  # pragma: no cover

    await service.handle_call(ticket="t1", inbound_audio=inbound(), send_outbound_audio=AsyncMock(),
                              clear_outbound_audio=AsyncMock(), playback=PlaybackTracker())
    return control, states[0]


def _ask(call_id="l1", **arguments):
    return E(type="tool_call", payload={"call_id": call_id, "name": LEARNT_PHRASES, "arguments": json.dumps(arguments)})


def _events(*asks):
    async def events():
        for e in _opening():
            yield e
        yield E(type="response_created", payload={})
        for ask in asks:
            yield ask
        yield E(type="response_done", payload={})
        await _hold()
        yield  # pragma: no cover
    return events


async def test_the_relay_answers_at_once_from_the_calls_list_and_owes_the_reply():
    order: List[str] = []

    control, state = await _run(_session(_events(_ask()), order), LEARNT.to_config())

    first, _ = answer(LEARNT, "{}", set())
    assert order == ["create", f"result l1={first}", "create"]          # answered, then the owed reply
    control.delegate.assert_not_awaited()
    listed = state.serve_lists[LEARNT_PHRASES]
    assert (listed.day, listed.items) == (LEARNT.day, learnt_phrases_tool(LEARNT).items)


async def test_asking_again_in_the_call_brings_the_next_phrases_and_records_nothing():
    order: List[str] = []

    control, state = await _run(_session(_events(_ask("l1"), _ask("l2")), order), LEARNT.to_config())

    given: set = set()
    first, now = answer(LEARNT, "{}", given)
    given.update(now)
    second, _ = answer(LEARNT, "{}", given)
    assert order == ["create", f"result l1={first}", f"result l2={second}", "create"]
    assert len(state.served[LEARNT_PHRASES]) == len(LEARNT.phrases)
    report = control.submit_transcript.await_args.kwargs
    assert "send_to_project" not in report and not any("learnt" in key for key in report)
    # the list itself is never changed
    listed = state.serve_lists[LEARNT_PHRASES]
    assert (listed.day, listed.items) == (LEARNT.day, learnt_phrases_tool(LEARNT).items)


async def test_a_call_without_the_list_delegates_the_name_like_any_other_tool():
    order: List[str] = []

    control, state = await _run(_session(_events(_ask()), order), None)

    assert LEARNT_PHRASES not in state.serve_lists
    control.delegate.assert_awaited()
    assert not any(entry.startswith("result l1=learnt_phrases") for entry in order)


async def test_an_unreadable_list_answers_nothing_locally():
    order: List[str] = []

    control, state = await _run(_session(_events(_ask()), order), {"day": "soon", "phrases": []})

    assert LEARNT_PHRASES not in state.serve_lists
    control.delegate.assert_awaited()
