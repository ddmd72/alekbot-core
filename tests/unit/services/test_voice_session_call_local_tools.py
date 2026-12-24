"""The relay reads a call's call-local tools from the call-local tools key (COACHING_PLATFORM_RFC §6.6), declaring
each to the session when the session's tools lack it; the older keys, written by main services before P8, are no
longer read (the relay has read the new key since P2). The new-shape tools here carry no project type's name: the relay answers what the config
carries."""
import asyncio
import json
from dataclasses import replace
from datetime import date
from typing import List
from unittest.mock import AsyncMock, MagicMock

from src.domain.call_local_tool import CALL_LOCAL_TOOLS_FIELD, Collect, ListItem, ServeList, serve
from src.domain.coaching_types.learning.call_word_lists import LEARNT_PHRASES
from src.domain.coaching_types.learning.voice_lesson_note import LESSON_NOTE
from src.domain.voice_playback_tracker import PlaybackTracker
from src.ports.realtime_session_port import RealtimeSessionEvent as E
from src.services.voice_session_service import VoiceSessionService, _CallState
from tests.unit.domain.test_call_local_tool import _tool as stored_things
from tests.unit.services.test_voice_session_lesson_note import _TOOLS, _XAI, _hold, _opening, _session

DAY = date(2026, 3, 2)
LEARNT_FIELD = "tutor_learnt"                                          # the older key, no longer written
LEARNT = ServeList({"name": LEARNT_PHRASES, "description": "learnt", "parameters": {"type": "object"}}, DAY,
                   tuple(ListItem(f"die Frage {n}", (("word", f"die Frage {n}"),)) for n in range(1, 4)), ("word",), (), 12,
                   {"none": "none", "all_given": "all given", "more_left": "more", "none_left": "no more"})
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


async def test_a_config_with_only_the_old_keys_has_no_call_local_tool():
    # P8: the older keys are no longer written nor read, `lesson_note` included (it was answered by name).
    order: List[str] = []
    session = _session(_events(_call(LEARNT_PHRASES)), order)

    control, state = await _run(session, {LEARNT_FIELD: LEARNT.to_config()},
                                tools=[*_TOOLS, LEARNT.declaration])

    assert state.serve_lists == {} and state.collects == {}
    control.delegate.assert_awaited()                                   # the name goes the delegation's way
    assert _declared(session) == ["delegate_to_specialist", LEARNT_PHRASES]   # the session's own tools, unchanged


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
    other_day = replace(LEARNT, day=date(2026, 3, 1), items=LEARNT.items[:1])

    _, state = await _run(session, {LEARNT_FIELD: other_day.to_config(),
                                    CALL_LOCAL_TOOLS_FIELD: [LEARNT.to_config()]},
                          tools=[*_TOOLS, LEARNT.declaration])

    first, _ = serve(LEARNT, "{}", set())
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


async def test_asking_a_list_again_in_one_call_brings_the_next_items_and_the_calls_end_reports_nothing_of_it():
    order: List[str] = []
    short = replace(LEARNT, cap=2)

    control, state = await _run(_session(_events(_call(LEARNT_PHRASES, "l1"), _call(LEARNT_PHRASES, "l2")), order),
                                {CALL_LOCAL_TOOLS_FIELD: [short.to_config()]})

    first, given = serve(short, "{}", set())
    second, rest = serve(short, "{}", set(given))
    assert (len(given), len(rest)) == (2, 1)
    assert order == ["create", f"result l1={first}", f"result l2={second}", "create"]
    assert state.served[LEARNT_PHRASES] == {*given, *rest} and state.serve_lists[LEARNT_PHRASES].items == LEARNT.items
    assert not any("learnt" in key for key in control.submit_transcript.await_args.kwargs)
