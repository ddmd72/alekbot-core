"""Integration test for the PROJECT_TURN_OWN_WORDS_ARE_A_CACHE_BREAKPOINT contract (PROJECT_CHANNELS_RFC §5.3).

Real adapter code, mocked SDK boundary: Claude through ClaudeCapturingStub, OpenAI through OpenAIResponsesCapturingStub.
A project turn after one stored turn, mid-turn after a tool round: the own words of the current message are a cache
breakpoint on both providers.
"""
import pytest

from src.adapters.claude_adapter import ClaudeAdapter
from src.adapters.openai_adapter import OpenAIAdapter
from src.domain.llm import USER_TURN_SYSTEM_ANCHOR, CacheLifetime, PromptCacheConfig, ToolCall
from src.ports.llm_port import LLMRequest, Message, MessagePart
from tests.contracts.adapter_contracts import PROJECT_TURN_OWN_WORDS_ARE_A_CACHE_BREAKPOINT
from tests.integration.offline.adapters.conftest import ClaudeCapturingStub, OpenAIResponsesCapturingStub

_OWN = "[2026-11-02 Mon 10:07 WET] Alex wants the roofing felt ordered for the shed"
_MESSAGES = [
    Message(role="user", parts=[MessagePart(text="[2026-11-02 Mon 10:00 WET] Alex wants the shed roof fixed before the rain")]),
    Message(role="model", parts=[MessagePart(text="Roof first, then the door.")]),
    Message(role="user", parts=[
        MessagePart(text=_OWN),
        MessagePart(text=USER_TURN_SYSTEM_ANCHOR, turn_local=True),
        MessagePart(text="Turn note: the roof is the open item of the garden shed.", turn_local=True),
    ]),
    Message(role="model", parts=[MessagePart(tool_call=ToolCall(
        name="delegate_to_specialist", args={"intent": "search_memory", "query": "roofing felt"},
        thought_signature="call_1"))]),
    Message(role="user", parts=[MessagePart(tool_response={
        "name": "delegate_to_specialist", "response": {"result": "10 m2"}, "tool_use_id": "call_1"})]),
]


@pytest.mark.asyncio
async def test_claude_project_turn_cache_contract():
    adapter = ClaudeAdapter(api_key="test-key")
    stub = ClaudeCapturingStub().install(adapter)
    await adapter.generate_content(LLMRequest(
        model_name="claude-sonnet-5-5", system_instruction="Static rules.", messages=_MESSAGES,
        cache_config=PromptCacheConfig(enabled=True, cache_last_message=True, lifetime=CacheLifetime.LONG)))
    PROJECT_TURN_OWN_WORDS_ARE_A_CACHE_BREAKPOINT.validate("claude", {**stub.captured_kwargs, "own_text": _OWN})


@pytest.mark.asyncio
async def test_openai_project_turn_cache_contract():
    adapter = OpenAIAdapter(api_key="test-key")
    stub = OpenAIResponsesCapturingStub().install(adapter)
    await adapter.generate_content(LLMRequest(
        model_name="gpt-6.1-sol", system_instruction="Static rules.", messages=_MESSAGES,
        cache_config=PromptCacheConfig(enabled=True, cache_last_message=True)))
    PROJECT_TURN_OWN_WORDS_ARE_A_CACHE_BREAKPOINT.validate("openai", {**stub.captured_kwargs, "own_text": _OWN})
