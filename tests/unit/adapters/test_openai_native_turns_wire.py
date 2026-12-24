"""Native turn history on OpenAI GPT-6.2+ at the SDK boundary (`client.responses.create`;
docs/10_rfcs/NATIVE_TURN_HISTORY_RFC.md, docs/how_to/ADAPTER_WIRE_TESTING.md).

What must hold:
- On a model with the per-turn channel (`_INSTRUCTIONS_AFTER_INPUT_PREFIXES`), a project request sends its whole turn
  context in top-level `instructions` and none of it in `input`: the anchor and the persona, the turn-local parts after
  the own words, the turn-local notes of a tool-results message and each result's guidance field (named by its call;
  the `function_call_output` holds the result alone). Outside text (`MessagePart.third_party`) stays a user item.
- Older models ignore the new markers: their payload is the one they sent before.
- `project_layout` lays a project request out as one with or without turn-local parts (the keep-alive, the fold), so
  the three requests of a project lay the shared history out alike.
- A past turn's model message with native items of the request's model is sent as those items verbatim; another model,
  or a model without the channel, gets the text.
- `native_items` is what the run sent (the output items as the SDK sent them, the outputs as converted); turn K+1's
  input is turn K's last input followed by K's final output items, up to K+1's own words.

The SDK answers with real `openai.types.responses` output items. The cast is invented (tests/CLAUDE.md, Invented cast).
"""
import copy
import json
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

import pytest
from openai.types.responses import (
    ResponseFunctionToolCall,
    ResponseOutputMessage,
    ResponseOutputText,
    ResponseReasoningItem,
)

from src.adapters.openai_adapter import OpenAIAdapter
from src.domain.llm import (
    PROMPT_CACHE_BOUNDARY,
    USER_TURN_SYSTEM_ANCHOR,
    CacheLifetime,
    LLMRequest,
    LLMResponse,
    Message,
    MessagePart,
    NativeItems,
    PromptCacheConfig,
    build_persona_anchor,
    build_tool_turn,
)
from tests.unit.adapters.openai_layout_requests import PINNED_MODELS, project_turn
from tests.contracts.adapter_contracts import OPENAI_NATIVE_REPLAY_KEEPS_CALLS_WHOLE
from tests.unit.adapters.test_cache_keepalive_wire import _claude

SOL = "gpt-6.2-sol"
OLD = "gpt-6.1-sol"
KEY = "lamp-orbit-fern"
STATIC = "identity {\n Alex's assistant\n}\nvoice {\n plain\n}\nhumor_engine {\n dry\n}\n"
SYSTEM = STATIC + PROMPT_CACHE_BOUNDARY + "\nproject {\n garden shed at 12 Oak Street\n}"
PERSONA = build_persona_anchor(SYSTEM)
LONG = PromptCacheConfig(enabled=True, cache_last_message=True, lifetime=CacheLifetime.LONG)
BREAKPOINT = {"mode": "explicit"}
TOOLS = [{"name": "lookup_note", "description": "Read the shed's note on one topic.",
          "parameters": {"type": "object", "properties": {"topic": {"type": "string"}}, "required": ["topic"]}}]
FIRST = "[2026-11-02 Mon 09:58 WET] Alex wants a plan for the garden shed"
FIRST_ANSWER = "The shed plan has three steps."
OWN = "[2026-11-02 Mon 10:07 WET] Alex wants the roofing felt ordered"
OWN_NEXT = "[2026-11-02 Mon 10:20 WET] Which supplier is cheaper for the felt?"
NOTE = "Turn note: the roof is the open item of the garden shed."
ASKS = "Awaiting answers: none open."
INBOX = "Inbox: Robin forwarded a quote for roofing felt from the timber yard."
GUIDANCE = "## Behaviour hints for lookup_note budget\nKeep the felt within the shed budget."
WRAP = "Wrap up now: answer with what you have."
MEANWHILE = "Meanwhile Robin wrote: the timber yard closes at five."


def _user(text: str) -> Message:
    return Message(role="user", parts=[MessagePart(text=text)])


def _model(text: str) -> Message:
    return Message(role="model", parts=[MessagePart(text=text)])


def _live(own: str = OWN, *, inbox: bool = False, third_party: bool = True) -> Message:
    """The live user message of a project turn: own words, then this turn's parts, turn-local."""
    parts = [MessagePart(text=own),
             MessagePart(text=USER_TURN_SYSTEM_ANCHOR, turn_local=True),
             MessagePart(text=NOTE, turn_local=True),
             MessagePart(text=ASKS, turn_local=True)]
    if inbox:
        parts.append(MessagePart(text=INBOX, turn_local=True, third_party=third_party))
    return Message(role="user", parts=parts)


def _request(model: str, messages: List[Message], **over: Any) -> LLMRequest:
    fields: Dict[str, Any] = dict(model_name=model, system_instruction=SYSTEM, messages=messages, tools=TOOLS,
                                  thinking="high", cache_config=LONG, turn_key=KEY, project_layout=True)
    fields.update(over)
    return LLMRequest(**fields)


def _reasoning(n: int) -> ResponseReasoningItem:
    return ResponseReasoningItem(id=f"rs_{n}", type="reasoning", summary=[], encrypted_content=f"enc-{n}-" + "x" * 40)


def _call(n: int, topic: str) -> ResponseFunctionToolCall:
    return ResponseFunctionToolCall(id=f"fc_{n}", call_id=f"call_{n}", name="lookup_note", type="function_call",
                                    arguments=json.dumps({"topic": topic}), status="completed")


def _message(n: int, text: str) -> ResponseOutputMessage:
    return ResponseOutputMessage(id=f"msg_{n}", type="message", role="assistant", status="completed",
                                 content=[ResponseOutputText(type="output_text", text=text, annotations=[])])


def _sdk_response(output: list) -> SimpleNamespace:
    text = "".join(c.text for i in output if i.type == "message" for c in i.content)
    return SimpleNamespace(output=output, output_text=text, usage=None, status="completed", model=SOL)


def _adapter(answers: Optional[list] = None) -> tuple:
    """The real adapter with `responses.create` answering `answers` in order; the kwargs it was sent, as JSON in the
    form the SDK puts on the wire (a model in `input` dumped `exclude_unset`, as the SDK's transform does)."""
    adapter = OpenAIAdapter(api_key="test-key")
    sent: List[Dict[str, Any]] = []
    queue = list(answers or [])

    def wire(value: Any) -> Any:
        if hasattr(value, "model_dump"):
            return value.model_dump(mode="json", exclude_unset=True)
        if isinstance(value, dict):
            return {k: wire(v) for k, v in value.items()}
        if isinstance(value, list):
            return [wire(v) for v in value]
        return value

    async def create(**kwargs):
        sent.append(json.loads(json.dumps(wire(copy.deepcopy(kwargs)), sort_keys=True)))
        return queue.pop(0) if queue else _sdk_response([_message(99, "OK")])

    adapter.client.responses.create = create
    return adapter, sent


async def _send(request: LLMRequest) -> Dict[str, Any]:
    adapter, sent = _adapter()
    await adapter.generate_content(request=request)
    return sent[0]


def _texts(item: Dict[str, Any]) -> List[str]:
    content = item.get("content")
    if isinstance(content, str):
        return [content]
    return [b.get("text", "") for b in content or [] if isinstance(b, dict)]


def _all_input_text(kw: Dict[str, Any]) -> str:
    return "\n".join(t for item in kw["input"] for t in _texts(item)) + "\n".join(
        str(item.get("output", "")) for item in kw["input"])


def _breakpoints(kw: Dict[str, Any]) -> List[str]:
    return [b["text"] for item in kw["input"] if isinstance(item.get("content"), list)
            for b in item["content"] if isinstance(b, dict) and "prompt_cache_breakpoint" in b]


def _strip_breakpoints(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [{**i, "content": [{k: v for k, v in b.items() if k != "prompt_cache_breakpoint"} for b in i["content"]]}
            if isinstance(i.get("content"), list) else i for i in items]


def _tool_round(guidance: bool = True, wrap: bool = True, meanwhile: bool = True) -> List[Message]:
    """One finished call of a project run: the model asked for a note; its result (with the pilot's guidance), the
    engine's turn-local wrap-up note and the outside text that arrived meanwhile ride the tool-results message."""
    response = LLMResponse(text="", tool_calls=[], raw_content=[_reasoning(1), _call(1, "budget")])
    response.tool_calls = OpenAIAdapter(api_key="k")._parse_response(_sdk_response(response.raw_content)).tool_calls
    entry = (response.tool_calls[0], "Budget: 400 credits for the roof.", None, GUIDANCE if guidance else None)
    model, results = build_tool_turn(response, [entry])
    parts = list(results.parts)
    if wrap:
        parts.append(MessagePart(text=WRAP, turn_local=True))
    if meanwhile:
        parts.append(MessagePart(text=MEANWHILE, turn_local=True, third_party=True))
    return [model, results.model_copy(update={"parts": parts})]


class TestTurnContextGoesToInstructions:
    async def test_every_turn_local_part_is_in_instructions_and_none_in_input(self):
        kw = await _send(_request(SOL, [_user(FIRST), _model(FIRST_ANSWER), _live()]))

        assert kw["instructions"] == "\n\n".join([USER_TURN_SYSTEM_ANCHOR, PERSONA, NOTE, ASKS])
        assert [i.get("role") for i in kw["input"]] == ["developer", "user", "assistant", "user"]
        assert kw["input"][-1]["content"] == [{"type": "input_text", "text": OWN, "prompt_cache_breakpoint": BREAKPOINT}]
        text = _all_input_text(kw)
        for local in (USER_TURN_SYSTEM_ANCHOR, PERSONA, NOTE, ASKS):
            assert local not in text

    async def test_the_breakpoints_are_the_static_prompt_the_previous_user_and_the_own_words(self):
        kw = await _send(_request(SOL, [_user(FIRST), _model(FIRST_ANSWER), _live()]))

        assert _breakpoints(kw) == [STATIC, FIRST, OWN]

    async def test_outside_text_stays_a_user_item_after_the_own_words(self):
        kw = await _send(_request(SOL, [_user(FIRST), _model(FIRST_ANSWER), _live(inbox=True)]))

        assert INBOX not in kw["instructions"]
        assert kw["input"][-1] == {"role": "user", "content": [{"type": "input_text", "text": INBOX}]}
        assert kw["input"][-2]["content"][-1]["text"] == OWN

    async def test_a_results_guidance_and_the_engines_note_go_to_instructions_and_the_output_holds_the_result(self):
        kw = await _send(_request(SOL, [_user(FIRST), _model(FIRST_ANSWER), _live(), *_tool_round()]))

        [output] = [i for i in kw["input"] if i.get("type") == "function_call_output"]
        assert output == {"type": "function_call_output", "call_id": "call_1",
                          "output": str({"result": "Budget: 400 credits for the roof."})}
        assert kw["instructions"].endswith(
            "\n\n".join([NOTE, ASKS, "The guidance field of the result of call call_1 (lookup_note), written by "
                         "code:\n" + GUIDANCE, WRAP]))
        assert GUIDANCE not in _all_input_text(kw) and WRAP not in _all_input_text(kw)
        assert kw["input"][-1] == {"role": "user", "content": [{"type": "input_text", "text": MEANWHILE}]}

    async def test_a_main_chat_request_on_the_same_model_keeps_its_layout(self):
        request = _request(SOL, [_user(FIRST), _model(FIRST_ANSWER),
                                 _user(f"{USER_TURN_SYSTEM_ANCHOR}\n\n{OWN}")], project_layout=False)
        kw = await _send(request)

        assert "instructions" not in kw
        assert kw["input"][1] == {"role": "developer", "content": f"{USER_TURN_SYSTEM_ANCHOR}\n\n{PERSONA}"}
        assert kw["input"][-1] == {"role": "user", "content": OWN}


class TestOlderModelsIgnoreTheNewMarkers:
    """A pre-6.2 model sends what it sent before the markers existed: the request with the new markers and the same
    request without them give one payload, and the pinned project turn is unchanged with the explicit signal."""

    @staticmethod
    def _unmarked(messages: List[Message]) -> List[Message]:
        out = []
        for m in messages:
            tools = any(p.tool_response for p in m.parts)
            parts = [p.model_copy(update={"third_party": False, "turn_local": p.turn_local and not tools})
                     for p in m.parts]
            out.append(m.model_copy(update={"parts": parts}))
        return out

    @pytest.mark.parametrize("model", sorted(PINNED_MODELS))
    async def test_the_markers_change_no_byte(self, model):
        messages = [_user(FIRST), _model(FIRST_ANSWER), _live(inbox=True), *_tool_round()]
        marked = await _send(_request(model, messages))
        plain = await _send(_request(model, self._unmarked(messages)))

        assert marked == plain
        [output] = [i for i in marked["input"] if i.get("type") == "function_call_output"]
        assert "guidance" in output["output"]

    @pytest.mark.parametrize("model", sorted(PINNED_MODELS))
    async def test_the_pinned_project_turn_is_unchanged_with_the_explicit_signal(self, model):
        from tests.unit.adapters.test_openai_instructions_layout_wire import PINNED, _send as _pinned_send

        request = project_turn(model)
        request.project_layout = True
        kw = await _pinned_send(request, PINNED_MODELS[model])

        assert json.dumps(kw, sort_keys=True) == json.dumps(PINNED[model]["project_turn"], sort_keys=True)


class TestTheProjectSignalLaysOutTheSharedHistoryAlike:
    """Smart's turn, its keep-alive (no turn-local part left) and the fold (a request-local tail) lay the history they
    share out alike: the same user item form and breakpoint positions on everything before the tail."""

    @pytest.mark.parametrize("model", [OLD, SOL])
    async def test_a_keepalive_without_turn_local_parts_is_laid_out_as_the_turn(self, model):
        turn = await _send(_request(model, [_user(FIRST), _model(FIRST_ANSWER), _live()]))
        ping = await _send(_request(model, [_user(FIRST), _model(FIRST_ANSWER), _user(OWN)], prefill_only=True))

        # The leading item: the system prompt on 6.2 (equal); on 6.1 the lifted anchor and persona, which this ping
        # without an anchor sends as the persona alone (`RequestFrame.turn_anchor`, a separate change, aligns it).
        assert (ping["input"][0] == turn["input"][0]) is (model == SOL)
        assert ping["input"][1:] == turn["input"][1:len(ping["input"])]
        assert ping["input"][-1]["content"][-1] == {"type": "input_text", "text": OWN,
                                                    "prompt_cache_breakpoint": BREAKPOINT}
        assert _breakpoints(ping) == _breakpoints(turn)

    @pytest.mark.parametrize("model", [OLD, SOL])
    async def test_a_fold_lays_the_history_out_as_the_turn_up_to_its_tail(self, model):
        turn = await _send(_request(model, [_user(FIRST), _model(FIRST_ANSWER), _live()]))
        final = Message(role="user", parts=[MessagePart(text=f"{USER_TURN_SYSTEM_ANCHOR}\n\nFold the turns above.")],
                        request_local=True)
        fold = await _send(_request(model, [_user(FIRST), _model(FIRST_ANSWER), _user(OWN),
                                            _model("Felt ordered."), final]))

        n = len(turn["input"]) if model == SOL else len(turn["input"]) - 1    # 6.1: the turn-local item is last
        assert fold["input"][:n] == turn["input"][:n]
        assert fold["input"][-1] == {"role": "user", "content": [{"type": "input_text", "text": "Fold the turns above."}]}
        assert _breakpoints(fold) == _breakpoints(turn)

    async def test_without_the_signal_a_request_without_turn_local_parts_is_plain(self):
        kw = await _send(_request(OLD, [_user(FIRST), _model(FIRST_ANSWER), _user(OWN)], project_layout=False))

        assert kw["input"][-1] == {"role": "user", "content": OWN}
        assert _breakpoints(kw) == []


def _native(model: str = SOL) -> NativeItems:
    items = [_reasoning(1).model_dump(mode="json", exclude_unset=True),
             _call(1, "budget").model_dump(mode="json", exclude_unset=True),
             {"type": "function_call_output", "call_id": "call_1", "output": str({"result": "Budget: 400."})},
             _message(2, "Order the felt from the timber yard.").model_dump(mode="json", exclude_unset=True)]
    return NativeItems(provider="openai", model=model, items=items)


def _history_with_native(native: NativeItems) -> List[Message]:
    past = Message(role="model", parts=[MessagePart(text="Tool call: lookup_note(...)\n\nOrder the felt.")],
                   native=native)
    return [_user(OWN), past, _live(OWN_NEXT)]


class TestNativeReplay:
    async def test_the_same_model_gets_the_items_verbatim_in_place_of_the_text(self):
        native = _native()
        kw = await _send(_request(SOL, _history_with_native(native)))

        assert kw["input"][2:6] == native.items
        assert "Order the felt." not in _all_input_text(kw)
        assert kw["input"][1]["content"][-1] == {"type": "input_text", "text": OWN,
                                                 "prompt_cache_breakpoint": BREAKPOINT}

    async def test_the_hints_a_past_turn_keeps_follow_its_items_and_move_none_of_them(self):
        """`domain/turn_hints.py`: the note after the answer is joined to the next words, so the items stay as sent."""
        from src.domain.turn_hints import keyed_hints, turn_hints_message
        native = _native()
        first, past, live = _history_with_native(native)
        [note] = turn_hints_message(keyed_hints("hints of the turn above", "amber-falcon-river")).parts
        kw = await _send(_request(SOL, [first, past, live.model_copy(update={"parts": [note, *live.parts]})]))
        bare = await _send(_request(SOL, _history_with_native(native)))

        assert kw["input"][:6] == bare["input"][:6] and kw["input"][2:6] == native.items
        assert kw["input"][6]["content"][0]["text"] == note.text
        assert [block["text"] for block in kw["input"][6]["content"][1:]] == _texts(bare["input"][6])

    @pytest.mark.parametrize("request_model, native_model", [(OLD, SOL), (SOL, "gpt-6.3-sol"), (SOL, OLD)])
    async def test_another_model_or_a_model_without_the_channel_gets_the_text(self, request_model, native_model):
        kw = await _send(_request(request_model, _history_with_native(_native(native_model))))

        assert not any(i.get("type") in ("reasoning", "function_call_output") for i in kw["input"])
        assert any("Order the felt." in t for i in kw["input"] for t in _texts(i))

    async def test_claude_ignores_the_field_and_sends_the_text(self):
        request = _request("claude-opus-5-5", _history_with_native(_native("claude-opus-5-5")))
        [body], _ = await _claude(request, [])

        assistant = [m for m in body["messages"] if m["role"] == "assistant"]
        assert assistant[0]["content"][0]["text"] == "Tool call: lookup_note(...)\n\nOrder the felt."

    def test_the_field_is_never_dumped(self):
        message = _history_with_native(_native())[1]

        assert "native" not in message.model_dump()


async def _run_turn(adapter, history: List[Message], answers: List[list]) -> tuple:
    """One project turn on `adapter`: the tool loop until the final answer, each tool result guided by the pilot.
    Returns (the run's messages after the own words, the final model message)."""
    messages = list(history)
    run: List[Message] = []
    for _ in answers:
        response = await adapter.generate_content(request=_request(SOL, messages))
        if not response.tool_calls:
            final = Message(role="model", parts=[MessagePart(text=response.text)], raw_content=response.raw_content)
            return run, final
        entries = [(tc, f"Note on {tc.args['topic']}: 400 credits.", None, GUIDANCE) for tc in response.tool_calls]
        added = build_tool_turn(response, entries)
        added[-1] = added[-1].model_copy(update={"parts": [*added[-1].parts, MessagePart(text=WRAP, turn_local=True)]})
        messages += added
        run += added
    raise AssertionError("the turn did not finish")


TURN_ANSWERS = [[_reasoning(1), _call(1, "budget")], [_reasoning(2), _call(2, "timeline")],
                [_reasoning(3), _message(3, "Felt first; the yard has it.")]]


class TestNativeItems:
    async def test_the_items_are_what_the_run_sent_and_survive_a_json_round_trip(self):
        adapter, sent = _adapter([_sdk_response(a) for a in TURN_ANSWERS])
        run, final = await _run_turn(adapter, [_user(FIRST), _model(FIRST_ANSWER), _live()], TURN_ANSWERS)

        items = await adapter.native_items([*run, final], SOL)

        last_input = sent[-1]["input"]
        own_at = max(i for i, it in enumerate(last_input) if it.get("role") == "user")
        assert items[:-2] == last_input[own_at + 1:]          # what the last call sent after the own words
        assert items[-2:] == [i.model_dump(mode="json", exclude_unset=True) for i in TURN_ANSWERS[-1]]
        assert [i["type"] for i in items] == ["reasoning", "function_call", "function_call_output",
                                               "reasoning", "function_call", "function_call_output",
                                               "reasoning", "message"]
        assert all("guidance" not in str(i.get("output", "")) for i in items)
        assert json.loads(json.dumps(items)) == items
        assert NativeItems.model_validate_json(NativeItems(provider="openai", model=SOL, items=items)
                                               .model_dump_json()).items == items

    async def test_a_model_without_the_channel_keeps_no_record(self):
        adapter, _ = _adapter([_sdk_response(a) for a in TURN_ANSWERS])
        run, final = await _run_turn(adapter, [_live()], TURN_ANSWERS)

        assert await adapter.native_items([*run, final], OLD) is None

    async def test_a_run_another_provider_answered_keeps_no_record(self):
        adapter, _ = _adapter([_sdk_response(a) for a in TURN_ANSWERS])
        run, final = await _run_turn(adapter, [_live()], TURN_ANSWERS)
        claude_like = final.model_copy(update={"raw_content": SimpleNamespace(content=[])})

        assert await adapter.native_items([*run, claude_like], SOL) is None

    async def test_a_call_left_without_its_output_keeps_no_record(self):
        adapter, _ = _adapter([_sdk_response(a) for a in TURN_ANSWERS])
        run, final = await _run_turn(adapter, [_live()], TURN_ANSWERS)
        cut = final.model_copy(update={"raw_content": [_reasoning(4), _call(4, "risks")]})

        assert await adapter.native_items([*run, cut], SOL) is None

    async def test_a_tool_result_with_a_file_keeps_no_record(self):
        adapter, _ = _adapter([_sdk_response(a) for a in TURN_ANSWERS])
        run, final = await _run_turn(adapter, [_live()], TURN_ANSWERS)
        with_file = run[1].model_copy(update={"parts": [*run[1].parts, MessagePart(
            file_data={"base64": "aGk=", "mime_type": "image/png"})]})

        assert await adapter.native_items([run[0], with_file, *run[2:], final], SOL) is None


class TestTwoTurnsByteForByte:
    """Turn K+1's input is turn K's last input followed by K's final output items, byte for byte up to K+1's own
    words (breakpoint markers aside, which sit at each request's own positions): the prefix the provider cached."""

    async def test_the_next_turn_resends_the_previous_turn_as_it_was_sent(self):
        adapter, sent = _adapter([_sdk_response(a) for a in TURN_ANSWERS])
        history = [_user(FIRST), _model(FIRST_ANSWER)]
        run, final = await _run_turn(adapter, [*history, _live()], TURN_ANSWERS)
        native = NativeItems(provider="openai", model=SOL, items=await adapter.native_items([*run, final], SOL))
        last_k = sent[-1]

        stored = Message(role="model", parts=[MessagePart(text="the text form")], native=native)
        await adapter.generate_content(request=_request(SOL, [*history, _user(OWN), stored, _live(OWN_NEXT)]))
        next_k = sent[-1]

        expected = _strip_breakpoints(last_k["input"]) + [
            i.model_dump(mode="json", exclude_unset=True) for i in TURN_ANSWERS[-1]]
        assert _strip_breakpoints(next_k["input"][:len(expected)]) == expected
        assert next_k["input"][len(expected)]["content"][-1]["text"] == OWN_NEXT
        assert len(next_k["input"]) == len(expected) + 1
        assert _breakpoints(next_k) == [STATIC, OWN, OWN_NEXT]
        assert next_k["instructions"] == last_k["instructions"].split("\n\n" + "The guidance field")[0]

    async def test_a_prefill_only_request_ending_with_the_native_turn_resends_that_turns_last_call_input(self):
        """The keep-alive after a native turn: its items through the last tool output, which is exactly the input of
        the turn's last call; the answer's own items are left out (a write nothing would read)."""
        adapter, sent = _adapter([_sdk_response(a) for a in TURN_ANSWERS])
        history = [_user(FIRST), _model(FIRST_ANSWER)]
        run, final = await _run_turn(adapter, [*history, _live()], TURN_ANSWERS)
        native = NativeItems(provider="openai", model=SOL, items=await adapter.native_items([*run, final], SOL))
        last_k = sent[-1]
        own_with_anchor = Message(role="user", parts=[MessagePart(text=OWN),
                                                      MessagePart(text=USER_TURN_SYSTEM_ANCHOR, turn_local=True)])
        stored = Message(role="model", parts=[MessagePart(text="the text form")], native=native)

        ping = await _send(_request(SOL, [*history, own_with_anchor, stored], prefill_only=True))

        assert ping["input"] == last_k["input"]
        assert ping["max_output_tokens"] == 16

    @pytest.mark.parametrize("native_model", [OLD, None])
    async def test_a_prefill_only_request_ending_with_a_turn_not_replayed_natively_ends_at_the_own_words(
            self, native_model):
        native = _native(native_model) if native_model else None
        own_with_anchor = Message(role="user", parts=[MessagePart(text=OWN),
                                                      MessagePart(text=USER_TURN_SYSTEM_ANCHOR, turn_local=True)])
        stored = Message(role="model", parts=[MessagePart(text="the text form")], native=native)

        ping = await _send(_request(SOL, [_user(FIRST), _model(FIRST_ANSWER), own_with_anchor, stored],
                                    prefill_only=True))
        plain = await _send(_request(SOL, [_user(FIRST), _model(FIRST_ANSWER), own_with_anchor], prefill_only=True))

        assert ping == plain
        assert ping["input"][-1]["content"][-1]["text"] == OWN


async def _turn_then_replays() -> Dict[str, Dict[str, Any]]:
    """Turn K on the wire (its last call), then the two requests that replay it natively: turn K+1's first call and
    the keep-alive ping after K."""
    adapter, sent = _adapter([_sdk_response(a) for a in TURN_ANSWERS])
    history = [_user(FIRST), _model(FIRST_ANSWER)]
    run, final = await _run_turn(adapter, [*history, _live()], TURN_ANSWERS)
    native = NativeItems(provider="openai", model=SOL, items=await adapter.native_items([*run, final], SOL))
    last_k = sent[-1]
    stored = Message(role="model", parts=[MessagePart(text="the text form")], native=native)
    await adapter.generate_content(request=_request(SOL, [*history, _user(OWN), stored, _live(OWN_NEXT)]))
    own_with_anchor = Message(role="user", parts=[MessagePart(text=OWN),
                                                  MessagePart(text=USER_TURN_SYSTEM_ANCHOR, turn_local=True)])
    ping = await _send(_request(SOL, [*history, own_with_anchor, stored], prefill_only=True))
    return {"last_call": last_k, "next_turn": sent[-1], "ping": ping}


REASONED = {"call_1", "call_2"}   # every call of TURN_ANSWERS came with a reasoning item


class TestNativeReplayKeepsCallsWhole:
    """OPENAI_NATIVE_REPLAY_KEEPS_CALLS_WHOLE on the requests that carry a turn's native items, and on payloads broken
    the two ways it must catch (so a pass is not vacuous)."""

    @pytest.mark.parametrize("which", ["last_call", "next_turn", "ping"])
    async def test_every_replayed_call_keeps_its_reasoning_and_one_output(self, which):
        kw = (await _turn_then_replays())[which]

        OPENAI_NATIVE_REPLAY_KEEPS_CALLS_WHOLE.validate("openai_native", {**kw, "reasoned_calls": REASONED})

    @pytest.mark.parametrize("which", ["next_turn", "ping"])
    async def test_a_dropped_reasoning_item_is_rejected(self, which):
        kw = (await _turn_then_replays())[which]
        broken = [i for i in kw["input"] if i.get("id") != "rs_2"]

        with pytest.raises(AssertionError, match="call_2 came with reasoning"):
            OPENAI_NATIVE_REPLAY_KEEPS_CALLS_WHOLE.validate(
                "openai_native", {**kw, "input": broken, "reasoned_calls": REASONED})
        OPENAI_NATIVE_REPLAY_KEEPS_CALLS_WHOLE.validate(           # a call that came without reasoning needs none
            "openai_native", {**kw, "input": broken, "reasoned_calls": REASONED - {"call_2"}})

    @pytest.mark.parametrize("which, damage", [
        ("next_turn", "missing"), ("ping", "missing"), ("next_turn", "duplicated"), ("ping", "duplicated"),
        ("next_turn", "moved after the answer"),
    ])
    async def test_a_call_without_exactly_one_output_in_place_is_rejected(self, which, damage):
        kw = (await _turn_then_replays())[which]
        items = kw["input"]
        out = next(i for i, it in enumerate(items) if it.get("call_id") == "call_1"
                   and it.get("type") == "function_call_output")
        if damage == "missing":
            broken = items[:out] + items[out + 1:]
        elif damage == "duplicated":
            broken = items[:out + 1] + [items[out]] + items[out + 1:]
        else:   # after the turn's answer, just before the next own words: past two later model outputs
            rest = items[:out] + items[out + 1:]
            broken = rest[:-1] + [items[out]] + rest[-1:]

        with pytest.raises(AssertionError, match="call_1 has"):
            OPENAI_NATIVE_REPLAY_KEEPS_CALLS_WHOLE.validate(
                "openai_native", {**kw, "input": broken, "reasoned_calls": REASONED})

    def test_a_payload_without_any_call_is_not_a_pass(self):
        with pytest.raises(AssertionError, match="nothing to check"):
            OPENAI_NATIVE_REPLAY_KEEPS_CALLS_WHOLE.validate(
                "openai_native", {"input": [{"role": "user", "content": OWN}], "reasoned_calls": set()})
