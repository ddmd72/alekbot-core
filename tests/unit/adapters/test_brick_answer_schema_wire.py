"""Wire test of the response schema of the bricks (docs/how_to/ADAPTER_WIRE_TESTING.md): the reading of a call runs on the
project's own provider, so the schema must reach each SDK boundary that provider can be. OpenAI and Grok get it as
`text.format` json_schema, Claude as a strict-shaped `output_config.format` that keeps every enum, Gemini unchanged as
`response_json_schema`."""
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.adapters.claude_adapter import ClaudeAdapter
from src.adapters.gemini_adapter import GeminiAdapter
from src.adapters.grok_adapter import GrokAdapter
from src.adapters.openai_adapter import OpenAIAdapter
from src.domain.coaching_types.learning.brick_answer import RESPONSE_SCHEMA
from src.ports.llm_port import LLMRequest, Message, MessagePart
from tests.contracts.adapter_contracts import DICT_SCHEMA_IS_SENT_AS_JSON_SCHEMA


def _request(model):
    return LLMRequest(model_name=model, system_instruction="s", response_mime_type="application/json",
                      response_schema=RESPONSE_SCHEMA, thinking="low", max_tokens=4096, no_model_fallback=True,
                      messages=[Message(role="user", parts=[MessagePart(text="go")])])


def _walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


@pytest.mark.parametrize("adapter_class, model", [(OpenAIAdapter, "gpt-6-luna"), (GrokAdapter, "grok-4")])
async def test_the_responses_api_gets_the_schema_as_declared(adapter_class, model):
    resp = MagicMock(status="completed", output=[], output_text="{}")
    resp.usage = MagicMock(input_tokens=1, output_tokens=1, total_tokens=2,
                           input_tokens_details=MagicMock(cached_tokens=0, cache_write_tokens=0))
    adapter = adapter_class(api_key="k")
    adapter.client.responses.create = AsyncMock(return_value=resp)
    await adapter.generate_content(_request(model))
    fmt = adapter.client.responses.create.call_args.kwargs["text"]["format"]
    assert fmt["type"] == "json_schema" and fmt["schema"] == RESPONSE_SCHEMA


async def test_claude_gets_the_schema_strict_shaped_with_its_enums():
    adapter = ClaudeAdapter(api_key="k")
    captured = {}
    block = MagicMock()
    block.type, block.text = "text", "{}"
    usage = MagicMock(input_tokens=1, output_tokens=1, cache_creation_input_tokens=0, cache_read_input_tokens=0)
    stream = AsyncMock()
    stream.get_final_message = AsyncMock(return_value=MagicMock(content=[block], usage=usage,
                                                                stop_reason="end_turn"))
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=stream)
    cm.__aexit__ = AsyncMock(return_value=None)

    def capturing_stream(**kwargs):
        captured.update(kwargs)
        return cm

    adapter.client.messages.stream = capturing_stream
    await adapter.generate_content(_request("claude-sonnet-5-5"))
    sent = captured["output_config"]["format"]
    assert sent["type"] == "json_schema" and not captured.get("tools")
    objects = [n for n in _walk(sent["schema"]) if n.get("type") == "object"]
    assert len(objects) == 3 and all(o["additionalProperties"] is False for o in objects)
    assert [n["enum"] for n in _walk(sent["schema"]) if "enum" in n] == [
        n["enum"] for n in _walk(RESPONSE_SCHEMA) if "enum" in n]


async def test_gemini_gets_the_schema_unchanged():
    adapter = GeminiAdapter(api_key="k")
    usage = MagicMock(prompt_token_count=1, candidates_token_count=1, thoughts_token_count=0, total_token_count=2,
                      cached_content_token_count=0, tool_use_prompt_token_count=0)
    part = MagicMock(text="{}", function_call=None, thought=False, inline_data=None, executable_code=None,
                     code_execution_result=None, thought_signature=None)
    candidate = MagicMock(content=MagicMock(parts=[part]), finish_reason="STOP", grounding_metadata=None)
    adapter.client.aio.models.generate_content = AsyncMock(
        return_value=MagicMock(candidates=[candidate], usage_metadata=usage, text="{}"))
    await adapter.generate_content(_request("gemini-3-flash"))
    kwargs = adapter.client.aio.models.generate_content.call_args.kwargs
    DICT_SCHEMA_IS_SENT_AS_JSON_SCHEMA.validate("gemini", {**kwargs, "expected_schema": RESPONSE_SCHEMA})
