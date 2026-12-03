"""A prefill-only request on the wire (`LLMRequest.prefill_only`, the project cache keep-alive;
decisions/project_cache_keepalive.md), per provider, at the SDK boundary.

What must hold: the request differs from the same request sent as a turn only in what is not part of the cached prefix.
- Claude (the real SDK over `httpx.MockTransport`): `max_tokens` 0 on a non-streamed request (the API refuses 0 with
  `stream`); the thinking and effort settings, tools, system and messages unchanged; the empty answer is read with its
  usage; no same-provider model fallback (another model's cache is not this one); a request that would need
  `output_config.format` is refused before anything is sent (0 is refused with it).
- OpenAI (`client.responses.create`): the smallest `max_output_tokens`; everything else, reasoning included, unchanged.
- Adapters that ignore the flag keep the request's own `max_tokens`."""
import copy
import json
from typing import Any, Dict, List

import httpx
import pytest
from anthropic import AsyncAnthropic

from src.adapters.claude_adapter import ClaudeAdapter
from src.adapters.openai_adapter import OpenAIAdapter
from src.domain.exceptions import LLMClientError, LLMServerError
from src.domain.llm import (
    PROMPT_CACHE_BOUNDARY,
    USER_TURN_SYSTEM_ANCHOR,
    CacheLifetime,
    LLMRequest,
    Message,
    MessagePart,
    PromptCacheConfig,
)
from tests.unit.adapters.test_openai_adapter import _make_response as _openai_response

KEY = "lamp-orbit-fern"
SYSTEM = "identity {\n Alex's assistant\n}\n" + PROMPT_CACHE_BOUNDARY + "\nproject {\n garden shed at 12 Oak Street\n}"
LONG = PromptCacheConfig(enabled=True, cache_last_message=True, lifetime=CacheLifetime.LONG)
SCHEMA = {"type": "object", "properties": {"full_response": {"type": "string"}}, "required": ["full_response"]}
TOOL = {"name": "lookup", "description": "Look a thing up.",
        "parameters": {"type": "object", "properties": {"q": {"type": "string"}}, "required": ["q"]}}
EMPTY_ANSWER = {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "content": [],
                "stop_reason": "max_tokens", "stop_sequence": None,
                "usage": {"input_tokens": 12, "output_tokens": 0, "cache_read_input_tokens": 41_000,
                          "cache_creation_input_tokens": 40}}
OVERLOADED = {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}}
REJECTED = {"type": "error", "error": {"type": "invalid_request_error", "message": "captured by the test"}}


def _messages() -> List[Message]:
    return [Message(role="user", parts=[MessagePart(text="[2026-11-02 Mon 09:58 WET] Alex wants a shed plan")]),
            Message(role="model", parts=[MessagePart(text="The shed plan has three steps.")]),
            Message(role="user", parts=[MessagePart(text="[2026-11-02 Mon 10:00 WET] Alex wants the roof fixed"),
                                        MessagePart(text=USER_TURN_SYSTEM_ANCHOR, turn_local=True)])]


def _request(model: str = "claude-opus-5-5", **over: Any) -> LLMRequest:
    fields: Dict[str, Any] = dict(model_name=model, system_instruction=SYSTEM, messages=_messages(), tools=[TOOL],
                                  response_schema=SCHEMA, thinking="high", max_tokens=16_000, turn_key=KEY,
                                  cache_config=LONG)
    fields.update(over)
    return LLMRequest(**fields)


async def _claude(request: LLMRequest, answers: List[httpx.Response]) -> tuple:
    """The real adapter and SDK; the bodies that left, in order, and the response or the raised error."""
    sent: List[Dict[str, Any]] = []

    def sink(req: httpx.Request) -> httpx.Response:
        sent.append(json.loads(req.content))
        return answers.pop(0) if answers else httpx.Response(400, json=REJECTED)

    adapter = ClaudeAdapter(api_key="x")
    http = httpx.AsyncClient(transport=httpx.MockTransport(sink))
    adapter.client = AsyncAnthropic(api_key="x", max_retries=0, http_client=http)
    try:
        try:
            return sent, await adapter.generate_content(request)
        except Exception as e:   # the caller asserts on it
            return sent, e
    finally:
        await http.aclose()


class TestClaude:
    async def test_the_keepalive_sends_max_tokens_zero_unstreamed_and_otherwise_the_turns_request(self):
        [turn], _ = await _claude(_request(), [])
        [ping], response = await _claude(_request(prefill_only=True), [httpx.Response(200, json=EMPTY_ANSWER)])

        assert ping["max_tokens"] == 0 and not ping.get("stream")
        assert turn["stream"] is True and turn["max_tokens"] == 16_000
        drop = ("max_tokens", "stream")
        assert {k: v for k, v in ping.items() if k not in drop} == {k: v for k, v in turn.items() if k not in drop}
        assert ping["thinking"] == turn["thinking"] and ping["output_config"] == turn["output_config"]

        usage = response.usage_metadata
        assert (usage.cache_read_tokens, usage.cache_creation_tokens, usage.prompt_tokens) == (41_000, 40, 12)

    async def test_an_overloaded_keepalive_is_not_retried_on_another_model(self):
        sent, error = await _claude(_request(prefill_only=True), [httpx.Response(529, json=OVERLOADED)])
        assert isinstance(error, LLMServerError) and len(sent) == 1

    async def test_a_turn_still_falls_back_to_the_next_model_down(self):
        sent, error = await _claude(_request(), [httpx.Response(529, json=OVERLOADED)])
        assert isinstance(error, LLMClientError) and [b["model"] for b in sent] == ["claude-opus-5-5",
                                                                                    "claude-sonnet-5-5"]

    async def test_a_keepalive_that_would_need_a_structured_output_format_is_refused_before_sending(self):
        sent, error = await _claude(_request(prefill_only=True, tools=None), [])
        assert isinstance(error, ValueError) and sent == []

    def test_only_the_long_lifetime_gets_a_keepalive_interval(self):
        adapter = ClaudeAdapter(api_key="x")
        assert adapter.cache_keepalive_s("claude-opus-5-5", CacheLifetime.LONG) == 55 * 60
        assert adapter.cache_keepalive_s("claude-opus-5-5", CacheLifetime.STANDARD) is None
        assert adapter.cache_keepalive_s("gpt-6.1-sol", CacheLifetime.LONG) is None


async def _openai(request: LLMRequest) -> Dict[str, Any]:
    adapter = OpenAIAdapter(api_key="test-key")
    captured: Dict[str, Any] = {}

    async def create(**kwargs):
        captured.update(copy.deepcopy(kwargs))
        return _openai_response(text="OK")

    adapter.client.responses.create = create
    await adapter.generate_content(request=request)
    return captured


class TestOpenAI:
    @pytest.mark.parametrize("thinking", ["low", "high"])
    async def test_the_keepalive_sends_the_smallest_output_and_otherwise_the_turns_request(self, thinking):
        cache = PromptCacheConfig(enabled=True, cache_last_message=True)
        turn = await _openai(_request("gpt-6.1-sol", thinking=thinking, cache_config=cache))
        ping = await _openai(_request("gpt-6.1-sol", thinking=thinking, cache_config=cache, prefill_only=True))

        assert ping["max_output_tokens"] == 16 and turn["max_output_tokens"] == 16_000
        assert {k: v for k, v in ping.items() if k != "max_output_tokens"} == {
            k: v for k, v in turn.items() if k != "max_output_tokens"}
        assert ping["reasoning"] == turn["reasoning"]

    def test_the_thirty_minute_retention_models_get_a_keepalive_interval(self):
        adapter = OpenAIAdapter(api_key="test-key")
        assert adapter.cache_keepalive_s("gpt-6.1-sol", CacheLifetime.LONG) == 25 * 60
        assert adapter.cache_keepalive_s("gpt-5.6-mini", CacheLifetime.STANDARD) == 25 * 60
        assert adapter.cache_keepalive_s("gpt-5.4-mini", CacheLifetime.LONG) is None
