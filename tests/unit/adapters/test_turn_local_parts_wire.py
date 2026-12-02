"""Turn-local parts of a project turn on the wire (PROJECT_CHANNELS_RFC §5.3), per provider, at the SDK boundary.

A project turn's last user message is the owner's own words followed by turn-local parts (the anchor, the turn note).
The next turn re-sends that message from storage as the own words alone. What must hold on the wire:
- Claude: a breakpoint on the last own-words block; the next turn's previous-user breakpoint lands on the same bytes;
  never more than 4 breakpoints, one TTL; turn-local blocks after the own words.
- OpenAI: the turn-local parts are a separate `user` item after the own words; `prompt_cache_breakpoint` on the own
  words and on the previous user item (the next turn's lookup position); the anchor's developer item and
  `prompt_cache_key` as before.
- Grok and Gemini: the turn-local parts as ordinary trailing parts.
- A request without turn-local parts (the main chat) is laid out exactly as before.

Mock boundaries: `client.messages.stream` (Claude), `client.responses.create` (OpenAI, Grok),
`client.aio.models.generate_content` (Gemini).
"""
import copy

import pytest

from src.adapters.claude_adapter import ClaudeAdapter
from src.adapters.grok_adapter import GrokAdapter
from src.adapters.openai_adapter import OpenAIAdapter
from src.domain.llm import (
    PROMPT_CACHE_BOUNDARY,
    USER_TURN_SYSTEM_ANCHOR,
    CacheLifetime,
    LLMRequest,
    Message,
    MessagePart,
    PromptCacheConfig,
    ToolCall,
    build_persona_anchor,
)
from src.domain.system_fingerprint import wrap_system
from tests.contracts.adapter_contracts import (
    LONG_CACHE_LIFETIME_SHARES_ONE_TTL,
    PROJECT_TURN_OWN_WORDS_ARE_A_CACHE_BREAKPOINT,
)
from tests.unit.adapters.test_claude_adapter import _make_claude_cm, _make_sdk_response
from tests.unit.adapters.test_gemini_adapter_inline_bytes_wire import _adapter as _gemini_adapter
from tests.unit.adapters.test_grok_adapter import _install, _make_response as _grok_response
from tests.unit.adapters.test_openai_adapter import _make_response as _openai_response

KEY = "lamp-orbit-fern"
SYSTEM = ("identity {\n Alex's assistant\n}\nvoice {\n plain\n}\nhumor_engine {\n dry\n}\n"
          + PROMPT_CACHE_BOUNDARY + "\nproject {\n garden shed at 12 Oak Street\n}")
PERSONA = build_persona_anchor(SYSTEM)
FIRST = "[2026-11-02 Mon 09:58 WET] Alex wants a plan for the garden shed at 12 Oak Street in Springfield"
FIRST_ANSWER = "The shed plan has three steps."
OWN_N = "[2026-11-02 Mon 10:00 WET] Alex wants the shed roof fixed before the rain"
ANSWER_N = "Roof first, then the door."
OWN_N1 = "[2026-11-02 Mon 10:07 WET] Alex wants the roofing felt ordered for the shed"
NOTE_N = "Turn note: open items of the garden shed."
NOTE_N1 = "Turn note: the roof is the open item of the garden shed."
LONG = PromptCacheConfig(enabled=True, cache_last_message=True, lifetime=CacheLifetime.LONG)
OPENAI_CACHE = PromptCacheConfig(enabled=True, cache_last_message=True)
BREAKPOINT = {"mode": "explicit"}


def _user(text: str) -> Message:
    return Message(role="user", parts=[MessagePart(text=text)])


def _model(text: str) -> Message:
    return Message(role="model", parts=[MessagePart(text=text)])


def _project_turn(own: str, note: str) -> Message:
    """The last user message as Smart sends it in a project: own words, then the anchor and the note, turn-local."""
    return Message(role="user", parts=[
        MessagePart(text=own),
        MessagePart(text=USER_TURN_SYSTEM_ANCHOR, turn_local=True),
        MessagePart(text=note, turn_local=True),
    ])


def _turn_n() -> list:
    return [_user(FIRST), _model(FIRST_ANSWER), _project_turn(OWN_N, NOTE_N)]


def _turn_n1() -> list:
    """Turn N+1: turn N's user message re-sent from storage as its own words alone."""
    return [_user(FIRST), _model(FIRST_ANSWER), _user(OWN_N), _model(ANSWER_N), _project_turn(OWN_N1, NOTE_N1)]


def _tool_round(call_id: str) -> list:
    return [
        Message(role="model", parts=[MessagePart(tool_call=ToolCall(
            name="delegate_to_specialist", args={"intent": "search_memory", "query": "shed roof"},
            thought_signature=call_id))]),
        Message(role="user", parts=[MessagePart(tool_response={
            "name": "delegate_to_specialist", "response": {"result": "roofing felt, 10 m2"}, "tool_use_id": call_id})]),
    ]


# --- Claude -------------------------------------------------------------------------------------------------------

async def _claude(messages, cache_config=LONG, system=SYSTEM) -> dict:
    adapter = ClaudeAdapter(api_key="test-key")
    captured: dict = {}

    def capturing_stream(**kwargs):
        captured.update(copy.deepcopy(kwargs))
        return _make_claude_cm(_make_sdk_response("OK"))

    adapter.client.messages.stream = capturing_stream
    await adapter.generate_content(request=LLMRequest(
        model_name="claude-sonnet-5-5", system_instruction=system, messages=messages, turn_key=KEY,
        cache_config=cache_config))
    return captured


def _markers(kw: dict) -> list:
    blocks = [b for b in kw.get("system") or [] if isinstance(b, dict)]
    blocks += [b for m in kw["messages"] for b in m["content"] if isinstance(b, dict)]
    return [b["cache_control"] for b in blocks if "cache_control" in b]


def _without_markers(messages: list) -> list:
    return [{**m, "content": [{k: v for k, v in b.items() if k != "cache_control"} for b in m["content"]]}
            for m in messages]


class TestClaude:
    async def test_the_own_words_carry_a_breakpoint_and_the_turn_local_blocks_follow_them(self):
        kw = await _claude(_turn_n())

        last = kw["messages"][-1]["content"]
        assert [b["text"] for b in last] == [
            OWN_N, wrap_system(f"{USER_TURN_SYSTEM_ANCHOR}\n\n{PERSONA}", KEY), NOTE_N]
        assert last[0]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
        assert "cache_control" not in last[1]
        assert last[2]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}   # BP_new, as before
        PROJECT_TURN_OWN_WORDS_ARE_A_CACHE_BREAKPOINT.validate("claude", {**kw, "own_text": OWN_N})
        LONG_CACHE_LIFETIME_SHARES_ONE_TTL.validate("claude", kw)

    async def test_the_next_turns_previous_user_breakpoint_lands_on_the_same_bytes(self):
        turn_n, turn_n1 = await _claude(_turn_n()), await _claude(_turn_n1())

        own_block_n = turn_n["messages"][2]["content"][0]
        assert turn_n1["messages"][2]["content"] == [own_block_n]   # same text, same breakpoint
        # Everything before it is the same bytes (breakpoints are not content).
        assert _without_markers(turn_n1["messages"][:2]) == _without_markers(turn_n["messages"][:2])
        assert turn_n1["system"] == turn_n["system"]
        PROJECT_TURN_OWN_WORDS_ARE_A_CACHE_BREAKPOINT.validate("claude", {**turn_n1, "own_text": OWN_N1})

    @pytest.mark.parametrize("layout", ["first_turn", "with_history", "mid_turn", "second_tool_round"])
    @pytest.mark.parametrize("system", [SYSTEM, "identity {\n a\n}\nvoice {\n b\n}"], ids=["boundary", "whole"])
    async def test_never_more_than_four_breakpoints_and_one_ttl(self, layout, system):
        messages = {
            "first_turn": [_project_turn(OWN_N, NOTE_N)],
            "with_history": _turn_n1(),
            "mid_turn": [*_turn_n1(), *_tool_round("toolu_1")],
            "second_tool_round": [*_turn_n1(), *_tool_round("toolu_1"), *_tool_round("toolu_2")],
        }[layout]
        kw = await _claude(messages, system=system)

        markers = _markers(kw)
        assert len(markers) <= 4
        own = [b for m in kw["messages"] for b in m["content"] if b.get("text") == OWN_N1 or (
            layout == "first_turn" and b.get("text") == OWN_N)]
        assert own and "cache_control" in own[0]
        LONG_CACHE_LIFETIME_SHARES_ONE_TTL.validate("claude", kw)

    async def test_no_breakpoint_on_the_own_words_without_last_message_caching(self):
        kw = await _claude(_turn_n(), cache_config=PromptCacheConfig(enabled=True))

        assert all("cache_control" not in b for m in kw["messages"] for b in m["content"])

    async def test_a_main_chat_request_is_laid_out_as_before(self):
        messages = [_user(FIRST), _model(FIRST_ANSWER), _user(f"{USER_TURN_SYSTEM_ANCHOR}\n\n{OWN_N}")]
        kw = await _claude(messages, cache_config=PromptCacheConfig(enabled=True, cache_last_message=True))

        marker = {"type": "ephemeral"}
        assert kw["messages"] == [
            {"role": "user", "content": [{"type": "text", "text": FIRST, "cache_control": marker}]},
            {"role": "assistant", "content": [{"type": "text", "text": FIRST_ANSWER}]},
            {"role": "user", "content": [{
                "type": "text", "text": wrap_system(f"{USER_TURN_SYSTEM_ANCHOR}\n\n{PERSONA}", KEY) + "\n\n" + OWN_N,
                "cache_control": marker}]},
        ]
        assert len(_markers(kw)) == 3


# --- OpenAI -------------------------------------------------------------------------------------------------------

async def _openai(messages, model="gpt-6.1-sol", cache_config=OPENAI_CACHE) -> dict:
    adapter = OpenAIAdapter(api_key="test-key")
    captured: dict = {}

    async def create(**kwargs):
        captured.update(copy.deepcopy(kwargs))
        return _openai_response(text="OK")

    adapter.client.responses.create = create
    await adapter.generate_content(request=LLMRequest(
        model_name=model, system_instruction=SYSTEM, messages=messages, turn_key=KEY, cache_config=cache_config))
    return captured


def _breakpoints(kw: dict) -> list:
    return [b["text"] for item in kw["input"] if isinstance(item.get("content"), list)
            for b in item["content"] if "prompt_cache_breakpoint" in b]


def _without_breakpoints(items: list) -> list:
    return [{**i, "content": [{k: v for k, v in b.items() if k != "prompt_cache_breakpoint"} for b in i["content"]]}
            if isinstance(i.get("content"), list) else i for i in items]


class TestOpenAI:
    async def test_the_turn_local_parts_are_a_separate_item_after_the_own_words(self):
        kw = await _openai(_turn_n())

        assert kw["input"] == [
            {"role": "developer", "content": f"{USER_TURN_SYSTEM_ANCHOR}\n\n{PERSONA}"},
            {"role": "user", "content": [{"type": "input_text", "text": FIRST, "prompt_cache_breakpoint": BREAKPOINT}]},
            {"role": "assistant", "content": FIRST_ANSWER},
            {"role": "user", "content": [{"type": "input_text", "text": OWN_N, "prompt_cache_breakpoint": BREAKPOINT}]},
            {"role": "user", "content": NOTE_N},
        ]
        PROJECT_TURN_OWN_WORDS_ARE_A_CACHE_BREAKPOINT.validate("openai", {**kw, "own_text": OWN_N})

    async def test_the_next_turn_carries_a_breakpoint_on_the_same_bytes(self):
        turn_n, turn_n1 = await _openai(_turn_n()), await _openai(_turn_n1())

        assert turn_n1["input"][3] == turn_n["input"][3]   # user_N's own words, with its breakpoint
        assert _without_breakpoints(turn_n1["input"][:3]) == _without_breakpoints(turn_n["input"][:3])
        assert _breakpoints(turn_n1) == [OWN_N, OWN_N1]
        assert turn_n1["instructions"] == turn_n["instructions"]
        PROJECT_TURN_OWN_WORDS_ARE_A_CACHE_BREAKPOINT.validate("openai", {**turn_n1, "own_text": OWN_N1})

    async def test_a_turn_whose_only_turn_local_part_is_the_anchor_keeps_the_project_layout(self):
        anchor_only = Message(role="user", parts=[
            MessagePart(text=OWN_N1), MessagePart(text=USER_TURN_SYSTEM_ANCHOR, turn_local=True)])
        kw = await _openai([*_turn_n1()[:-1], anchor_only])

        assert kw["input"][-1] == {"role": "user", "content": [
            {"type": "input_text", "text": OWN_N1, "prompt_cache_breakpoint": BREAKPOINT}]}
        assert _breakpoints(kw) == [OWN_N, OWN_N1]
        assert kw["input"][0] == {"role": "developer", "content": f"{USER_TURN_SYSTEM_ANCHOR}\n\n{PERSONA}"}

    async def test_the_cache_key_and_the_cache_options_are_those_of_the_main_chat(self):
        project = await _openai(_turn_n())
        main = await _openai([_user(FIRST), _model(FIRST_ANSWER), _user(f"{USER_TURN_SYSTEM_ANCHOR}\n\n{OWN_N}")])

        assert project["extra_body"] == main["extra_body"]
        assert "prompt_cache_options" not in project and "prompt_cache_retention" not in project
        assert project["input"][0] == main["input"][0]   # the anchor's developer item

    async def test_mid_turn_the_breakpoints_stay_on_the_own_words_and_the_previous_user_item(self):
        kw = await _openai([*_turn_n1(), *_tool_round("call_1")])

        assert _breakpoints(kw) == [OWN_N, OWN_N1]
        assert [i.get("type") for i in kw["input"][-2:]] == ["function_call", "function_call_output"]

    @pytest.mark.parametrize("model, cache_config", [
        ("gpt-5.5", OPENAI_CACHE),                                 # takes no explicit breakpoint
        ("gpt-6.1-sol", PromptCacheConfig(enabled=False)),          # caching off
        ("gpt-6.1-sol", None),
    ])
    async def test_no_breakpoint_where_the_model_or_the_request_does_not_cache(self, model, cache_config):
        kw = await _openai(_turn_n(), model=model, cache_config=cache_config)

        assert _breakpoints(kw) == []
        assert kw["input"][-2:] == [{"role": "user", "content": [{"type": "input_text", "text": OWN_N}]},
                                    {"role": "user", "content": NOTE_N}]

    async def test_a_main_chat_request_is_laid_out_as_before(self):
        kw = await _openai([_user(FIRST), _model(FIRST_ANSWER), _user(f"{USER_TURN_SYSTEM_ANCHOR}\n\n{OWN_N}")])

        assert kw["input"] == [
            {"role": "developer", "content": f"{USER_TURN_SYSTEM_ANCHOR}\n\n{PERSONA}"},
            {"role": "user", "content": FIRST},
            {"role": "assistant", "content": FIRST_ANSWER},
            {"role": "user", "content": OWN_N},
        ]


# --- Grok and Gemini: ordinary trailing parts -----------------------------------------------------------------------

class TestGrokAndGemini:
    async def test_grok_moves_the_anchor_and_keeps_the_note_as_a_trailing_part(self):
        adapter = GrokAdapter(api_key="test-key")
        captured: dict = {}
        _install(adapter, _grok_response("OK"), captured)
        await adapter.generate_content(request=LLMRequest(
            model_name="grok-4.6", system_instruction=SYSTEM, messages=_turn_n(), turn_key=KEY))

        user_items = [i for i in captured["input"] if i.get("role") == "user"]
        assert user_items[-1]["content"] == [{"type": "input_text", "text": OWN_N},
                                             {"type": "input_text", "text": NOTE_N}]
        assert captured["input"][0] == {"role": "developer", "content": f"{USER_TURN_SYSTEM_ANCHOR}\n\n{PERSONA}"}
        assert "prompt_cache_breakpoint" not in repr(captured)

    async def test_gemini_renders_the_turn_local_parts_in_order(self):
        adapter, captured = _gemini_adapter()
        await adapter.generate_content(request=LLMRequest(
            model_name="gemini-3.8-flash", system_instruction=SYSTEM, messages=_turn_n(), turn_key=KEY))

        last = captured["contents"][-1]
        assert [p.text for p in last.parts] == [OWN_N, wrap_system(USER_TURN_SYSTEM_ANCHOR, KEY), NOTE_N]
