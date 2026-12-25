"""Wire tests: tool arguments that travel as text (decisions/claude_list_arguments_as_text.md).

Claude's adapter declares a named argument as a string, reads it back into the list or object, and writes it as text
when it rebuilds a call; the other adapters send the declaration as it is. Mock boundary: the SDK call
(docs/how_to/ADAPTER_WIRE_TESTING.md).
"""
import copy
import json
import logging
from unittest.mock import MagicMock

import pytest

from src.adapters.claude_adapter import ClaudeAdapter
from src.adapters.gemini_adapter import GeminiAdapter
from src.adapters.grok_adapter import GrokAdapter
from src.adapters.openai_adapter import OpenAIAdapter
from src.ports.llm_port import LLMRequest, Message, MessagePart

_PLAIN = {"name": "search_memory", "description": "Search memories",
          "parameters": {"type": "object", "properties": {"ids": {"type": "array", "items": {"type": "string"}}}}}
_MARKED = {"name": "coaching", "description": "Write records",
           "parameters": {"type": "object", "required": ["step", "records"], "properties": {
               "step": {"type": "string"},
               "records": {"type": "array", "description": "The writes.", "items": {"type": "object"}}}},
           "text_arguments": ["records"]}
_TEXT = '[{"op": "note", "text": "перше слово"}]'
_VALUE = [{"op": "note", "text": "перше слово"}]
_USER = Message(role="user", parts=[MessagePart(text="Привіт")])


def _tool_block(name, args, tc_id="tu_1"):
    block = MagicMock(type="tool_use", input=args, id=tc_id)
    block.name = name
    return block


def _install(adapter, block):
    calls = []
    response = MagicMock(content=[block], stop_reason="tool_use", usage=MagicMock(
        input_tokens=1, output_tokens=1, cache_creation_input_tokens=0, cache_read_input_tokens=0))

    def stream(**kwargs):
        calls.append({"tools": copy.deepcopy(kwargs["tools"]), "messages": list(kwargs["messages"])})
        entered = MagicMock()

        async def final():
            return response

        entered.get_final_message = final

        class Context:
            async def __aenter__(self):
                return entered

            async def __aexit__(self, *_):
                return None

        return Context()

    adapter.client.messages.stream = stream
    return calls


def _request(messages, tools=(_PLAIN, _MARKED)):
    return LLMRequest(model_name="claude-sonnet-5-5", system_instruction="sys", messages=list(messages),
                      tools=list(tools))


async def test_the_marked_argument_is_declared_as_text_and_the_other_tool_is_as_it_was():
    adapter = ClaudeAdapter(api_key="k")
    calls = _install(adapter, _tool_block("coaching", {}))
    marked = copy.deepcopy(_MARKED)
    await adapter.generate_content(_request([_USER], (_PLAIN, marked)))
    plain_sent, marked_sent = calls[0]["tools"]
    assert marked == _MARKED                                     # the caller's declaration is not changed
    assert json.dumps(plain_sent) == json.dumps({
        "name": "search_memory", "description": "Search memories", "input_schema": _PLAIN["parameters"]})
    assert marked_sent == {"name": "coaching", "description": "Write records", "input_schema": {
        "type": "object", "required": ["step", "records"], "properties": {
            "step": {"type": "string"},
            "records": {"type": "string", "description": (
                "The writes.\n\nGiven as text: a JSON array, written out in plain letters, that fits this schema:\n"
                '{"type": "array", "items": {"type": "object"}}')}}}}


async def test_a_call_is_read_into_a_list_and_the_history_sends_the_same_string_back():
    adapter = ClaudeAdapter(api_key="k")
    block = _tool_block("coaching", {"step": "intake", "records": _TEXT})
    calls = _install(adapter, block)
    response = await adapter.generate_content(_request([_USER]))
    [call] = response.tool_calls
    assert call.args == {"step": "intake", "records": _VALUE} and call.thought_signature == "tu_1"
    assert block.input == {"step": "intake", "records": _TEXT}
    history = [_USER,
               Message(role="model", parts=[MessagePart(tool_call=call)], raw_content=response.raw_content),
               Message(role="user", parts=[MessagePart(tool_response={
                   "name": "coaching", "response": "Tool note: ok", "tool_use_id": "tu_1"})])]
    await adapter.generate_content(_request(history))
    assert calls[1]["messages"][1]["content"] == [block]
    assert calls[1]["messages"][1]["content"][0].input["records"] == _TEXT


async def test_a_call_rebuilt_without_the_native_block_is_written_as_text():
    adapter = ClaudeAdapter(api_key="k")
    calls = _install(adapter, _tool_block("coaching", {"step": "intake", "records": _TEXT}))
    response = await adapter.generate_content(_request([_USER]))
    [call] = response.tool_calls
    history = [_USER, Message(role="model", parts=[MessagePart(tool_call=call)]),
               Message(role="user", parts=[MessagePart(tool_response={
                   "name": "coaching", "response": "Tool note: ok", "tool_use_id": "tu_1"})])]
    await adapter.generate_content(_request(history))
    assert calls[1]["messages"][1]["content"] == [
        {"type": "tool_use", "id": "tu_1", "name": "coaching", "input": {"step": "intake", "records": _TEXT}}]
    assert call.args["records"] == _VALUE


@pytest.mark.parametrize("sent", ['[{"op": "note", "text": "друге слово"', ""])
async def test_text_that_does_not_read_stays_a_string_and_the_warning_holds_no_content(sent, caplog):
    adapter = ClaudeAdapter(api_key="k")
    _install(adapter, _tool_block("coaching", {"records": sent}))
    with caplog.at_level(logging.WARNING):
        response = await adapter.generate_content(_request([_USER]))
    assert response.tool_calls[0].args == {"records": sent}
    [warning] = [r.getMessage() for r in caplog.records if "text_argument_unread" in r.getMessage()]
    assert "tool=coaching argument=records position=" in warning and f"length={len(sent)}" in warning
    assert "слово" not in warning


async def test_the_grounded_loop_reads_the_text_too():
    adapter = ClaudeAdapter(api_key="k")
    _install(adapter, _tool_block("coaching", {"records": _TEXT}))
    response_of = adapter.client.messages.stream

    class Stream:
        def __init__(self, **kwargs):
            self.context = response_of(**kwargs)

        async def __aenter__(self):
            inner = await self.context.__aenter__()
            done = await inner.get_final_message()
            done.stop_reason = "end_turn"

            class Events:
                def __aiter__(self):
                    return self

                async def __anext__(self):
                    raise StopAsyncIteration

                async def get_final_message(self):
                    return done

            return Events()

        async def __aexit__(self, *_):
            return None

    adapter.client.messages.stream = Stream
    request = _request([_USER])
    request.use_grounding = True
    response = await adapter.generate_content(request)
    assert response.tool_calls[0].args == {"records": _VALUE}


@pytest.mark.parametrize("adapter_class", [OpenAIAdapter, GrokAdapter])
def test_openai_and_grok_send_a_marked_tool_as_declared(adapter_class):
    [sent] = adapter_class._convert_tools(MagicMock(), [_MARKED])
    assert sent == {"type": "function", "name": "coaching", "description": "Write records",
                    "parameters": _MARKED["parameters"], "strict": False}


def test_gemini_sends_a_marked_tool_as_declared():
    adapter = GeminiAdapter.__new__(GeminiAdapter)
    unmarked = {k: v for k, v in _MARKED.items() if k != "text_arguments"}
    marked_sent = adapter._convert_tools_to_sdk_format([_MARKED])
    assert marked_sent == adapter._convert_tools_to_sdk_format([unmarked])
    assert marked_sent[0].function_declarations[0].parameters.properties["records"].type.value == "ARRAY"
