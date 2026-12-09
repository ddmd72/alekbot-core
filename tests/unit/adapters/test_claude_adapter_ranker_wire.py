"""Wire test: `LlmRanker` over a real `ClaudeAdapter`, mocked at the SDK boundary (`client.messages.stream`).

Pins what the fallback engine sends to Claude (model by tier, adaptive thinking at effort low, a strict schema in
`output_config.format`, no tools) and what it does with the final message. docs/how_to/ADAPTER_WIRE_TESTING.md, Layer 1.
"""
import copy
import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.adapters.claude_adapter import ClaudeAdapter
from src.domain.exceptions import RankingUnavailable
from src.domain.ranking import ContextSection, Decision, RankingInput, RankingItem, RankingRequest, RankingTable
from src.domain.ranking_texts import ANSWER_TITLE, render_ranking_input
from src.domain.user import PerformanceTier
from src.services.llm_ranker import LlmRanker
from tests.contracts.adapter_contracts import SCHEMA_WITHOUT_TOOLS_USES_NATIVE_FORMAT

_SHED = RankingItem("c0:plan", "Household → Garden shed (goal) · plan", "the owner talks about the shed")
_FELT = RankingItem("c0:felt", "Household → Garden shed (goal) · roofing felt", "ten square metres are ordered")
_REQUEST = RankingRequest(
    (ContextSection("PURPOSE", "Rank what the owner is doing."),), (), "",
    RankingInput("owner message", "Is the shed roof felt here yet?"),
    (RankingTable("chains", "How well does this fit", Decision.GRADE_EACH,
                  ("unrelated", "background", "applicable", "decisive"), (_SHED, _FELT)),))


def _final(text="", stop_reason="end_turn"):
    block = MagicMock(type="text", text=text)
    usage = MagicMock(input_tokens=10, output_tokens=5, cache_creation_input_tokens=0, cache_read_input_tokens=0)
    return MagicMock(content=[block], usage=usage, stop_reason=stop_reason)


def _install(adapter, sdk_response):
    calls = []
    stream = AsyncMock()
    stream.get_final_message = AsyncMock(return_value=sdk_response)
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=stream)
    cm.__aexit__ = AsyncMock(return_value=None)

    def capture(**kwargs):
        calls.append({k: copy.deepcopy(v) for k, v in kwargs.items() if k != "messages"} | {"messages": kwargs["messages"]})
        return cm

    adapter.client.messages.stream = capture
    return calls


@pytest.fixture
def ranker_and_calls(monkeypatch):
    monkeypatch.delenv("CLAUDE_SMALL_MODEL", raising=False)
    adapter = ClaudeAdapter(api_key="test")
    answer = json.dumps({"scores": {"t0_i0": 2.0, "t0_i1": 0.0}})
    calls = _install(adapter, _final(answer))
    ranker = LlmRanker(adapter, tier=PerformanceTier.ECO, thinking="low", max_tokens=8192, timeout_s=12.0,
                       provider="claude")
    return ranker, calls, adapter


async def test_the_wire_request_is_adaptive_thinking_at_low_effort_with_a_strict_schema_and_no_tools(ranker_and_calls):
    ranker, calls, _ = ranker_and_calls
    await ranker.rank("user-1", "acc", _REQUEST)
    kw = calls[0]
    assert kw["model"] == "claude-haiku-5-5"
    assert kw["thinking"] == {"type": "adaptive"}
    assert kw["output_config"]["effort"] == "low"
    assert kw["max_tokens"] == 8192
    assert kw["tools"] == []
    schema = kw["output_config"]["format"]["schema"]
    assert schema["additionalProperties"] is False
    assert schema["properties"]["scores"]["additionalProperties"] is False
    assert schema["properties"]["scores"]["required"] == ["t0_i0", "t0_i1"]
    assert ANSWER_TITLE in json.dumps(kw["system"])
    (message,) = kw["messages"]
    assert message["role"] == "user" and message["content"][0]["text"] == render_ranking_input(_REQUEST)
    SCHEMA_WITHOUT_TOOLS_USES_NATIVE_FORMAT.validate("claude", kw)


async def test_the_final_message_becomes_the_judgements(ranker_and_calls):
    ranker, _, _ = ranker_and_calls
    result = await ranker.rank("user-1", "acc", _REQUEST)
    assert result.judgements["chains"]["c0:plan"].probabilities == pytest.approx((0.0, 0.0, 1.0, 0.0))
    assert result.judgements["chains"]["c0:felt"].probabilities == pytest.approx((1.0, 0.0, 0.0, 0.0))


async def test_a_refusal_stop_reason_is_unavailable(ranker_and_calls):
    ranker, _, adapter = ranker_and_calls
    _install(adapter, _final("", stop_reason="refusal"))
    with pytest.raises(RankingUnavailable, match="LLMRefusalError"):
        await ranker.rank("user-1", "acc", _REQUEST)
