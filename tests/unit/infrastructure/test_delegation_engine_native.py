"""The DelegationEngine's native accumulator (NATIVE_PROJECT_HISTORY_RFC §3.2, slice S2), through the real Claude and
OpenAI adapters with the SDK boundary mocked.

In native mode the engine's accumulator is the native transcript: after call k the session extends by call k's
`native_items`, and call k+1 sends it as stored plus the tool results. What must hold on the wire, per provider:
- in-loop request k+1 = request k + the canonical output k + the tool results (markers aside);
- the run's result carries the session: the last request's items followed by the final output, with no marker;
- the next run's first request starts with exactly those stored items.
"""
import json
from typing import Any, List
from unittest.mock import MagicMock

import pytest

from src.adapters.claude_adapter import ClaudeAdapter
from src.adapters.openai_adapter import OpenAIAdapter
from src.domain.llm import LLMRequest, LLMResponse, ToolCall
from src.infrastructure.agent_coordinator import AgentCoordinator
from src.infrastructure.delegation_engine import DelegationEngine, ToolResult
from tests.unit.adapters.test_native_codec_wire import (
    ANSWER,
    CLAUDE_MODEL,
    DELIVER,
    OPENAI_MODEL,
    OWNER_1,
    OWNER_2,
    PLAN,
    REASON_AND_CALL,
    THINK_AND_CALL,
    _claude_answer,
    _claude_canonical,
    _claude_head_request,
    _ClaudeSdk,
    _markers,
    _openai_answer,
    _openai_canonical,
    _openai_head_request,
    _OpenAISdk,
    _strip,
    _user,
)

SECOND_CLAUDE_CALL = [
    {"type": "thinking", "thinking": "Check the rules too.", "signature": "sig-shed-3"},
    {"type": "tool_use", "id": "toolu_shed_3", "name": "read_project_file", "input": {"path": "rules.md"}},
]
SECOND_OPENAI_CALL = [
    {"type": "reasoning", "id": "rs_shed_3", "summary": [], "encrypted_content": "enc-shed-3"},
    {"type": "function_call", "id": "fc_shed_3", "call_id": "call_shed_3", "name": "read_project_file",
     "arguments": "{\"path\": \"rules.md\"}", "status": "completed"},
]


class _Provider:
    """One provider's real adapter, its scripted SDK and the shapes of its wire."""

    def __init__(self, name: str):
        self.name = name
        if name == "claude":
            self.adapter = ClaudeAdapter(api_key="test-key")
            outputs = [THINK_AND_CALL, SECOND_CLAUDE_CALL, DELIVER, DELIVER]
            self.sdk = _ClaudeSdk(self.adapter, [_claude_answer(o) for o in outputs])
            self.session = self.adapter.open_native_session(_claude_head_request())
            self.model, self.key, self.lead = CLAUDE_MODEL, "messages", 0
            self.canonical = [[_claude_canonical(o)] for o in outputs]
        else:
            self.adapter = OpenAIAdapter(api_key="test-key")
            outputs = [REASON_AND_CALL, SECOND_OPENAI_CALL, ANSWER, ANSWER]
            self.sdk = _OpenAISdk(self.adapter, [_openai_answer(o) for o in outputs])
            self.session = self.adapter.open_native_session(_openai_head_request())
            self.model, self.key, self.lead = OPENAI_MODEL, "input", len(self.session.head["lead"])
            self.canonical = [_openai_canonical(o) for o in outputs]

    def wire(self, call: int) -> List[Any]:
        return self.sdk.calls[call][self.key]


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


async def _read(tc: ToolCall) -> ToolResult:
    return ToolResult(name=tc.name, result_str=f"{tc.args.get('path')}: {PLAN}")


async def _run(provider: _Provider, session: Any, words: str):
    async def call_llm(request: LLMRequest, turn: int) -> LLMResponse:
        return await provider.adapter.generate_content(request)

    return await DelegationEngine(MagicMock(spec=AgentCoordinator)).execute(
        call_llm=call_llm,
        base_request=LLMRequest(model_name=provider.model, messages=[_user(words)], native_session=session),
        context={}, max_turns=5, terminal_tool="deliver_response", local_tools={"read_project_file": _read},
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["claude", "openai"])
async def test_in_loop_request_extends_the_previous_one_by_its_output_and_the_tool_results(name):
    provider = _Provider(name)

    result = await _run(provider, provider.session, OWNER_1)

    # Claude ends on `deliver_response`, OpenAI on its JSON text: two tool rounds, then the answer.
    assert not result.failed and len(provider.sdk.calls) == 3
    for k in range(2):
        before, after = _strip(provider.wire(k)), _strip(provider.wire(k + 1))
        prefix = len(before) + len(provider.canonical[k])
        assert _dumps(after[:prefix]) == _dumps(before + provider.canonical[k])
        results = after[prefix:]
        ids = [json.dumps(r) for r in results]
        assert results and all("tool_result" in i or "function_call_output" in i for i in ids)
        assert _dumps(provider.sdk.calls[k + 1]["tools"]) == _dumps(provider.sdk.calls[k]["tools"])
    # The run's session: the last request's items (the head's leading items are not items) and the final output.
    session = result.native_session
    assert session is not None and session.head == provider.session.head
    assert _dumps(session.items) == _dumps(_strip(provider.wire(2))[provider.lead:] + provider.canonical[2])
    assert _markers(session.items) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["claude", "openai"])
async def test_next_run_starts_with_the_stored_items(name):
    provider = _Provider(name)
    first = await _run(provider, provider.session, OWNER_1)
    stored = first.native_session.items
    await _run(provider, first.native_session, OWNER_2)

    next_request = _strip(provider.wire(3))[provider.lead:]
    assert _dumps(next_request[:len(stored)]) == _dumps(stored)
    assert len(next_request) == len(stored) + 1
