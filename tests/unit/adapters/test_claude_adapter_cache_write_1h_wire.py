"""Wire test (SDK boundary): the adapter reads `usage.cache_creation.ephemeral_1h_input_tokens` into the usage it
reports, so the ledger can price 1-hour writes at 2x. Without the split object only the total is reported."""
import asyncio

import httpx
from anthropic import AsyncAnthropic

from src.adapters.claude_adapter import ClaudeAdapter
from src.ports.llm_port import LLMRequest, Message, MessagePart
from tests.unit.contracts import claude_response_samples as cs
from tests.unit.contracts.claude_response_samples import events, sse


def _usage(five_minute: int, one_hour: int, *, with_split: bool = True) -> dict:
    use = cs.usage(300, 20, cache_write=five_minute + one_hour)
    if with_split:
        use["cache_creation"] = {"ephemeral_5m_input_tokens": five_minute, "ephemeral_1h_input_tokens": one_hour}
    else:
        del use["cache_creation"]
    return use


def _read_usage(use: dict):
    body = cs.message([cs.text("Done.")], use=use)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse(events(body)))

    async def run():
        adapter = ClaudeAdapter(api_key="x")
        http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter.client = AsyncAnthropic(api_key="x", max_retries=0, http_client=http)
        try:
            request = LLMRequest(model_name=cs.MODEL,
                                 messages=[Message(role="user", parts=[MessagePart(text="Hello")])])
            return (await adapter.generate_content(request)).usage_metadata
        finally:
            await http.aclose()

    return asyncio.run(run())


def test_five_minute_writes_only():
    usage = _read_usage(_usage(1000, 0))
    assert (usage.cache_creation_tokens, usage.cache_creation_1h_tokens) == (1000, 0)


def test_one_hour_writes_only():
    usage = _read_usage(_usage(0, 1000))
    assert (usage.cache_creation_tokens, usage.cache_creation_1h_tokens) == (1000, 1000)


def test_both_lifetimes():
    usage = _read_usage(_usage(400, 600))
    assert (usage.cache_creation_tokens, usage.cache_creation_1h_tokens) == (1000, 600)


def test_a_total_without_the_split_reports_no_one_hour_part():
    usage = _read_usage(_usage(1000, 0, with_split=False))
    assert (usage.cache_creation_tokens, usage.cache_creation_1h_tokens) == (1000, 0)


def test_total_tokens_is_the_sum_of_the_four_legs():
    use = cs.usage(1000, 200, cache_read=300, cache_write=50)
    usage = _read_usage(use)
    assert (usage.prompt_tokens, usage.completion_tokens) == (1000, 200)
    assert (usage.cache_read_tokens, usage.cache_creation_tokens) == (300, 50)
    assert usage.total_tokens == 1000 + 200 + 300 + 50
