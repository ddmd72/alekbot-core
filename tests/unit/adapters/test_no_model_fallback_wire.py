"""A request answered by the model it names or not at all (`LLMRequest.no_model_fallback`, the coaching plan check), at
the SDK boundary: the real SDK over `httpx.MockTransport`. The flag changes what a server error does and nothing that is
sent: the Claude body is byte for byte the one of the same request without it, and so is the OpenAI one."""
import json
from typing import Any, List

import httpx
import pytest
from anthropic import AsyncAnthropic

from src.adapters.claude_adapter import ClaudeAdapter
from src.domain.exceptions import LLMClientError, LLMServerError
from src.domain.llm import LLMRequest
from tests.unit.adapters.test_cache_keepalive_wire import OVERLOADED, REJECTED, _openai, _request


async def _bytes_sent(request: LLMRequest, *answers: httpx.Response) -> tuple:
    """The raw bodies that left, in order, and the error they ended with."""
    sent: List[bytes] = []
    waiting = list(answers)

    def sink(req: httpx.Request) -> httpx.Response:
        sent.append(req.content)
        return waiting.pop(0) if waiting else httpx.Response(400, json=REJECTED)

    adapter = ClaudeAdapter(api_key="x")
    async with httpx.AsyncClient(transport=httpx.MockTransport(sink)) as http:
        adapter.client = AsyncAnthropic(api_key="x", max_retries=0, http_client=http)
        with pytest.raises((LLMClientError, LLMServerError)) as raised:
            await adapter.generate_content(request)
    return sent, raised.value


def test_the_flag_is_off_unless_asked_for():
    assert _request().no_model_fallback is False


async def test_the_flag_changes_no_byte_of_the_request():
    [plain], _ = await _bytes_sent(_request())
    [off], _ = await _bytes_sent(_request(no_model_fallback=False))
    [flagged], _ = await _bytes_sent(_request(no_model_fallback=True))
    assert plain == off == flagged and b"fallback" not in plain


async def test_an_overloaded_model_is_the_answer_of_a_flagged_request():
    sent, error = await _bytes_sent(_request(no_model_fallback=True), httpx.Response(529, json=OVERLOADED))
    assert isinstance(error, LLMServerError) and [json.loads(b)["model"] for b in sent] == ["claude-opus-5-5"]


async def test_a_request_without_the_flag_still_steps_down():
    sent, _ = await _bytes_sent(_request(), httpx.Response(529, json=OVERLOADED))
    first, second = (json.loads(b) for b in sent)
    assert (first["model"], second["model"]) == ("claude-opus-5-5", "claude-sonnet-5-5")


async def test_an_adapter_with_no_such_step_sends_the_same_with_the_flag():
    def request(**over: Any) -> LLMRequest:
        return _request("gpt-6.1-sol", **over)
    assert await _openai(request(no_model_fallback=True)) == await _openai(request())
