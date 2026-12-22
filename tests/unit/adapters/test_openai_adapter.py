import asyncio
import json
import pytest
from unittest.mock import MagicMock, AsyncMock, patch
import openai

from src.adapters.openai_adapter import OpenAIAdapter
from src.domain.exceptions import (
    LLMClientError,
    LLMNetworkError,
    LLMRateLimitError,
    LLMServerError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from src.domain.user import PerformanceTier
from src.ports.llm_port import (
    LLMRequest,
    Message,
    MessagePart,
    ToolCall,
    PromptCacheConfig,
    PROMPT_CACHE_BOUNDARY,
)


# ============================================================================
# Helpers — mock Responses API response object
# ============================================================================

def _make_response(text="", output=None, usage=None, function_calls=None):
    """Build a mock Responses API response object."""
    resp = MagicMock()

    if output is None:
        output = []
        if text:
            msg_item = MagicMock()
            msg_item.type = "message"
            text_block = MagicMock()
            text_block.type = "output_text"
            text_block.text = text
            text_block.annotations = []
            msg_item.content = [text_block]
            output.append(msg_item)
        if function_calls:
            for fc in function_calls:
                fc_item = MagicMock()
                fc_item.type = "function_call"
                fc_item.name = fc["name"]
                fc_item.arguments = fc["arguments"]
                fc_item.call_id = fc["call_id"]
                output.append(fc_item)

    resp.output = output
    resp.output_text = text
    resp.usage = usage
    resp.model = "gpt-5-mini"
    return resp


# ============================================================================
# Capabilities and tier mapping
# ============================================================================

def test_openai_capabilities():
    adapter = OpenAIAdapter(api_key="test-key")
    caps = adapter.get_capabilities()

    assert caps.native_tools is True
    assert caps.context_caching is True
    assert caps.vision is True
    assert caps.supports_json_mode is True
    assert caps.supports_system_prompt is True
    assert caps.max_context_window == 1047576
    assert caps.native_grounding is True


def test_openai_model_for_tier():
    adapter = OpenAIAdapter(api_key="test-key")

    # GPT-6 model refresh 2026-10-03 (decisions/model_refresh_2026_10.md): ECO and BALANCED
    # both on gpt-6-luna; PERFORMANCE on Sol (terra has no GPT-6 successor): gpt-6.2-sol since the owner's
    # decision of 2026-12-08 (was gpt-6.1-sol).
    assert adapter.get_model_for_tier(PerformanceTier.ECO) == "gpt-6-luna"
    assert adapter.get_model_for_tier(PerformanceTier.BALANCED) == "gpt-6-luna"
    assert adapter.get_model_for_tier(PerformanceTier.PERFORMANCE) == "gpt-6.2-sol"


def test_openai_model_for_tier_ultra():
    """ULTRA tier maps to gpt-6.3-astra (owner's decision 2026-12-22, from gpt-6-astra, which stays the rollback target).

    ULTRA is the top model of each provider's family.
    See docs/04_solution_strategy/decisions/model_refresh_2026_10.md.
    """
    adapter = OpenAIAdapter(api_key="test-key")
    assert adapter.get_model_for_tier(PerformanceTier.ULTRA) == "gpt-6.3-astra"


def test_openai_unsupported_tier_raises():
    adapter = OpenAIAdapter(api_key="test-key")

    with pytest.raises(ValueError, match="Unsupported tier"):
        adapter.get_model_for_tier("invalid_tier")


def test_openai_supports_caching_is_false():
    adapter = OpenAIAdapter(api_key="test-key")
    assert adapter.supports_caching() is False


# ============================================================================
# _is_reasoning_model — sampling parameter gate
# ============================================================================

def test_is_reasoning_model_gpt5():
    adapter = OpenAIAdapter(api_key="test-key")
    assert adapter._is_reasoning_model("gpt-5") is True


def test_is_reasoning_model_gpt5_mini():
    adapter = OpenAIAdapter(api_key="test-key")
    assert adapter._is_reasoning_model("gpt-5-mini") is True


def test_is_reasoning_model_gpt5_nano():
    adapter = OpenAIAdapter(api_key="test-key")
    assert adapter._is_reasoning_model("gpt-5-nano") is True


def test_is_reasoning_model_o1():
    adapter = OpenAIAdapter(api_key="test-key")
    assert adapter._is_reasoning_model("o1") is True


def test_is_reasoning_model_o3():
    adapter = OpenAIAdapter(api_key="test-key")
    assert adapter._is_reasoning_model("o3-mini") is True


def test_is_reasoning_model_gpt4_is_false():
    adapter = OpenAIAdapter(api_key="test-key")
    assert adapter._is_reasoning_model("gpt-4o") is False


def test_is_reasoning_model_gpt4_turbo_is_false():
    adapter = OpenAIAdapter(api_key="test-key")
    assert adapter._is_reasoning_model("gpt-4-turbo") is False


# ============================================================================
# _convert_tools — Responses API internally-tagged format
# ============================================================================

def test_convert_tools_basic():
    adapter = OpenAIAdapter(api_key="test-key")
    tools = [
        {
            "name": "search_memory",
            "description": "Search personal knowledge base",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        }
    ]

    result = adapter._convert_tools(tools)

    assert len(result) == 1
    assert result[0]["type"] == "function"
    assert result[0]["name"] == "search_memory"
    assert result[0]["description"] == "Search personal knowledge base"
    assert result[0]["parameters"]["properties"]["query"]["type"] == "string"


def test_convert_tools_empty():
    adapter = OpenAIAdapter(api_key="test-key")
    assert adapter._convert_tools([]) == []


def test_convert_tools_no_description():
    adapter = OpenAIAdapter(api_key="test-key")
    tools = [{"name": "foo"}]

    result = adapter._convert_tools(tools)

    assert result[0]["name"] == "foo"
    assert result[0]["description"] == ""


# ============================================================================
# _convert_input — Responses API input items
# ============================================================================

@pytest.mark.asyncio
async def test_convert_input_user_text():
    adapter = OpenAIAdapter(api_key="test-key")
    messages = [Message(role="user", parts=[MessagePart(text="What is 2+2?")])]

    result = await adapter._convert_input(messages)

    assert result[0]["role"] == "user"
    assert result[0]["content"] == "What is 2+2?"


@pytest.mark.asyncio
async def test_convert_input_model_text():
    adapter = OpenAIAdapter(api_key="test-key")
    messages = [Message(role="model", parts=[MessagePart(text="The answer is 4.")])]

    result = await adapter._convert_input(messages)

    assert result[0]["role"] == "assistant"
    assert result[0]["content"] == "The answer is 4."


@pytest.mark.asyncio
async def test_convert_input_model_with_responses_raw_content():
    """Responses API output items are passed through directly."""
    adapter = OpenAIAdapter(api_key="test-key")

    output_items = [
        {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "Hello"}]},
        {"type": "function_call", "call_id": "call_123", "name": "search", "arguments": "{}"},
    ]

    messages = [Message(role="model", parts=[], raw_content=output_items)]
    result = await adapter._convert_input(messages)

    assert len(result) == 2
    assert result[0]["type"] == "message"
    assert result[1]["type"] == "function_call"


@pytest.mark.asyncio
async def test_convert_input_vision_base64():
    """Base64 images are wrapped in input_image format."""
    adapter = OpenAIAdapter(api_key="test-key")
    messages = [Message(
        role="user",
        parts=[MessagePart(file_data={"base64": "abc123", "mime_type": "image/jpeg"})]
    )]

    result = await adapter._convert_input(messages)

    assert result[0]["content"][0]["type"] == "input_image"
    assert "data:image/jpeg;base64,abc123" in result[0]["content"][0]["image_url"]


@pytest.mark.slow
@pytest.mark.asyncio
async def test_convert_input_pdf_upload():
    """PDF files go inline as input_file with a filename and base64 data — no Files API upload
    (USER_DRIVE_INDEXING_RFC §24.2: the uploaded files were never deleted)."""
    import base64

    adapter = OpenAIAdapter(api_key="test-key")
    adapter.client.files.create = AsyncMock()

    messages = [Message(
        role="user",
        parts=[MessagePart(file_data={"path": "/tmp/test.pdf", "mime_type": "application/pdf"})]
    )]

    # Mock open to avoid actual file read
    import builtins
    from unittest.mock import mock_open
    with patch.object(builtins, "open", mock_open(read_data=b"fake pdf")):
        result = await adapter._convert_input(messages)

    assert len(result) == 1
    part = result[0]["content"][0]
    assert part["type"] == "input_file"
    assert part["filename"] == "test.pdf"
    assert part["file_data"] == "data:application/pdf;base64," + base64.b64encode(b"fake pdf").decode()
    assert "file_id" not in part
    adapter.client.files.create.assert_not_called()


@pytest.mark.asyncio
async def test_convert_input_gcs_ref_no_error():
    """file_data with 'ref' key should not raise — it's a GCS reference with no binary."""
    adapter = OpenAIAdapter(api_key="test-key")
    messages = [
        Message(role="user", parts=[
            MessagePart(text='[File: "report.docx" (45KB)]'),
            MessagePart(file_data={"ref": "report.docx", "mime_type": "text/plain", "size_bytes": 45000}),
        ]),
    ]

    result = await adapter._convert_input(messages)

    assert len(result) == 1
    assert result[0]["role"] == "user"


# ============================================================================
# generate_content — Responses API call path (mocked)
# ============================================================================

@pytest.mark.slow
@pytest.mark.asyncio
async def test_cache_boundary_stripped_from_system_instruction():
    """PROMPT_CACHE_BOUNDARY must not reach the OpenAI API."""
    adapter = OpenAIAdapter(api_key="test-key")

    captured_kwargs = {}

    async def mock_create(**kwargs):
        captured_kwargs.update(kwargs)
        return _make_response(text="OK")

    adapter.client.responses.create = mock_create

    static = "You are a helpful assistant."
    dynamic = "Current date: 2026-03-04"
    system = f"{static}\n\n{PROMPT_CACHE_BOUNDARY}\n{dynamic}"

    await adapter.generate_content(
        request=LLMRequest(
            model_name="gpt-5-mini",
            system_instruction=system,
            messages=[Message(role="user", parts=[MessagePart(text="Hi")])],
        )
    )

    sent_instructions = captured_kwargs.get("instructions", "")
    assert PROMPT_CACHE_BOUNDARY not in sent_instructions
    assert static in sent_instructions
    assert dynamic in sent_instructions


# ============================================================================
# GPT-5.6 caching: prompt_cache_key (5.6+) vs prompt_cache_retention (5.4/5.5)
# ============================================================================


@pytest.mark.asyncio
async def test_gpt56_caching_sets_prompt_cache_key_not_retention():
    """GPT-5.6 deprecates prompt_cache_retention → drop it, send prompt_cache_key via extra_body."""
    adapter = OpenAIAdapter(api_key="test-key")
    captured_kwargs = {}

    async def mock_create(**kwargs):
        captured_kwargs.update(kwargs)
        return _make_response(text="OK")

    adapter.client.responses.create = mock_create

    await adapter.generate_content(
        request=LLMRequest(
            model_name="gpt-5.6-luna",
            system_instruction="You are a helpful assistant.",
            messages=[Message(role="user", parts=[MessagePart(text="Hi")])],
            cache_config=PromptCacheConfig(enabled=True),
        )
    )

    assert "prompt_cache_retention" not in captured_kwargs
    key = captured_kwargs.get("extra_body", {}).get("prompt_cache_key")
    assert key and key.startswith("alek-")


@pytest.mark.asyncio
async def test_gpt54_caching_sets_retention_not_prompt_cache_key():
    """Pre-5.6 (gpt-5.4) keeps prompt_cache_retention=24h and sends no prompt_cache_key."""
    adapter = OpenAIAdapter(api_key="test-key")
    captured_kwargs = {}

    async def mock_create(**kwargs):
        captured_kwargs.update(kwargs)
        return _make_response(text="OK")

    adapter.client.responses.create = mock_create

    await adapter.generate_content(
        request=LLMRequest(
            model_name="gpt-5.4-mini",
            system_instruction="You are a helpful assistant.",
            messages=[Message(role="user", parts=[MessagePart(text="Hi")])],
            cache_config=PromptCacheConfig(enabled=True),
        )
    )

    assert captured_kwargs.get("prompt_cache_retention") == "24h"
    assert "prompt_cache_key" not in captured_kwargs.get("extra_body", {})


@pytest.mark.asyncio
async def test_gpt56_prompt_cache_key_from_static_prefix_only():
    """The cache key derives from the STATIC prefix (before the boundary), so it stays stable when
    only the dynamic suffix changes — grouping requests that share the cacheable head."""
    adapter = OpenAIAdapter(api_key="test-key")

    async def run(dynamic):
        captured = {}

        async def mock_create(**kwargs):
            captured.update(kwargs)
            return _make_response(text="OK")

        adapter.client.responses.create = mock_create
        system = f"You are a helpful assistant.\n\n{PROMPT_CACHE_BOUNDARY}\n{dynamic}"
        await adapter.generate_content(
            request=LLMRequest(
                model_name="gpt-5.6-terra",
                system_instruction=system,
                messages=[Message(role="user", parts=[MessagePart(text="Hi")])],
                cache_config=PromptCacheConfig(enabled=True),
            )
        )
        return captured["extra_body"]["prompt_cache_key"]

    assert await run("Current date: 2026-03-04") == await run("Current date: 2026-07-13")


def test_deprecates_retention_helper():
    adapter = OpenAIAdapter(api_key="test-key")
    assert adapter._deprecates_retention("gpt-5.6-luna") is True
    assert adapter._deprecates_retention("gpt-5.6-sol") is True
    assert adapter._deprecates_retention("gpt-5.4-mini") is False
    assert adapter._deprecates_retention("gpt-5.5-pro") is False


def test_prompt_cache_key_stable_and_none_safe():
    assert OpenAIAdapter._prompt_cache_key(None) is None
    assert OpenAIAdapter._prompt_cache_key("") is None
    k1 = OpenAIAdapter._prompt_cache_key("abc")
    assert k1 == OpenAIAdapter._prompt_cache_key("abc")
    assert k1.startswith("alek-")
    assert k1 != OpenAIAdapter._prompt_cache_key("xyz")


@pytest.mark.asyncio
async def test_generate_content_excludes_temperature_for_gpt5():
    """Temperature must not be sent for gpt-5 family."""
    adapter = OpenAIAdapter(api_key="test-key")

    captured_kwargs = {}

    async def mock_create(**kwargs):
        captured_kwargs.update(kwargs)
        return _make_response(text="Hello")

    adapter.client.responses.create = mock_create

    await adapter.generate_content(
        request=LLMRequest(
            model_name="gpt-5-mini",
            system_instruction="You are helpful.",
            messages=[Message(role="user", parts=[MessagePart(text="Hi")])],
        )
    )

    assert "temperature" not in captured_kwargs


@pytest.mark.asyncio
async def test_generate_content_includes_temperature_for_gpt4():
    """No sampling param is sent even for non-gpt-5 models (temperature removed)."""
    adapter = OpenAIAdapter(api_key="test-key")

    captured_kwargs = {}

    async def mock_create(**kwargs):
        captured_kwargs.update(kwargs)
        return _make_response(text="Hello")

    adapter.client.responses.create = mock_create

    await adapter.generate_content(
        request=LLMRequest(
            model_name="gpt-4o",
            system_instruction="You are helpful.",
            messages=[Message(role="user", parts=[MessagePart(text="Hi")])],
        )
    )

    assert "temperature" not in captured_kwargs


# ---------------------------------------------------------------------------
# reasoning.effort minimum-floor gate (gpt-5.5-pro rejects "low")
# ---------------------------------------------------------------------------


async def _capture_reasoning(model_name: str, *, thinking=None, use_grounding=False) -> dict:
    adapter = OpenAIAdapter(api_key="test-key")
    captured_kwargs = {}

    async def mock_create(**kwargs):
        captured_kwargs.update(kwargs)
        return _make_response(text="Hello")

    adapter.client.responses.create = mock_create
    await adapter.generate_content(
        request=LLMRequest(
            model_name=model_name,
            system_instruction="You are helpful.",
            messages=[Message(role="user", parts=[MessagePart(text="Hi")])],
            thinking=thinking,
            use_grounding=use_grounding,
        )
    )
    return captured_kwargs


@pytest.mark.asyncio
async def test_reasoning_low_clamped_to_medium_for_gpt55_pro():
    """gpt-5.5-pro rejects effort='low' (min 'medium') — adapter clamps instead of 400."""
    captured = await _capture_reasoning("gpt-5.5-pro", thinking="low")
    assert captured["reasoning"] == {"effort": "medium"}


@pytest.mark.asyncio
async def test_reasoning_grounding_low_clamped_to_medium_for_gpt55_pro():
    """Grounding-forced 'low' is clamped for gpt-5.5-pro too (both sources gated)."""
    captured = await _capture_reasoning("gpt-5.5-pro", use_grounding=True)
    assert captured["reasoning"] == {"effort": "medium"}


@pytest.mark.asyncio
async def test_reasoning_medium_unchanged_for_gpt55_pro():
    """A supported effort passes through untouched."""
    captured = await _capture_reasoning("gpt-5.5-pro", thinking="medium")
    assert captured["reasoning"] == {"effort": "medium"}


@pytest.mark.asyncio
async def test_reasoning_low_preserved_for_gpt54_mini():
    """Non-pro models still accept 'low' — clamp must not touch them."""
    captured = await _capture_reasoning("gpt-5.4-mini", thinking="low")
    assert captured["reasoning"] == {"effort": "low"}


@pytest.mark.asyncio
async def test_generate_content_json_mode():
    """response_mime_type=application/json activates text.format=json_object."""
    adapter = OpenAIAdapter(api_key="test-key")

    captured_kwargs = {}

    async def mock_create(**kwargs):
        captured_kwargs.update(kwargs)
        return _make_response(text='{"answer": 42}')

    adapter.client.responses.create = mock_create

    await adapter.generate_content(
        request=LLMRequest(
            model_name="gpt-5-mini",
            system_instruction="Return JSON.",
            messages=[Message(role="user", parts=[MessagePart(text="Hi")])],
            response_mime_type="application/json",
        )
    )

    assert captured_kwargs.get("text") == {"format": {"type": "json_object"}}


@pytest.mark.asyncio
async def test_dict_response_schema_uses_json_schema_strict_false():
    """A dict response_schema activates text.format=json_schema (strict=False) carrying the schema
    — json_object sends no schema, so the model drops structure (empty rich_content etc.)."""
    adapter = OpenAIAdapter(api_key="test-key")
    captured = {}

    async def mock_create(**kwargs):
        captured.update(kwargs)
        return _make_response(text='{"answer": "x"}')

    adapter.client.responses.create = mock_create
    schema = {"type": "object", "properties": {"answer": {"type": "string"}}}

    await adapter.generate_content(request=LLMRequest(
        model_name="gpt-5-mini",
        messages=[Message(role="user", parts=[MessagePart(text="Hi")])],
        response_schema=schema,
    ))

    fmt = captured.get("text", {}).get("format", {})
    assert fmt.get("type") == "json_schema"
    assert fmt.get("strict") is False
    assert fmt.get("schema") == schema


@pytest.mark.asyncio
async def test_response_schema_uppercase_types_lowercased():
    """Gemini-style uppercase types (RouterAgent) are lowercased before OpenAI's json_schema,
    which rejects 'STRING'/'OBJECT'."""
    adapter = OpenAIAdapter(api_key="test-key")
    captured = {}

    async def mock_create(**kwargs):
        captured.update(kwargs)
        return _make_response(text='{}')

    adapter.client.responses.create = mock_create
    schema = {"type": "OBJECT", "properties": {
        "flag": {"type": "BOOLEAN"},
        "items": {"type": "ARRAY", "items": {"type": "STRING"}},
    }}

    await adapter.generate_content(request=LLMRequest(
        model_name="gpt-5-mini",
        messages=[Message(role="user", parts=[MessagePart(text="Hi")])],
        response_schema=schema,
    ))

    sent = captured["text"]["format"]["schema"]
    assert sent["type"] == "object"
    assert sent["properties"]["flag"]["type"] == "boolean"
    assert sent["properties"]["items"]["type"] == "array"
    assert sent["properties"]["items"]["items"]["type"] == "string"


@pytest.mark.asyncio
async def test_grounding_wins_over_schema_no_json_mode():
    """use_grounding suppresses text.format (Web Search + JSON mode = 400) while still
    injecting the web_search tool — even when a response_schema is also present."""
    adapter = OpenAIAdapter(api_key="test-key")
    captured = {}

    async def mock_create(**kwargs):
        captured.update(kwargs)
        return _make_response(text="result")

    adapter.client.responses.create = mock_create

    await adapter.generate_content(request=LLMRequest(
        model_name="gpt-5-mini",
        messages=[Message(role="user", parts=[MessagePart(text="news?")])],
        use_grounding=True,
        response_schema={"type": "object", "properties": {"x": {"type": "string"}}},
    ))

    assert captured.get("text") is None
    assert any(t.get("type") == "web_search" for t in captured.get("tools", []))


@pytest.mark.asyncio
async def test_json_schema_does_not_inject_developer_json_message():
    """The 'Respond in JSON.' developer message is only required for json_object, not json_schema."""
    adapter = OpenAIAdapter(api_key="test-key")
    captured = {}

    async def mock_create(**kwargs):
        captured.update(kwargs)
        return _make_response(text='{}')

    adapter.client.responses.create = mock_create

    await adapter.generate_content(request=LLMRequest(
        model_name="gpt-5-mini",
        messages=[Message(role="user", parts=[MessagePart(text="Hi")])],
        response_schema={"type": "object", "properties": {"a": {"type": "string"}}},
    ))

    inputs = captured.get("input", [])
    assert not any(
        i.get("role") == "developer" and "JSON" in str(i.get("content", ""))
        for i in inputs
    )


@pytest.mark.asyncio
async def test_generate_content_returns_tool_calls():
    """Function calls in API response are mapped to domain ToolCall objects."""
    adapter = OpenAIAdapter(api_key="test-key")

    async def mock_create(**kwargs):
        return _make_response(function_calls=[{
            "name": "search_memory",
            "arguments": '{"query": "vacation plans"}',
            "call_id": "call_xyz",
        }])

    adapter.client.responses.create = mock_create

    response = await adapter.generate_content(
        request=LLMRequest(
            model_name="gpt-5-mini",
            system_instruction="Use tools.",
            messages=[Message(role="user", parts=[MessagePart(text="Find my vacation plans")])],
        )
    )

    assert len(response.tool_calls) == 1
    assert response.tool_calls[0].name == "search_memory"
    assert response.tool_calls[0].args == {"query": "vacation plans"}
    assert response.tool_calls[0].thought_signature == "call_xyz"


@pytest.mark.asyncio
async def test_generate_content_uses_max_output_tokens():
    """max_output_tokens must be used in API call."""
    adapter = OpenAIAdapter(api_key="test-key")

    captured_kwargs = {}

    async def mock_create(**kwargs):
        captured_kwargs.update(kwargs)
        return _make_response(text="OK")

    adapter.client.responses.create = mock_create

    await adapter.generate_content(
        request=LLMRequest(
            model_name="gpt-5-mini",
            system_instruction="You are helpful.",
            messages=[Message(role="user", parts=[MessagePart(text="Hi")])],
            max_tokens=1000,
        ),
    )

    assert "max_output_tokens" in captured_kwargs
    assert captured_kwargs["max_output_tokens"] == 1000


@pytest.mark.asyncio
async def test_generate_content_store_true():
    """store=True must always be set (dashboard visibility)."""
    adapter = OpenAIAdapter(api_key="test-key")

    captured_kwargs = {}

    async def mock_create(**kwargs):
        captured_kwargs.update(kwargs)
        return _make_response(text="OK")

    adapter.client.responses.create = mock_create

    await adapter.generate_content(
        request=LLMRequest(
            model_name="gpt-5-mini",
            messages=[Message(role="user", parts=[MessagePart(text="Hi")])],
        )
    )

    assert captured_kwargs.get("store") is True


# ============================================================================
# use_grounding — native web search tool injection
# ============================================================================

@pytest.mark.asyncio
async def test_use_grounding_injects_web_search_tool():
    """use_grounding=True must prepend {"type": "web_search"} to tools."""
    adapter = OpenAIAdapter(api_key="test-key")

    captured_kwargs = {}

    async def mock_create(**kwargs):
        captured_kwargs.update(kwargs)
        return _make_response(text="Search result")

    adapter.client.responses.create = mock_create

    request = LLMRequest(
        model_name="gpt-5-mini",
        messages=[Message(role="user", parts=[MessagePart(text="Latest news?")])],
        use_grounding=True,
    )
    await adapter.generate_content(request=request)

    tools_sent = captured_kwargs.get("tools", [])
    assert any(t.get("type") == "web_search" for t in tools_sent), (
        f"Expected web_search tool in tools, got: {tools_sent}"
    )


@pytest.mark.asyncio
async def test_use_grounding_false_does_not_inject_web_search():
    """use_grounding=False (default) must NOT inject web_search tool."""
    adapter = OpenAIAdapter(api_key="test-key")

    captured_kwargs = {}

    async def mock_create(**kwargs):
        captured_kwargs.update(kwargs)
        return _make_response(text="Answer")

    adapter.client.responses.create = mock_create

    await adapter.generate_content(
        request=LLMRequest(
            model_name="gpt-5-mini",
            messages=[Message(role="user", parts=[MessagePart(text="Hello")])],
        )
    )

    tools_sent = captured_kwargs.get("tools", [])
    assert not any(
        isinstance(t, dict) and t.get("type") == "web_search" for t in tools_sent
    )


# ============================================================================
# _parse_response — annotations extraction
# ============================================================================

def test_parse_response_extracts_url_citations():
    """url_citation annotations from web search are appended as Sources block."""
    adapter = OpenAIAdapter(api_key="test-key")

    ann1 = MagicMock()
    ann1.type = "url_citation"
    ann1.title = "Example Page"
    ann1.url = "https://example.com"

    ann2 = MagicMock()
    ann2.type = "url_citation"
    ann2.title = "Another Page"
    ann2.url = "https://another.com"

    text_block = MagicMock()
    text_block.type = "output_text"
    text_block.text = "Some findings"
    text_block.annotations = [ann1, ann2]

    msg_item = MagicMock()
    msg_item.type = "message"
    msg_item.content = [text_block]

    resp = MagicMock()
    resp.output = [msg_item]
    resp.output_text = "Some findings"
    resp.usage = None
    resp.model = "gpt-5-mini"

    result = adapter._parse_response(resp)

    assert "[Example Page](https://example.com)" in result.text
    assert "[Another Page](https://another.com)" in result.text
    assert "*Sources:*" in result.text


def test_parse_response_deduplicates_citations():
    """Duplicate url_citation annotations are deduplicated."""
    adapter = OpenAIAdapter(api_key="test-key")

    ann1 = MagicMock()
    ann1.type = "url_citation"
    ann1.title = "Same Page"
    ann1.url = "https://same.com"

    ann2 = MagicMock()
    ann2.type = "url_citation"
    ann2.title = "Same Page"
    ann2.url = "https://same.com"

    text_block = MagicMock()
    text_block.type = "output_text"
    text_block.text = "Findings"
    text_block.annotations = [ann1, ann2]

    msg_item = MagicMock()
    msg_item.type = "message"
    msg_item.content = [text_block]

    resp = MagicMock()
    resp.output = [msg_item]
    resp.output_text = "Findings"
    resp.usage = None
    resp.model = "gpt-5-mini"

    result = adapter._parse_response(resp)

    assert result.text.count("https://same.com") == 1


# ============================================================================
# F4.5 Phase 2 — exception translation
# ============================================================================

_OPENAI_REQUEST = LLMRequest(
    model_name="gpt-5-mini",
    system_instruction="test",
    messages=[Message(role="user", parts=[MessagePart(text="hi")])],
)


@pytest.mark.asyncio
async def test_asyncio_timeout_translates_to_LLMTimeoutError():
    """asyncio.TimeoutError from our wait_for wrap → LLMTimeoutError."""
    adapter = OpenAIAdapter(api_key="test-key")
    adapter.client.responses.create = AsyncMock(side_effect=asyncio.TimeoutError())

    request = _OPENAI_REQUEST.model_copy(update={"timeout": 10})
    with pytest.raises(LLMTimeoutError):
        await adapter.generate_content(request=request)


@pytest.mark.asyncio
async def test_sdk_timeout_translates_to_LLMTimeoutError():
    """openai.APITimeoutError (SDK-level, default httpx 300s when
    request.timeout is None) → LLMTimeoutError. Without this branch,
    default-timeout requests would silently bypass the circuit breaker."""
    adapter = OpenAIAdapter(api_key="test-key")
    sdk_exc = openai.APITimeoutError(request=MagicMock())
    adapter.client.responses.create = AsyncMock(side_effect=sdk_exc)

    with pytest.raises(LLMTimeoutError):
        await adapter.generate_content(request=_OPENAI_REQUEST)


@pytest.mark.asyncio
async def test_connection_error_translates_to_LLMNetworkError():
    """openai.APIConnectionError → LLMNetworkError."""
    adapter = OpenAIAdapter(api_key="test-key")
    sdk_exc = openai.APIConnectionError(request=MagicMock())
    adapter.client.responses.create = AsyncMock(side_effect=sdk_exc)

    with pytest.raises(LLMNetworkError):
        await adapter.generate_content(request=_OPENAI_REQUEST)


@pytest.mark.asyncio
async def test_5xx_non_503_translates_to_LLMServerError():
    """openai.APIStatusError(status_code=502) → LLMServerError."""
    adapter = OpenAIAdapter(api_key="test-key")
    sdk_exc = openai.APIStatusError(
        message="Bad gateway",
        response=MagicMock(status_code=502, request=MagicMock()),
        body={"error": {"type": "server_error"}},
    )
    adapter.client.responses.create = AsyncMock(side_effect=sdk_exc)

    with pytest.raises(LLMServerError) as exc_info:
        await adapter.generate_content(request=_OPENAI_REQUEST)
    assert exc_info.value.http_status == 502


@pytest.mark.asyncio
async def test_4xx_non_429_translates_to_LLMClientError():
    """openai.APIStatusError(status_code=400) → LLMClientError (deterministic,
    not a failover trigger; e.g. insufficient_quota / bad request)."""
    adapter = OpenAIAdapter(api_key="test-key")
    sdk_exc = openai.APIStatusError(
        message="Bad request",
        response=MagicMock(status_code=400, request=MagicMock()),
        body={"error": {"type": "invalid_request_error"}},
    )
    adapter.client.responses.create = AsyncMock(side_effect=sdk_exc)

    with pytest.raises(LLMClientError) as exc_info:
        await adapter.generate_content(request=_OPENAI_REQUEST)
    assert exc_info.value.http_status == 400


@pytest.mark.asyncio
async def test_explicit_timeout_forwarded_to_sdk_create():
    """An explicit request.timeout is passed as the per-request `timeout` kwarg to
    responses.create, so it overrides the client's 300s default ceiling and is not
    clamped (long reasoning generations, e.g. DocPlanner ~360s)."""
    adapter = OpenAIAdapter(api_key="test-key")
    captured = {}

    async def _capture(**kwargs):
        captured.update(kwargs)
        return _make_response(text="OK")

    adapter.client.responses.create = AsyncMock(side_effect=_capture)

    request = _OPENAI_REQUEST.model_copy(update={"timeout": 540})
    await adapter.generate_content(request=request)

    assert captured.get("timeout") == 540.0


@pytest.mark.asyncio
async def test_no_timeout_does_not_forward_timeout_kwarg():
    """When request.timeout is None, no per-request timeout kwarg is sent — the
    client's default ceiling applies (preserves prior behaviour for normal calls)."""
    adapter = OpenAIAdapter(api_key="test-key")
    captured = {}

    async def _capture(**kwargs):
        captured.update(kwargs)
        return _make_response(text="OK")

    adapter.client.responses.create = AsyncMock(side_effect=_capture)

    await adapter.generate_content(request=_OPENAI_REQUEST)  # timeout=None

    assert "timeout" not in captured


# ============================================================================
# Usage metadata extraction (cache tokens, etc.)
# ============================================================================

@pytest.mark.asyncio
async def test_usage_metadata_extracts_cache_write_tokens():
    """cache_write_tokens from input_tokens_details must be extracted and priced at 1.25×.

    Per OpenAI Responses API docs: cache_write_tokens lives in input_tokens_details (not output).
    Regression for GPT_5_6_MIGRATION_RFC §3.4: billing.py has cache_write: 1.25 multiplier
    for gpt-5.6-* models but openai_adapter was looking in wrong place (output_tokens_details).
    """
    adapter = OpenAIAdapter(api_key="test-key")

    usage = MagicMock()
    usage.input_tokens = 1000
    usage.output_tokens = 500
    # cache_write_tokens is in input_tokens_details, along with cached_tokens
    usage.input_tokens_details = MagicMock(cached_tokens=100, cache_write_tokens=150)
    usage.output_tokens_details = MagicMock()

    response = _make_response(text="result", usage=usage)

    async def mock_create(**kwargs):
        return response

    adapter.client.responses.create = mock_create

    result = await adapter.generate_content(request=LLMRequest(
        model_name="gpt-5.6-luna",
        messages=[Message(role="user", parts=[MessagePart(text="test")])],
    ))

    # Verify cache tokens are extracted into UsageMetadata
    assert result.usage_metadata.prompt_tokens == 750  # 1000 - 100 cached - 150 written (both inside input_tokens)
    assert result.usage_metadata.completion_tokens == 500
    assert result.usage_metadata.cache_read_tokens == 100
    assert result.usage_metadata.cache_creation_tokens == 150


@pytest.mark.asyncio
async def test_usage_metadata_handles_missing_details():
    """When output_tokens_details or cache_write_tokens is absent, default to 0."""
    adapter = OpenAIAdapter(api_key="test-key")

    # Usage without output_tokens_details
    usage = MagicMock()
    usage.input_tokens = 500
    usage.output_tokens = 200
    usage.input_tokens_details = None
    usage.output_tokens_details = None

    response = _make_response(text="result", usage=usage)

    async def mock_create(**kwargs):
        return response

    adapter.client.responses.create = mock_create

    result = await adapter.generate_content(request=LLMRequest(
        model_name="gpt-5.4-nano",
        messages=[Message(role="user", parts=[MessagePart(text="test")])],
    ))

    assert result.usage_metadata.prompt_tokens == 500
    assert result.usage_metadata.completion_tokens == 200
    assert result.usage_metadata.cache_read_tokens == 0
    assert result.usage_metadata.cache_creation_tokens == 0


# ---------------------------------------------------------------------------
# GPT-6 family (probed live 2026-10-03)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("model", ["gpt-6-luna", "gpt-6-sol", "gpt-6.1-sol", "gpt-6-astra"])
def test_gpt6_is_reasoning_model(model):
    """The whole gpt-6 family 400s on temperature — it must be classed as a reasoning model."""
    assert OpenAIAdapter(api_key="test-key")._is_reasoning_model(model)


@pytest.mark.asyncio
async def test_gpt6_luna_gets_effort_none_when_no_thinking_requested():
    """gpt-6-luna reasons when `reasoning` is omitted — a no-thinking caller must stay off."""
    captured = await _capture_reasoning("gpt-6-luna")
    assert captured["reasoning"] == {"effort": "none"}
    assert "temperature" not in captured


@pytest.mark.asyncio
async def test_gpt6_luna_grounding_still_forces_low():
    """Grounding without thinking keeps the agentic-search floor, not the off-setting."""
    captured = await _capture_reasoning("gpt-6-luna", use_grounding=True)
    assert captured["reasoning"] == {"effort": "low"}


@pytest.mark.asyncio
async def test_models_without_thinking_off_entry_send_no_reasoning():
    """gpt-5.4-nano does not reason by default — no reasoning block is added for it."""
    captured = await _capture_reasoning("gpt-5.4-nano")
    assert "reasoning" not in captured


@pytest.mark.asyncio
async def test_effort_none_is_expressible():
    """'none' used to collapse to 'medium' — the opposite of the intent."""
    captured = await _capture_reasoning("gpt-6-luna", thinking="none")
    assert captured["reasoning"] == {"effort": "none"}


@pytest.mark.asyncio
async def test_effort_none_clamped_to_low_for_gpt61_sol():
    """gpt-6.1-sol rejects 'none' (min 'low')."""
    captured = await _capture_reasoning("gpt-6.1-sol", thinking="none")
    assert captured["reasoning"]["effort"] == "low"


@pytest.mark.asyncio
async def test_effort_none_clamped_to_medium_for_gpt55_pro():
    captured = await _capture_reasoning("gpt-5.5-pro", thinking="none")
    assert captured["reasoning"] == {"effort": "medium"}


@pytest.mark.asyncio
async def test_effort_xhigh_forwarded():
    captured = await _capture_reasoning("gpt-6-sol", thinking="xhigh")
    assert captured["reasoning"]["effort"] == "xhigh"


@pytest.mark.asyncio
@pytest.mark.parametrize("model", ["gpt-6.2-sol", "gpt-6.1-sol", "gpt-6-luna", "gpt-6-astra", "gpt-6.1-terra"])
async def test_openai_gpt6_models_receive_max_as_is(model):
    captured = await _capture_reasoning(model, thinking="max")
    assert captured["reasoning"]["effort"] == "max"


@pytest.mark.asyncio
@pytest.mark.parametrize("model", ["gpt-5.5-pro", "gpt-5.4-nano"])
async def test_openai_model_without_max_is_clamped_to_xhigh(model):
    captured = await _capture_reasoning(model, thinking="max")
    assert captured["reasoning"]["effort"] == "xhigh"


@pytest.mark.asyncio
async def test_unknown_effort_still_falls_back_to_medium():
    captured = await _capture_reasoning("gpt-6-sol", thinking="minimal")
    assert captured["reasoning"]["effort"] == "medium"


@pytest.mark.asyncio
async def test_gpt6_uses_prompt_cache_key_not_retention():
    adapter = OpenAIAdapter(api_key="test-key")
    captured = {}

    async def mock_create(**kwargs):
        captured.update(kwargs)
        return _make_response(text="OK")

    adapter.client.responses.create = mock_create
    await adapter.generate_content(
        request=LLMRequest(
            model_name="gpt-6-sol",
            system_instruction=f"You are helpful.\n\n{PROMPT_CACHE_BOUNDARY}\nnow",
            messages=[Message(role="user", parts=[MessagePart(text="Hi")])],
            cache_config=PromptCacheConfig(enabled=True),
        )
    )
    assert "prompt_cache_retention" not in captured
    assert captured["extra_body"]["prompt_cache_key"].startswith("alek-")


# ---------------------------------------------------------------------------
# OPENAI_TIER_OVERRIDES rollback lever
# ---------------------------------------------------------------------------


def test_tier_overrides_env_remaps_only_named_tiers(monkeypatch):
    monkeypatch.setenv("OPENAI_TIER_OVERRIDES", "balanced=gpt-5.6-luna, ECO=gpt-5.4-nano")
    adapter = OpenAIAdapter(api_key="test-key")
    assert adapter.get_model_for_tier(PerformanceTier.BALANCED) == "gpt-5.6-luna"
    assert adapter.get_model_for_tier(PerformanceTier.ECO) == "gpt-5.4-nano"
    assert adapter.get_model_for_tier(PerformanceTier.ULTRA) == OpenAIAdapter.MODEL_TIERS[PerformanceTier.ULTRA]


def test_tier_overrides_do_not_leak_into_the_class(monkeypatch):
    monkeypatch.setenv("OPENAI_TIER_OVERRIDES", "balanced=some-model")
    OpenAIAdapter(api_key="test-key")
    assert OpenAIAdapter.MODEL_TIERS[PerformanceTier.BALANCED] != "some-model"


def test_malformed_override_pairs_are_skipped(monkeypatch):
    monkeypatch.setenv("OPENAI_TIER_OVERRIDES", "bogus=x,balanced,=y,performance=gpt-5.6-terra")
    adapter = OpenAIAdapter(api_key="test-key")
    assert adapter.get_model_for_tier(PerformanceTier.PERFORMANCE) == "gpt-5.6-terra"
    assert adapter.get_model_for_tier(PerformanceTier.BALANCED) == OpenAIAdapter.MODEL_TIERS[PerformanceTier.BALANCED]


def test_no_override_env_keeps_class_tiers(monkeypatch):
    monkeypatch.delenv("OPENAI_TIER_OVERRIDES", raising=False)
    adapter = OpenAIAdapter(api_key="test-key")
    assert adapter.MODEL_TIERS is OpenAIAdapter.MODEL_TIERS


# ============================================================================
# strict=False on function tools — decisions/delegate_tool_contract_and_strict.md
# ============================================================================

def test_convert_tools_sends_strict_false():
    """Omitted, the Responses API defaults `strict` to True and rewrites the schema (all
    properties required, additionalProperties:false). Under that grammar a key the prompt
    asks for but the schema lacks became a 64k-token whitespace flood (2026-10-07/09)."""
    adapter = OpenAIAdapter(api_key="test-key")

    result = adapter._convert_tools([{"name": "foo"}, {"name": "bar", "parameters": {"type": "object"}}])

    assert [t["strict"] for t in result] == [False, False]


@pytest.mark.asyncio
async def test_generate_content_sends_strict_false_and_schema_untouched():
    """At the SDK boundary: strict=False, and optional context properties stay optional."""
    adapter = OpenAIAdapter(api_key="test-key")
    captured = {}

    async def mock_create(**kwargs):
        captured.update(kwargs)
        return _make_response(text="ok")

    adapter.client.responses.create = mock_create
    params = {
        "type": "object",
        "properties": {
            "intent": {"type": "string"},
            "query": {"type": "string"},
            "context": {"type": "object", "properties": {"language": {"type": "string"},
                                                         "brief": {"type": "string"}}},
        },
        "required": ["intent", "query"],
    }

    await adapter.generate_content(request=LLMRequest(
        model_name="gpt-5-mini",
        messages=[Message(role="user", parts=[MessagePart(text="go")])],
        tools=[{"name": "delegate_to_specialist", "description": "d", "parameters": params}],
    ))

    sent = [t for t in captured["tools"] if t.get("type") == "function"]
    assert len(sent) == 1
    assert sent[0]["strict"] is False
    assert sent[0]["parameters"] == params


# ============================================================================
# finish_reason: a truncated reply must not read as an empty one (2026-10-10)
# ============================================================================

@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status,reason,expected",
    [
        ("completed", None, "stop"),
        ("incomplete", "max_output_tokens", "max_tokens"),
        ("incomplete", "content_filter", "safety"),
        ("incomplete", "something_new", "other"),
        (None, None, None),
    ],
)
async def test_finish_reason_mapped_from_response_status(status, reason, expected):
    from src.domain.llm import FinishReason

    adapter = OpenAIAdapter(api_key="test-key")
    raw = _make_response(text='{"a": "cut')
    raw.status = status
    raw.incomplete_details = MagicMock(reason=reason) if reason else None
    adapter.client.responses.create = AsyncMock(return_value=raw)

    response = await adapter.generate_content(
        request=LLMRequest(
            model_name="gpt-5-mini",
            messages=[Message(role="user", parts=[MessagePart(text="Hi")])],
            max_tokens=500,
        )
    )

    assert response.finish_reason == (FinishReason(expected) if expected else None)


@pytest.mark.asyncio
async def test_usage_metadata_cache_write_is_carved_out_of_prompt_tokens():
    """OpenAI's cache_write_tokens is a SUBSET of input_tokens (live probe 2026-10-13, gpt-6-luna:
    input_tokens=7017, cache_write_tokens=7014, cached_tokens=0). The legs handed to billing must
    not overlap, or calculate_cost bills the written tokens at 1x + 1.25x input."""
    from src.domain.billing import calculate_cost

    adapter = OpenAIAdapter(api_key="test-key")

    usage = MagicMock()
    usage.input_tokens = 7017
    usage.output_tokens = 5
    usage.input_tokens_details = MagicMock(cached_tokens=0, cache_write_tokens=7014)
    usage.output_tokens_details = MagicMock()

    response = _make_response(text="OK", usage=usage)

    async def mock_create(**kwargs):
        return response

    adapter.client.responses.create = mock_create

    result = await adapter.generate_content(request=LLMRequest(
        model_name="gpt-6-astra",
        messages=[Message(role="user", parts=[MessagePart(text="test")])],
    ))

    meta = result.usage_metadata
    assert meta.prompt_tokens == 3  # neither read from nor written to the cache
    assert meta.cache_creation_tokens == 7014
    assert meta.cache_read_tokens == 0
    assert meta.prompt_tokens + meta.cache_read_tokens + meta.cache_creation_tokens == usage.input_tokens
    assert meta.total_tokens == 7022
    # astra input $10/M: 3 at 1x + 7014 at 1.25x, plus 5 output at $50/M
    assert calculate_cost("gpt-6-astra", meta.prompt_tokens, meta.completion_tokens,
                          meta.cache_read_tokens, meta.cache_creation_tokens) == round(
        (3 * 10 + 7014 * 10 * 1.25 + 5 * 50) / 1_000_000, 6)


@pytest.mark.asyncio
async def test_usage_metadata_warns_when_cache_read_and_write_overlap(caplog):
    """cached + cache_write > input_tokens has never been seen in production, but a third-party
    usage object shows it (decisions/openai_cache_write_tokens_location.md). The legs then overlap
    and cost is over-reported; the clamp must not hide that silently."""
    import logging

    adapter = OpenAIAdapter(api_key="test-key")

    usage = MagicMock()
    usage.input_tokens = 4583
    usage.output_tokens = 10
    usage.input_tokens_details = MagicMock(cached_tokens=3945, cache_write_tokens=4580)
    usage.output_tokens_details = MagicMock()

    response = _make_response(text="OK", usage=usage)

    async def mock_create(**kwargs):
        return response

    adapter.client.responses.create = mock_create

    with caplog.at_level(logging.WARNING):
        result = await adapter.generate_content(request=LLMRequest(
            model_name="gpt-6-luna",
            messages=[Message(role="user", parts=[MessagePart(text="test")])],
        ))

    assert result.usage_metadata.prompt_tokens == 0
    assert any("cache legs overlap" in r.getMessage() for r in caplog.records)


# ---------------------------------------------------------------------------
# ULTRA = gpt-6.3-astra (probed live 2026-12-22)
# ---------------------------------------------------------------------------


def test_ultra_tier_is_gpt_6_3_astra_and_the_rollback_lever_restores_gpt_6_astra(monkeypatch):
    monkeypatch.delenv("OPENAI_TIER_OVERRIDES", raising=False)
    assert OpenAIAdapter(api_key="test-key").get_model_for_tier(PerformanceTier.ULTRA) == "gpt-6.3-astra"
    monkeypatch.setenv("OPENAI_TIER_OVERRIDES", "ultra=gpt-6-astra")
    assert OpenAIAdapter(api_key="test-key").get_model_for_tier(PerformanceTier.ULTRA) == "gpt-6-astra"


@pytest.mark.asyncio
async def test_gpt_6_3_astra_is_a_reasoning_model_that_takes_max_and_sends_no_effort_unasked():
    assert OpenAIAdapter(api_key="test-key")._is_reasoning_model("gpt-6.3-astra")
    assert (await _capture_reasoning("gpt-6.3-astra", thinking="max"))["reasoning"]["effort"] == "max"
    unasked = await _capture_reasoning("gpt-6.3-astra")
    assert "reasoning" not in unasked and "temperature" not in unasked


@pytest.mark.asyncio
async def test_gpt_6_3_astra_sends_the_system_prompt_as_the_leading_developer_item_not_instructions():
    captured = await _capture_reasoning("gpt-6.3-astra")
    assert "instructions" not in captured
    first = captured["input"][0]
    assert first["role"] == "developer" and "You are helpful." in json.dumps(first["content"])
    # the model it replaced keeps its payload
    assert "instructions" in await _capture_reasoning("gpt-6-astra")


def test_gpt_6_3_astra_is_priced_at_8_40_with_cache_reads_at_five_percent():
    from src.domain.billing import calculate_cost

    assert calculate_cost("gpt-6.3-astra", 1_000_000, 1_000_000) == 48.0
    assert calculate_cost("gpt-6.3-astra", 0, 0, cache_read_tokens=1_000_000) == pytest.approx(0.40)
