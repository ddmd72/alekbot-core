"""Wrap-up instead of a hard stop (RFC §5.2, plan delta D3)."""
from unittest.mock import AsyncMock, MagicMock

from src.domain.turn_clock import CURRENT_TURN_CLOCK, TurnClock, WRAP_UP_NOTE
from src.infrastructure.delegation_engine import DelegationEngine
from src.ports.llm_port import LLMRequest, LLMResponse, Message, ToolCall
from src.domain.llm import MessagePart


def _tool(name="delegate_to_specialist", **args):
    return ToolCall(name=name, args=args or {"intent": "search_web", "query": "q"})


def _engine():
    coordinator = MagicMock()
    engine = DelegationEngine(coordinator)
    engine.dispatch = AsyncMock(side_effect=AssertionError("must not dispatch"))
    return engine


def _req():
    return LLMRequest(model_name="m", messages=[Message(role="user", parts=[MessagePart(text="hi")])])


async def _run(engine, call_llm, clock, **kw):
    token = CURRENT_TURN_CLOCK.set(clock)
    try:
        return await engine.execute(call_llm=call_llm, base_request=_req(), context={},
                                    max_turns=kw.pop("max_turns", 5),
                                    terminal_tool="deliver_response", use_turn_clock=True, **kw)
    finally:
        CURRENT_TURN_CLOCK.reset(token)


async def test_in_reserve_the_first_call_is_a_wrap_up_with_the_note():
    clock = TurnClock.start(budget_s=100, wrap_up_reserve_s=200)  # already in reserve
    seen = []

    async def call_llm(req, turn):
        seen.append(req)
        return LLMResponse(text="", tool_calls=[ToolCall(name="deliver_response", args={"text": "partial"})])

    result = await _run(_engine(), call_llm, clock)
    assert result.terminal_tool_args == {"text": "partial"}
    last = seen[0].messages[-1]
    assert last.role == "user" and any(p.text == WRAP_UP_NOTE for p in last.parts)
    assert seen[0].timeout == clock.wrap_up_timeout()


async def test_wrap_up_does_not_dispatch_other_tools():
    clock = TurnClock.start(budget_s=100, wrap_up_reserve_s=200)

    async def call_llm(req, turn):
        return LLMResponse(text="", tool_calls=[_tool()])

    engine = _engine()
    # engine.dispatch raising is not enough: gather() would turn it into a failed result. _execute_tool_calls is the
    # one path to both the coordinator and the local tools, so neither count may move.
    engine._execute_tool_calls = AsyncMock(side_effect=engine._execute_tool_calls)
    result = await _run(engine, call_llm, clock)
    assert result.failed is True
    assert engine._execute_tool_calls.await_count == 0 and engine.dispatch.await_count == 0


async def test_last_allowed_turn_is_a_wrap_up():
    clock = TurnClock.start(budget_s=10_000, wrap_up_reserve_s=10)
    engine = _engine()
    engine.dispatch = AsyncMock(return_value=MagicMock(name="ToolResult"))
    calls = []

    async def call_llm(req, turn):
        calls.append(req)
        if turn < 2:
            return LLMResponse(text="", tool_calls=[_tool()])
        return LLMResponse(text="done so far")

    engine._execute_tool_calls = AsyncMock(return_value=[
        MagicMock(name="tr", result_str="r", file_data=None, structured_data=None,
                  history_context=None, delivery_items=[])
    ])
    result = await _run(engine, call_llm, clock, max_turns=2)
    assert result.text == "done so far"
    assert any(p.text == WRAP_UP_NOTE for p in calls[1].messages[-1].parts)


async def test_without_a_clock_nothing_changes():
    async def call_llm(req, turn):
        return LLMResponse(text="plain")

    engine = DelegationEngine(MagicMock())
    result = await engine.execute(call_llm=call_llm, base_request=_req(), context={},
                                  max_turns=3, terminal_tool="deliver_response")
    assert result.text == "plain"


async def test_step_is_tracked():
    clock = TurnClock.start(budget_s=10_000, wrap_up_reserve_s=10)
    steps = []

    async def call_llm(req, turn):
        steps.append(clock.step)
        return LLMResponse(text="x")

    await _run(DelegationEngine(MagicMock()), call_llm, clock)
    assert steps == ["thinking"]


class _Records:
    """A local record tool: a word already held is refused, any other is written; every call is kept."""

    def __init__(self):
        self.held = {"das Haus"}
        self.calls = []

    async def __call__(self, tool_call):
        from src.infrastructure.delegation_engine import ToolResult
        word = tool_call.args["word"]
        self.calls.append(word)
        if word in self.held:
            return ToolResult(name=tool_call.name, result_str=f"Tool note: nothing was written: {word} is held.",
                              failed=True)
        return ToolResult(name=tool_call.name, result_str=f"Tool note: added {word}.")


def _record(word):
    return ToolCall(name="learner_record", args={"kind": "word", "op": "add", "word": word})


async def _wrap_up_with(response, records):
    clock = TurnClock.start(budget_s=100, wrap_up_reserve_s=200)  # already in reserve: the first call is the wrap-up
    calls = []

    async def call_llm(req, turn):
        calls.append(req)
        return response
    result = await _run(DelegationEngine(MagicMock()), call_llm, clock, local_tools={"learner_record": records},
                        repair_refused_siblings=True)
    return result, calls


async def test_a_wrap_up_reply_sends_its_records_and_returns_with_no_further_round():
    from src.domain.project_tool_activity import render_tool_activity
    records = _Records()
    reply = ToolCall(name="deliver_response", args={"response": "done"})

    result, calls = await _wrap_up_with(LLMResponse(text="", tool_calls=[_record("die Tür"), reply]), records)

    assert len(calls) == 1 and result.terminal_tool_args == {"response": "done"} and result.failed is False
    assert records.calls == ["die Tür"]
    activity = render_tool_activity(result.terminal_round)
    assert 'Tool call: learner_record({"kind": "word", "op": "add", "word": "die Tür"})' in activity
    assert "Tool result: Tool note: added die Tür." in activity and "deliver_response" not in activity


async def test_a_record_refused_on_the_wrap_up_is_recorded_and_the_reply_still_returns():
    from src.domain.project_tool_activity import render_tool_activity
    records = _Records()
    reply = ToolCall(name="deliver_response", args={"response": "done"})

    result, calls = await _wrap_up_with(LLMResponse(text="", tool_calls=[_record("das Haus"), reply]), records)

    # No repair round on the wrap-up: there is no budget left for one.
    assert len(calls) == 1 and result.terminal_tool_args == {"response": "done"} and result.failed is False
    assert "Tool result: Tool note: nothing was written: das Haus is held." in render_tool_activity(
        result.terminal_round)


async def test_a_wrap_up_text_answer_sends_its_records_too():
    records = _Records()

    result, calls = await _wrap_up_with(LLMResponse(text="done so far", tool_calls=[_record("die Tür")]), records)

    assert len(calls) == 1 and result.text == "done so far" and records.calls == ["die Tür"]
    assert [p.tool_call.name for p in result.terminal_round[0].parts] == ["learner_record"]


async def test_without_use_turn_clock_an_in_reserve_clock_is_ignored():
    """A nested engine (e.g. a specialist's own DelegationEngine run SYNC from Smart)
    must not inherit the ambient clock: no wrap-up note, normal dispatch, clock.step
    untouched — only the orchestrator that owns the clock opts in."""
    clock = TurnClock.start(budget_s=100, wrap_up_reserve_s=200)  # already in reserve
    assert clock.in_reserve()
    clock.step = "untouched"
    coordinator = MagicMock()
    engine = DelegationEngine(coordinator)
    engine.dispatch = AsyncMock(return_value=MagicMock(
        name="tr", result_str="r", file_data=None, structured_data=None,
        history_context=None, delivery_items=[], failed=False,
    ))
    seen = []

    async def call_llm(req, turn):
        seen.append(req)
        if turn == 1:
            return LLMResponse(text="", tool_calls=[_tool()])
        return LLMResponse(text="final")

    token = CURRENT_TURN_CLOCK.set(clock)
    try:
        result = await engine.execute(call_llm=call_llm, base_request=_req(), context={},
                                      max_turns=5, terminal_tool="deliver_response")
    finally:
        CURRENT_TURN_CLOCK.reset(token)

    assert result.text == "final"
    engine.dispatch.assert_awaited()
    assert all(not any(p.text == WRAP_UP_NOTE for p in r.messages[-1].parts) for r in seen)
    assert clock.step == "untouched"
