"""The engine's `result_guidance` hook (the project pilot's): each tool result of a batch goes through it; the returned
guidance rides beside the result as the declared field, the returned notes end the user message that carries the batch's
results, as its last text parts (no message is added); no hook (or no guidance) changes nothing, with or without a turn
key."""
from unittest.mock import MagicMock

import pytest

from src.domain.agent import AgentResponse
from src.domain.llm import LLMRequest, LLMResponse, Message, MessagePart, ToolCall
from src.infrastructure.delegation_engine import DelegationEngine

KEY = "lamp-orbit-fern"


class _Coordinator:
    def get_execution_mode(self, intent):
        return None

    async def handle_delegation(self, intent, query, context, calling_agent_id):
        return AgentResponse.success(task_id="t", agent_id="x", result=f"result of {query}")


def _calls(*queries):
    return LLMResponse(text="", tool_calls=[ToolCall(name="delegate_to_specialist", thought_signature=f"toolu_{i}",
                                                     args={"intent": "search_web", "query": q})
                                            for i, q in enumerate(queries)])


async def _run(script, **kw):
    seen, queue = [], list(script)

    async def call_llm(req, turn):
        seen.append(req.model_copy(deep=True))
        return queue.pop(0)

    request = LLMRequest(model_name="m", messages=[Message(role="user", parts=[MessagePart(text="hi")])])
    await DelegationEngine(_Coordinator()).execute(
        call_llm=call_llm, base_request=request, context={}, max_turns=5, terminal_tool="deliver_response", **kw)
    return seen


def _responses(request):
    return [p.tool_response["response"] for m in request.messages for p in m.parts if p.tool_response]


def _after_tool_turn(request):
    return request.messages[3:]


NOTE = "placed"


def _results_message_layout(request):
    """The last message's parts in order: ("tool", name) for a tool result, ("text", text, turn_local) for a text part."""
    return [("tool", p.tool_response["name"]) if p.tool_response else ("text", p.text, p.turn_local)
            for p in request.messages[-1].parts]


@pytest.mark.parametrize("turn_key", [None, KEY])
async def test_guidance_rides_beside_the_result_and_the_note_ends_the_results_message(turn_key):
    seen_calls = []

    async def hook(tool_call, tool_result):
        seen_calls.append((tool_call.args["query"], tool_result.result_str))
        return f"guidance for {tool_call.args['query']}", [NOTE]

    seen = await _run([_calls("felt"), LLMResponse(text="done")], result_guidance=hook, turn_key=turn_key)
    [first] = _responses(seen[1])
    assert seen_calls == [("felt", "result of felt")]
    assert first["guidance"] == "guidance for felt" and "result of felt" in first["result"]
    assert _after_tool_turn(seen[1]) == [] and seen[1].messages[-1].role == "user"      # no message is added
    assert _results_message_layout(seen[1]) == [("tool", "delegate_to_specialist"), ("text", NOTE, False)]


async def test_each_result_of_a_batch_is_guided_and_the_notes_keep_the_batch_order():
    async def hook(tool_call, tool_result):
        query = tool_call.args["query"]
        return (None if query == "a" else f"G-{query}"), [query]

    seen = await _run([_calls("a", "b"), LLMResponse(text="done")], result_guidance=hook)
    a, b = _responses(seen[1])
    assert "guidance" not in a and b["guidance"] == "G-b"
    assert _after_tool_turn(seen[1]) == []
    assert _results_message_layout(seen[1]) == [
        ("tool", "delegate_to_specialist"), ("tool", "delegate_to_specialist"), ("text", "a", False), ("text", "b", False)]


@pytest.mark.parametrize("turn_key", [None, KEY])
async def test_without_a_hook_nothing_is_added(turn_key):
    seen = await _run([_calls("felt"), LLMResponse(text="done")], turn_key=turn_key)
    [response] = _responses(seen[1])
    assert set(response) == {"result"} and _after_tool_turn(seen[1]) == []


async def test_the_hooks_of_one_batch_run_concurrently_and_the_results_stay_in_call_order():
    import asyncio

    first_in, second_in = asyncio.Event(), asyncio.Event()

    async def hook(tool_call, tool_result):
        query = tool_call.args["query"]
        mine, other = (first_in, second_in) if query == "a" else (second_in, first_in)
        mine.set()
        await asyncio.wait_for(other.wait(), timeout=2)   # the handshake completes only when both run at once
        return f"G-{query}", []

    seen = await _run([_calls("a", "b"), LLMResponse(text="done")], result_guidance=hook)
    a, b = _responses(seen[1])
    assert (a["guidance"], b["guidance"]) == ("G-a", "G-b")


async def test_a_hook_slower_than_the_turn_clock_returns_the_results_unguided(caplog, monkeypatch):
    import asyncio
    import logging

    from src.domain.turn_clock import CURRENT_TURN_CLOCK, TurnClock

    async def slow_hook(tool_call, tool_result):
        await asyncio.sleep(5)
        return "never", []

    clock = TurnClock.start(budget_s=100, wrap_up_reserve_s=0)
    monkeypatch.setattr(TurnClock, "call_timeout", lambda self, now=None: 0.05)
    token = CURRENT_TURN_CLOCK.set(clock)
    seen = []
    queue = [_calls("a"), LLMResponse(text="done")]

    async def call_llm(req, turn):
        seen.append(req.model_copy(deep=True))
        return queue.pop(0)

    request = LLMRequest(model_name="m", messages=[Message(role="user", parts=[MessagePart(text="hi")])])
    try:
        with caplog.at_level(logging.WARNING):
            await DelegationEngine(_Coordinator()).execute(
                call_llm=call_llm, base_request=request, context={}, max_turns=5,
                terminal_tool="deliver_response", result_guidance=slow_hook, use_turn_clock=True)
    finally:
        CURRENT_TURN_CLOCK.reset(token)
    [response] = _responses(seen[1])
    assert "guidance" not in response and "result of a" in response["result"]
    assert len([r for r in caplog.records if "result guidance cut" in r.getMessage()]) == 1


async def test_a_cut_keeps_the_guidance_of_the_hooks_that_finished_and_leaves_the_rest_unguided(monkeypatch):
    import asyncio

    from src.domain.turn_clock import CURRENT_TURN_CLOCK, TurnClock

    async def hook(tool_call, tool_result):
        query = tool_call.args["query"]
        if query == "b":
            await asyncio.sleep(5)   # past the clock
        return f"G-{query}", []

    clock = TurnClock.start(budget_s=100, wrap_up_reserve_s=0)
    monkeypatch.setattr(TurnClock, "call_timeout", lambda self, now=None: 0.1)
    token = CURRENT_TURN_CLOCK.set(clock)
    try:
        seen = await _run([_calls("a", "b", "c"), LLMResponse(text="done")], result_guidance=hook,
                          use_turn_clock=True)
    finally:
        CURRENT_TURN_CLOCK.reset(token)
    a, b, c = _responses(seen[1])
    assert a["guidance"] == "G-a" and c["guidance"] == "G-c" and "guidance" not in b
    assert "result of a" in a["result"] and "result of b" in b["result"] and "result of c" in c["result"]


async def test_a_hooks_note_is_the_last_text_part_of_the_results_message_and_is_never_stored_activity():
    from src.domain.project_tool_activity import render_tool_activity

    async def hook(tool_call, tool_result):
        return None, [f"note for {tool_call.args['query']}"]

    request = LLMRequest(model_name="m", messages=[Message(role="user", parts=[MessagePart(text="hi")])])
    seen, queue = [], [_calls("a", "b"), _calls("c"), LLMResponse(text="done")]

    async def call_llm(req, turn):
        seen.append(req.model_copy(deep=True))
        return queue.pop(0)

    result = await DelegationEngine(_Coordinator()).execute(
        call_llm=call_llm, base_request=request, context={}, max_turns=5, terminal_tool="deliver_response",
        result_guidance=hook)
    first = seen[1].messages
    assert len(first) == 3 and [m.role for m in first] == ["user", "model", "user"]
    texts = [p.text for p in first[-1].parts if p.text]
    assert texts == ["note for a", "note for b"]                       # call order, last parts of the results message
    assert [p.tool_response is not None for p in first[-1].parts[:2]] == [True, True]
    assert len(seen[2].messages) == 5                                   # exactly 2 messages per batch
    assert seen[2].messages[:3] == first                                # byte for byte on the next request
    activity = render_tool_activity(result.messages[1:])
    assert "result of a" in activity and "note for" not in activity


@pytest.mark.parametrize("project", [False, True])
async def test_in_a_project_request_the_notes_are_turn_local_and_what_arrived_meanwhile_is_outside_text(project):
    """NATIVE_TURN_HISTORY_RFC §4.1: a project request's notes on a tool-results message are turn-local (a model with a
    per-turn channel sends them there, never in the stored items); what arrived while the turn ran is outside text and
    stays a user item. Any other request keeps unmarked notes."""
    from unittest.mock import AsyncMock

    from src.domain.turn_clock import CURRENT_TURN_CLOCK, MEANWHILE_HEADER, TurnClock

    async def hook(tool_call, tool_result):
        return None, [NOTE]

    meanwhile = [Message(role="user", parts=[MessagePart(text="Robin: the yard closes at five")], created_at=50.0)]
    clock = TurnClock.start(budget_s=10_000, wrap_up_reserve_s=10, fetch_since=AsyncMock(side_effect=[[], meanwhile]))
    clock.marked, clock.snapshot_at = True, 10.0
    token = CURRENT_TURN_CLOCK.set(clock)
    seen, queue = [], [_calls("felt"), LLMResponse(text="done")]

    async def call_llm(req, turn):
        seen.append(req.model_copy(deep=True))
        return queue.pop(0)

    request = LLMRequest(model_name="m", project_layout=project, messages=[Message(role="user", parts=[
        MessagePart(text="hi"), MessagePart(text="Turn note.", turn_local=True)])])
    try:
        await DelegationEngine(_Coordinator()).execute(
            call_llm=call_llm, base_request=request, context={}, max_turns=5, terminal_tool="deliver_response",
            result_guidance=hook, use_turn_clock=True, turn_key=KEY)
    finally:
        CURRENT_TURN_CLOCK.reset(token)
    texts = [(p.text.startswith(MEANWHILE_HEADER) or "Robin:" in p.text, p.turn_local, p.third_party)
             for p in seen[1].messages[-1].parts if p.text]
    assert texts == [(False, project, False), (True, project, project)]
