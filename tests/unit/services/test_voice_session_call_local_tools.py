"""The relay reads a call's call-local tools from whichever config shape its main service wrote
(COACHING_PLATFORM_RFC §6.6): the call-local tools key alone when present (its tools declared to the session when the
session's tools lack them), the older keys otherwise; so the relay and the main service deploy in either order without
a call losing its tools. The new-shape tools here carry no project type's name: the relay answers what the config
carries."""
import asyncio
import json
from datetime import date
from typing import List
from unittest.mock import AsyncMock, MagicMock

from src.domain.call_local_tool import CALL_LOCAL_TOOLS_FIELD, Collect, serve
from src.domain.coaching_types.learning.voice_learnt_phrases import (
    LEARNT_FIELD,
    LEARNT_PHRASES,
    LearntList,
    LearntPhrase,
    learnt_phrases_tool,
)
from src.domain.coaching_types.learning.voice_learnt_phrases import learnt_phrases_tool_declaration
from src.domain.coaching_types.learning.voice_lesson_note import LESSON_NOTE
from src.domain.voice_playback_tracker import PlaybackTracker
from src.ports.realtime_session_port import RealtimeSessionEvent as E
from src.services.voice_session_service import VoiceSessionService, _CallState
from tests.unit.domain.test_call_local_tool import _tool as stored_things
from tests.unit.services.test_voice_session_lesson_note import _TOOLS, _XAI, _hold, _opening, _session

DAY = date(2026, 3, 2)
LEARNT = LearntList(DAY, tuple(LearntPhrase(f"die Frage {n}", "the question", "Office", DAY, DAY, n % 2, 0, False)
                               for n in range(1, 4)))
JOT = Collect({"name": "jot", "description": "a private note", "parameters": {"type": "object"}}, ("what",), "noted")


async def _run(session, extra: dict, tools=None):
    control = AsyncMock()
    config = {"instructions": "you are Lelik", "user_id": "u1", "account_id": "a1",
              "tools": list(_TOOLS if tools is None else tools), "mode": "tutor", "voice": _XAI.to_dict(), **extra}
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


def _call(name, call_id="l1", **arguments):
    return E(type="tool_call", payload={"call_id": call_id, "name": name, "arguments": json.dumps(arguments)})


def _events(*calls):
    async def events():
        for e in _opening():
            yield e
        yield E(type="response_created", payload={})
        for call in calls:
            yield call
        yield E(type="response_done", payload={})
        await _hold()
        yield  # pragma: no cover
    return events


def _declared(session) -> List[str]:
    return [tool["name"] for tool in session.open.await_args.kwargs["tools"]]


async def test_a_config_with_only_the_old_keys_answers_as_before():
    order: List[str] = []
    session = _session(_events(_call(LEARNT_PHRASES)), order)

    control, state = await _run(session, {LEARNT_FIELD: LEARNT.to_config()},
                                tools=[*_TOOLS, learnt_phrases_tool_declaration()])

    first, _ = serve(learnt_phrases_tool(LEARNT), "{}", set())
    assert order == ["create", f"result l1={first}", "create"]
    control.delegate.assert_not_awaited()
    assert set(state.collects) == {LESSON_NOTE}                        # the older relay answered lesson_note by name
    assert _declared(session) == ["delegate_to_specialist", LEARNT_PHRASES]   # nothing declared twice


async def test_a_config_with_only_the_new_key_declares_its_tools_and_answers_them():
    order: List[str] = []
    session = _session(_events(_call("stored_things", place="garage"), _call("jot", "j1", what=" the second gate remote ")),
                       order)

    control, state = await _run(session, {CALL_LOCAL_TOOLS_FIELD: [stored_things().to_config(), JOT.to_config()]})

    things, _ = serve(stored_things(), {"place": "garage"}, set())
    assert order == ["create", f"result l1={things}", "result j1=noted", "create"]
    control.delegate.assert_not_awaited()
    assert _declared(session) == ["delegate_to_specialist", "stored_things", "jot"]
    assert state.notes == ["the second gate remote"] and state.served["stored_things"] == {"rain coat", "umbrella"}
    assert LESSON_NOTE not in state.collects                            # only what the config carries


async def test_with_both_shapes_the_new_key_is_read_alone_and_no_tool_is_declared_twice():
    order: List[str] = []
    session = _session(_events(_call(LEARNT_PHRASES)), order)
    other_day = LearntList(date(2026, 3, 1), LEARNT.phrases[:1])

    _, state = await _run(session, {LEARNT_FIELD: other_day.to_config(),
                                    CALL_LOCAL_TOOLS_FIELD: [learnt_phrases_tool(LEARNT).to_config()]},
                          tools=[*_TOOLS, learnt_phrases_tool_declaration()])

    first, _ = serve(learnt_phrases_tool(LEARNT), "{}", set())
    assert order == ["create", f"result l1={first}", "create"]
    assert state.serve_lists[LEARNT_PHRASES].day == DAY
    assert _declared(session) == ["delegate_to_specialist", LEARNT_PHRASES]


async def test_an_unreadable_new_entry_is_not_answered_and_the_rest_are():
    order: List[str] = []
    session = _session(_events(_call("stored_things")), order)

    control, state = await _run(session, {CALL_LOCAL_TOOLS_FIELD: [{"kind": "serve_list"}, JOT.to_config()]})

    assert set(state.collects) == {"jot"} and state.serve_lists == {}
    control.delegate.assert_awaited()                                   # the name goes the delegation's way
    assert _declared(session) == ["delegate_to_specialist", "jot"]
