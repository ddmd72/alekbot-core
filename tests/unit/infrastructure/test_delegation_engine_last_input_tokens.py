"""`DelegationResult.last_input_tokens`: the input size of the run's LAST model call, every input leg (uncached input,
cache read, cache creation), on each way the run ends; a project turn's fold ceiling reads it (PROJECT_CHANNELS_RFC
§5.5)."""
from typing import List, Optional
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.domain.llm import MessagePart, UsageMetadata
from src.domain.turn_clock import CURRENT_TURN_CLOCK, TurnClock
from src.infrastructure.delegation_engine import DelegationEngine
from src.ports.llm_port import LLMRequest, LLMResponse, Message, ToolCall


def _usage(prompt: int, read: int = 0, created: int = 0) -> UsageMetadata:
    return UsageMetadata(prompt_tokens=prompt, cache_read_tokens=read, cache_creation_tokens=created,
                         completion_tokens=7, total_tokens=prompt + 7)


def _engine() -> DelegationEngine:
    engine = DelegationEngine(MagicMock())
    engine._execute_tool_calls = AsyncMock(return_value=[
        MagicMock(name="tr", result_str="r", file_data=None, structured_data=None, history_context=None,
                  delivery_items=[], async_dispatch=None, failed=False)])
    return engine


async def _run(responses: List[LLMResponse], max_turns: int = 5, clock: Optional[TurnClock] = None):
    async def call_llm(req, turn):
        return responses[turn - 1] if turn - 1 < len(responses) else responses[-1]

    token = CURRENT_TURN_CLOCK.set(clock) if clock else None
    try:
        return await _engine().execute(
            call_llm=call_llm, context={}, max_turns=max_turns, terminal_tool="deliver_response",
            base_request=LLMRequest(model_name="m", messages=[Message(role="user", parts=[MessagePart(text="hi")])]),
            use_turn_clock=clock is not None)
    finally:
        if token:
            CURRENT_TURN_CLOCK.reset(token)


DELEGATE = ToolCall(name="delegate_to_specialist", args={"intent": "search_web", "query": "q"})
DELIVER = ToolCall(name="deliver_response", args={"text": "done"})


async def test_a_final_text_reports_every_input_leg_of_the_last_call():
    result = await _run([LLMResponse(text="", tool_calls=[DELEGATE], usage_metadata=_usage(900, 100_000, 5000)),
                         LLMResponse(text="done", usage_metadata=_usage(1200, 140_000, 300))])
    assert result.text == "done" and result.last_input_tokens == 141_500


async def test_a_terminal_tool_reports_its_own_call():
    result = await _run([LLMResponse(text="", tool_calls=[DELEGATE], usage_metadata=_usage(10)),
                         LLMResponse(text="", tool_calls=[DELIVER], usage_metadata=_usage(20, 30, 40))])
    assert result.terminal_tool_args == {"text": "done"} and result.last_input_tokens == 90


async def test_a_wrap_up_reports_the_wrap_up_call():
    clock = TurnClock.start(budget_s=100, wrap_up_reserve_s=200)      # in reserve: the first call is the wrap-up
    result = await _run([LLMResponse(text="", tool_calls=[DELIVER], usage_metadata=_usage(5, 6, 7))], clock=clock)
    assert result.last_input_tokens == 18


async def test_a_run_out_of_turns_reports_its_last_call():
    result = await _run([LLMResponse(text="", tool_calls=[DELEGATE], usage_metadata=_usage(1, 2, 3)),
                         LLMResponse(text="", tool_calls=[DELEGATE], usage_metadata=_usage(4, 5, 6))], max_turns=2)
    assert result.failed is True and result.last_input_tokens == 15


@pytest.mark.parametrize("earlier", [_usage(50_000, 50_000), None])
async def test_a_last_call_without_usage_reports_none(earlier):
    result = await _run([LLMResponse(text="", tool_calls=[DELEGATE], usage_metadata=earlier),
                         LLMResponse(text="done")])
    assert result.last_input_tokens is None
