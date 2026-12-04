"""Native sessions on the wire (NATIVE_PROJECT_HISTORY_RFC §3.1-§3.3, slice S2), Claude and OpenAI, at the SDK boundary.

A native request is the session's head and stored items, sent as stored, then the call's new domain messages encoded
once. What must hold on the wire:
- the head is what an ordinary request of the same inputs sends (system, tools, thinking, format), without markers;
- a request rebuilt from the session after a JSON round trip (as a store keeps it) is byte-equal to the live one;
- request B of one session starts with request A's items and A's canonical output (markers aside), and `system` and
  `tools` are byte-equal;
- breakpoints come from the adapter only (Claude: the static system block and the last block of the last two user
  messages, one TTL of 1h; OpenAI: the last text block of the last two user items and of a trailing
  `function_call_output`); no returned or stored item carries one, and the stored dicts are never mutated;
- OpenAI: `store=false`, the encrypted reasoning included, a `function_call_output` always in list form;
- Claude: no same-provider model fallback on a native request.

Mock boundaries: `client.messages.stream` (Claude), `client.responses.create` (OpenAI). The SDK answers are real SDK
objects (`anthropic.types.Message`, `openai.types.responses.Response`), so the canonical dicts are the SDK's own dumps.
"""
import copy
import json
from typing import Any, Dict, List
from unittest.mock import AsyncMock, MagicMock

import anthropic
import pytest
from anthropic.types import Message as ClaudeMessage
from openai.types.responses import Response

from src.adapters.claude_adapter import CLAUDE_NATIVE_CODEC, ClaudeAdapter
from src.adapters.openai_adapter import OPENAI_NATIVE_CODEC, OpenAIAdapter
from src.domain.exceptions import LLMServerError
from src.domain.llm import (
    PROMPT_CACHE_BOUNDARY,
    CacheLifetime,
    LLMRequest,
    Message,
    MessagePart,
    PromptCacheConfig,
    ToolCall,
    tool_results_message,
)
from src.domain.native_session import NativeSession

SYSTEM = ("identity {\n Alex's project assistant\n}\nvoice {\n plain\n}\n"
          "project {\n a dry garden shed, standing and locking by June\n}"
          + PROMPT_CACHE_BOUNDARY + "\nsession key block")
TOOLS = [{"name": "read_project_file", "description": "Read one file of the project.",
          "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}]
SCHEMA = {"type": "object", "properties": {"reply": {"type": "string"}}, "required": ["reply"]}
OWNER_1 = "Is the roofing felt (10 m²) ordered for the garden shed?"
OWNER_2 = "Good. Fix the roof before the rain, then the door."
PLAN = "plan.md: roof first (felt 10 m² ordered), then the door; standing and locking by June."
PNG = "iVBORw0KGgo="
CLAUDE_MODEL = "claude-opus-5-5"
OPENAI_MODEL = "gpt-6.1-sol"


def _user(*texts: str, request_local: bool = False) -> Message:
    return Message(role="user", parts=[MessagePart(text=t) for t in texts], request_local=request_local)


def _results(call_id: str, text: str = PLAN, file_data: Any = None) -> Message:
    entry = (ToolCall(name="read_project_file", args={"path": "plan.md"}, thought_signature=call_id), text)
    return tool_results_message([entry + ((file_data,) if file_data else ())])


def _markers(value: Any) -> List[Any]:
    """Every cache marker anywhere in `value` (Claude `cache_control`, OpenAI `prompt_cache_breakpoint`)."""
    found: List[Any] = []
    if isinstance(value, dict):
        for key, inner in value.items():
            if key in ("cache_control", "prompt_cache_breakpoint"):
                found.append(inner)
            else:
                found.extend(_markers(inner))
    elif isinstance(value, list):
        for inner in value:
            found.extend(_markers(inner))
    return found


def _strip(value: Any) -> Any:
    """`value` without its cache markers: the bytes a store keeps."""
    if isinstance(value, dict):
        return {k: _strip(v) for k, v in value.items() if k not in ("cache_control", "prompt_cache_breakpoint")}
    if isinstance(value, list):
        return [_strip(v) for v in value]
    return value


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _roundtrip(session: NativeSession) -> NativeSession:
    """The session as a store gives it back: through a JSON string."""
    return NativeSession.model_validate_json(session.model_dump_json())


# ---------------------------------------------------------------------------------------------------------------------
# Claude
# ---------------------------------------------------------------------------------------------------------------------

def _claude_answer(content: List[Dict[str, Any]], stop: str = "tool_use") -> ClaudeMessage:
    return ClaudeMessage.model_validate({
        "id": "msg_shed", "type": "message", "role": "assistant", "model": CLAUDE_MODEL, "stop_reason": stop,
        "stop_sequence": None, "content": content,
        "usage": {"input_tokens": 4, "output_tokens": 60, "cache_creation_input_tokens": 0,
                  "cache_read_input_tokens": 0},
    })


THINK_AND_CALL = [
    {"type": "thinking", "thinking": "The plan holds the felt order; read it first.", "signature": "sig-shed-1"},
    {"type": "tool_use", "id": "toolu_shed_1", "name": "read_project_file", "input": {"path": "plan.md"}},
]
DELIVER = [
    {"type": "thinking", "thinking": "The plan says it is ordered.", "signature": "sig-shed-2"},
    {"type": "tool_use", "id": "toolu_shed_2", "name": "deliver_response",
     "input": {"response": "{\"reply\": \"Yes, the felt is ordered.\"}"}},
]


class _ClaudeSdk:
    """`client.messages.stream` replaced: records every call's kwargs and serves the scripted answers in order."""

    def __init__(self, adapter: ClaudeAdapter, answers: List[Any]):
        self.calls: List[Dict[str, Any]] = []
        self._answers = list(answers)
        adapter.client.messages.stream = self._stream

    def _stream(self, **kwargs: Any) -> Any:
        self.calls.append(copy.deepcopy(kwargs))
        answer = self._answers.pop(0)
        stream = AsyncMock()
        if isinstance(answer, Exception):
            stream.get_final_message = AsyncMock(side_effect=answer)
        else:
            stream.get_final_message = AsyncMock(return_value=answer)
        cm = MagicMock()
        cm.__aenter__ = AsyncMock(return_value=stream)
        cm.__aexit__ = AsyncMock(return_value=None)
        return cm


def _claude_head_request(**kw: Any) -> LLMRequest:
    kw.setdefault("tools", TOOLS)
    kw.setdefault("response_schema", SCHEMA)
    kw.setdefault("messages", [])
    return LLMRequest(model_name=CLAUDE_MODEL, system_instruction=SYSTEM, thinking="medium", **kw)


def _claude_canonical(content: List[Dict[str, Any]]) -> Dict[str, Any]:
    """The assistant message of an answer as the SDK dumps it (field order is the SDK's)."""
    return {"role": "assistant",
            "content": [b.model_dump(mode="json", exclude_none=True) for b in _claude_answer(content).content]}


def _native(session: NativeSession, *messages: Message, model: str = CLAUDE_MODEL, **kw: Any) -> LLMRequest:
    return LLMRequest(model_name=model, messages=list(messages), native_session=session, **kw)


@pytest.mark.asyncio
async def test_claude_head_is_the_ordinary_request_without_markers():
    adapter = ClaudeAdapter(api_key="test-key")
    sdk = _ClaudeSdk(adapter, [_claude_answer(DELIVER)])
    ordinary = _claude_head_request(messages=[_user(OWNER_1)], cache_config=PromptCacheConfig(
        enabled=True, cache_last_message=True, lifetime=CacheLifetime.LONG))
    await adapter.generate_content(ordinary)
    sent = sdk.calls[0]

    session = adapter.open_native_session(_claude_head_request())

    assert session.codec == CLAUDE_NATIVE_CODEC == adapter.get_capabilities().native_codec
    assert session.items == []
    params = session.head["params"]
    assert params["system"] == _strip(sent["system"])
    assert params["tools"] == sent["tools"]
    assert params["tools"][-1]["name"] == "deliver_response"
    assert params["thinking"] == sent["thinking"] and params["output_config"] == sent["output_config"]
    assert _markers(session.head) == []


@pytest.mark.asyncio
async def test_claude_native_request_rebuilt_from_stored_items_is_byte_equal_and_extends_the_previous_one():
    adapter = ClaudeAdapter(api_key="test-key")
    sdk = _ClaudeSdk(adapter, [_claude_answer(THINK_AND_CALL), _claude_answer(DELIVER, "tool_use"),
                               _claude_answer(DELIVER, "tool_use")])
    session = adapter.open_native_session(_claude_head_request())

    answer_a = await adapter.generate_content(_native(session, _user(OWNER_1, "Turn note: 14:01.")))
    session_a = session.extended(answer_a.native_items)
    stored_before = copy.deepcopy(session_a.items)
    await adapter.generate_content(_native(session_a, _results("toolu_shed_1")))
    await adapter.generate_content(_native(_roundtrip(session_a), _results("toolu_shed_1")))
    request_a, live_b, rebuilt_b = sdk.calls

    # Rebuilt from the stored (JSON round-tripped) session: the same bytes as the live request.
    for key in ("system", "tools", "messages", "thinking", "output_config", "model", "max_tokens", "extra_headers"):
        assert _dumps(rebuilt_b[key]) == _dumps(live_b[key]), key
    # B starts with A's items and A's whole output, thinking with its signature included (markers aside).
    output_a = _claude_canonical(THINK_AND_CALL)
    prefix = len(request_a["messages"]) + 1
    assert _dumps(_strip(live_b["messages"][:prefix])) == _dumps(_strip(request_a["messages"]) + [output_a])
    assert _dumps(live_b["system"]) == _dumps(request_a["system"])
    assert _dumps(live_b["tools"]) == _dumps(request_a["tools"])
    # The call's items: its new message as sent and its output; never a marker; the stored dicts untouched.
    assert answer_a.native_items == [_strip(request_a["messages"][-1]), output_a]
    assert _markers(answer_a.native_items) == []
    assert session_a.items == stored_before
    assert live_b["messages"][-1] == {"role": "user", "content": [{
        "type": "tool_result", "tool_use_id": "toolu_shed_1", "content": str({"result": PLAN}),
        "cache_control": {"type": "ephemeral", "ttl": "1h"}}]}


@pytest.mark.asyncio
async def test_claude_breakpoints_are_the_adapters_rolling_pair_and_skip_a_request_local_message():
    adapter = ClaudeAdapter(api_key="test-key")
    sdk = _ClaudeSdk(adapter, [_claude_answer(DELIVER, "end_turn")] * 2)
    session = adapter.open_native_session(_claude_head_request())
    stored = session.extended([
        {"role": "user", "content": [{"type": "text", "text": OWNER_1}]},
        {"role": "assistant", "content": THINK_AND_CALL},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_shed_1", "content": PLAN}]},
        {"role": "assistant", "content": DELIVER},
    ])

    await adapter.generate_content(_native(stored, _user(OWNER_2)))
    await adapter.generate_content(_native(stored, _user("Fold the session.", request_local=True)))
    turn, fold = sdk.calls

    one_hour = {"type": "ephemeral", "ttl": "1h"}
    for request, marked in ((turn, [2, 4]), (fold, [0, 2])):
        assert request["system"][0]["cache_control"] == one_hour
        assert "cache_control" not in request["system"][1]
        positions = [i for i, m in enumerate(request["messages"]) if _markers(m)]
        assert positions == marked
        assert all(request["messages"][i]["content"][-1]["cache_control"] == one_hour for i in marked)
        assert len(_markers(request)) == 3
    assert _markers(stored.items) == []


@pytest.mark.asyncio
async def test_claude_native_request_has_no_model_fallback():
    adapter = ClaudeAdapter(api_key="test-key")
    overloaded = anthropic.APIStatusError("overloaded_error", response=MagicMock(status_code=529), body=None)
    sdk = _ClaudeSdk(adapter, [overloaded])
    session = adapter.open_native_session(_claude_head_request())

    with pytest.raises(LLMServerError):
        await adapter.generate_content(_native(session, _user(OWNER_1)))
    assert [call["model"] for call in sdk.calls] == [CLAUDE_MODEL]


@pytest.mark.asyncio
async def test_claude_native_file_from_a_tool_nests_in_its_tool_result():
    adapter = ClaudeAdapter(api_key="test-key")
    sdk = _ClaudeSdk(adapter, [_claude_answer(DELIVER)])
    session = adapter.open_native_session(_claude_head_request()).extended([
        {"role": "user", "content": [{"type": "text", "text": OWNER_1}]},
        {"role": "assistant", "content": THINK_AND_CALL},
    ])

    answer = await adapter.generate_content(_native(
        session, _results("toolu_shed_1", "plan.png opened", {"base64": PNG, "mime_type": "image/png"})))

    assert answer.native_items[0] == {"role": "user", "content": [{
        "type": "tool_result", "tool_use_id": "toolu_shed_1", "content": [
            {"type": "text", "text": str({"result": "plan.png opened"})},
            {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": PNG}},
        ]}]}
    assert sdk.calls[0]["messages"][-1]["content"][-1]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}


# ---------------------------------------------------------------------------------------------------------------------
# OpenAI
# ---------------------------------------------------------------------------------------------------------------------

REASON_AND_CALL = [
    {"type": "reasoning", "id": "rs_shed_1", "summary": [], "encrypted_content": "enc-shed-1"},
    {"type": "function_call", "id": "fc_shed_1", "call_id": "call_shed_1", "name": "read_project_file",
     "arguments": "{\"path\": \"plan.md\"}", "status": "completed"},
]
ANSWER = [
    {"type": "reasoning", "id": "rs_shed_2", "summary": [], "encrypted_content": "enc-shed-2"},
    {"type": "message", "id": "msg_shed_2", "role": "assistant", "status": "completed",
     "content": [{"type": "output_text", "text": "{\"reply\": \"Yes, the felt is ordered.\"}", "annotations": []}]},
]


def _openai_answer(output: List[Dict[str, Any]]) -> Response:
    return Response.model_validate({
        "id": "resp_shed", "object": "response", "created_at": 1, "model": OPENAI_MODEL, "status": "completed",
        "parallel_tool_calls": True, "tool_choice": "auto", "tools": [], "output": output,
        "usage": {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15,
                  "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0},
                  "output_tokens_details": {"reasoning_tokens": 3}},
    })


class _OpenAISdk:
    """`client.responses.create` replaced: records every call's kwargs and serves the scripted answers in order."""

    def __init__(self, adapter: OpenAIAdapter, answers: List[Response]):
        self.calls: List[Dict[str, Any]] = []
        self._answers = list(answers)

        async def create(**kwargs: Any) -> Response:
            self.calls.append(copy.deepcopy(kwargs))
            return self._answers.pop(0)

        adapter.client = MagicMock()
        adapter.client.responses.create = create


def _openai_head_request(**kw: Any) -> LLMRequest:
    kw.setdefault("tools", TOOLS)
    kw.setdefault("response_schema", SCHEMA)
    kw.setdefault("messages", [])
    return LLMRequest(model_name=OPENAI_MODEL, system_instruction=SYSTEM, thinking="medium", **kw)


def _openai_canonical(output: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The output items of an answer as the SDK dumps them (field order is the SDK's)."""
    return [item.model_dump(mode="json", exclude_none=True) for item in _openai_answer(output).output]


@pytest.mark.asyncio
async def test_openai_head_is_the_ordinary_request_without_markers():
    adapter = OpenAIAdapter(api_key="test-key")
    sdk = _OpenAISdk(adapter, [_openai_answer(ANSWER)])
    await adapter.generate_content(_openai_head_request(messages=[_user(OWNER_1)],
                                                        cache_config=PromptCacheConfig(enabled=True)))
    sent = sdk.calls[0]

    session = adapter.open_native_session(_openai_head_request())

    assert session.codec == OPENAI_NATIVE_CODEC == adapter.get_capabilities().native_codec
    params = session.head["params"]
    for key in ("instructions", "tools", "tool_choice", "reasoning", "text", "extra_body"):
        assert params[key] == sent[key], key
    assert session.head["lead"] == [item for item in sent["input"] if item.get("role") == "developer"]
    assert _markers(session.head) == []


@pytest.mark.asyncio
async def test_openai_native_request_rebuilt_from_stored_items_is_byte_equal_and_extends_the_previous_one():
    adapter = OpenAIAdapter(api_key="test-key")
    sdk = _OpenAISdk(adapter, [_openai_answer(REASON_AND_CALL), _openai_answer(ANSWER), _openai_answer(ANSWER)])
    session = adapter.open_native_session(_openai_head_request())

    answer_a = await adapter.generate_content(_native(session, _user(OWNER_1, "Turn note: 14:01."),
                                                      model=OPENAI_MODEL))
    session_a = session.extended(answer_a.native_items)
    stored_before = copy.deepcopy(session_a.items)
    await adapter.generate_content(_native(session_a, _results("call_shed_1"), model=OPENAI_MODEL))
    await adapter.generate_content(_native(_roundtrip(session_a), _results("call_shed_1"), model=OPENAI_MODEL))
    request_a, live_b, rebuilt_b = sdk.calls

    for key in ("input", "instructions", "tools", "tool_choice", "reasoning", "text", "extra_body", "store",
                "include", "model"):
        assert _dumps(rebuilt_b[key]) == _dumps(live_b[key]), key
    # Every native request: nothing stored server-side, the reasoning carried in the items themselves.
    assert [(c["store"], c["include"]) for c in sdk.calls] == [(False, ["reasoning.encrypted_content"])] * 3
    # B starts with A's input and A's whole output, the reasoning items with their encrypted content (markers aside).
    output_a = _openai_canonical(REASON_AND_CALL)
    prefix = len(request_a["input"]) + len(output_a)
    assert _dumps(_strip(live_b["input"][:prefix])) == _dumps(_strip(request_a["input"]) + output_a)
    assert _dumps(live_b["tools"]) == _dumps(request_a["tools"])
    assert live_b["instructions"] == request_a["instructions"]
    # The call's items: its new user item as sent (list content) and its output; never a marker; stored untouched.
    assert answer_a.native_items == [_strip(request_a["input"][-1]), *output_a]
    assert _markers(answer_a.native_items) == []
    assert session_a.items == stored_before
    # The tool result: list form, a breakpoint on its text block (the request ends in it).
    assert live_b["input"][-1] == {"type": "function_call_output", "call_id": "call_shed_1", "output": [
        {"type": "input_text", "text": str({"result": PLAN}), "prompt_cache_breakpoint": {"mode": "explicit"}}]}


@pytest.mark.asyncio
async def test_openai_breakpoints_are_the_last_two_user_items_and_a_trailing_tool_result():
    adapter = OpenAIAdapter(api_key="test-key")
    sdk = _OpenAISdk(adapter, [_openai_answer(ANSWER)] * 3)
    session = adapter.open_native_session(_openai_head_request())
    first_user = {"role": "user", "content": [{"type": "input_text", "text": OWNER_1}]}
    stored = session.extended([first_user, *REASON_AND_CALL])

    await adapter.generate_content(_native(stored, _results("call_shed_1"), model=OPENAI_MODEL))
    after_answer = stored.extended([{"type": "function_call_output", "call_id": "call_shed_1",
                                     "output": [{"type": "input_text", "text": PLAN}]}, *ANSWER])
    await adapter.generate_content(_native(after_answer, _user(OWNER_2), model=OPENAI_MODEL))
    await adapter.generate_content(_native(after_answer, _user("Fold the session.", request_local=True),
                                           model=OPENAI_MODEL))
    in_loop, next_turn, fold = sdk.calls

    def marked(request: Dict[str, Any]) -> List[int]:
        return [i for i, item in enumerate(request["input"]) if _markers(item)]

    lead = len(session.head["lead"])
    assert marked(in_loop) == [lead + 0, lead + 3]          # the user item and the trailing tool result
    assert marked(next_turn) == [lead + 0, lead + 6]        # the last two user items
    assert marked(fold) == [lead + 0]                       # the request-local item is never marked
    assert _markers(stored.items) == [] and _markers(after_answer.items) == []


@pytest.mark.asyncio
async def test_openai_native_tool_result_with_a_file_is_one_list_form_output():
    adapter = OpenAIAdapter(api_key="test-key")
    sdk = _OpenAISdk(adapter, [_openai_answer(ANSWER)])
    session = adapter.open_native_session(_openai_head_request()).extended([
        {"role": "user", "content": [{"type": "input_text", "text": OWNER_1}]}, *REASON_AND_CALL])

    answer = await adapter.generate_content(_native(
        session, _results("call_shed_1", "plan.png opened", {"base64": PNG, "mime_type": "image/png"}),
        model=OPENAI_MODEL))

    assert answer.native_items[0] == {"type": "function_call_output", "call_id": "call_shed_1", "output": [
        {"type": "input_text", "text": str({"result": "plan.png opened"})},
        {"type": "input_image", "image_url": f"data:image/png;base64,{PNG}", "detail": "auto"},
    ]}
    assert sdk.calls[0]["input"][-1]["output"][0]["prompt_cache_breakpoint"] == {"mode": "explicit"}


# ---------------------------------------------------------------------------------------------------------------------
# Both codecs: what a native request refuses
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["claude", "openai"])
async def test_native_request_refuses_another_codec_another_model_and_an_id_less_tool_result(provider):
    if provider == "claude":
        adapter, model, other = ClaudeAdapter(api_key="test-key"), CLAUDE_MODEL, "claude-sonnet-5-5"
        session = adapter.open_native_session(_claude_head_request())
        _ClaudeSdk(adapter, [])
    else:
        adapter, model, other = OpenAIAdapter(api_key="test-key"), OPENAI_MODEL, "gpt-6-luna"
        session = adapter.open_native_session(_openai_head_request())
        _OpenAISdk(adapter, [])
    foreign = session.model_copy(update={"codec": "gemini.contents/1"})
    id_less = Message(role="user", parts=[MessagePart(tool_response={"name": "read_project_file",
                                                                     "response": {"result": PLAN}})])

    with pytest.raises(ValueError, match="cannot send"):
        await adapter.generate_content(_native(foreign, _user(OWNER_1), model=model))
    with pytest.raises(ValueError, match="head's model"):
        await adapter.generate_content(_native(session, _user(OWNER_1), model=other))
    with pytest.raises(ValueError, match="no tool_use_id|no call id"):
        await adapter.generate_content(_native(session, id_less, model=model))
    with pytest.raises(ValueError, match="no grounding"):
        adapter.open_native_session(LLMRequest(model_name=model, messages=[], use_grounding=True))
