"""Where the system prompt goes on the wire, per OpenAI model, at the SDK boundary (`client.responses.create`).

GPT-6.2+ places top-level `instructions` after `input`, past every cache breakpoint, billed uncached on every request
(https://developers.openai.com/api/docs/guides/prompt-caching; probed 2026-12-08). On those models
(`OpenAIAdapter._INSTRUCTIONS_AFTER_INPUT_PREFIXES`) the system prompt is the leading `developer` item: its static part
(before PROMPT_CACHE_BOUNDARY) one block with an explicit breakpoint when caching is on, the dynamic part a second block,
and no `instructions`, except a project turn's context (NATIVE_TURN_HISTORY_RFC §4.1), which is the turn's
`instructions`. Every other model keeps today's payload byte for byte: `openai_pre_6_2_layout_payloads.json` was
captured from `main` before this layout landed, from the requests in `openai_layout_requests.py`.

Tests come in pairs built from the same `LLMRequest`: an older model pinned to the capture, the 6.2 model laid out anew.
"""
import copy
import json
import os
from pathlib import Path

import pytest

from src.adapters.openai_adapter import OpenAIAdapter
from src.agents.core.smart_response_agent import SmartResponseAgent
from src.domain.llm import PROMPT_CACHE_BOUNDARY, USER_TURN_SYSTEM_ANCHOR, PromptCacheConfig, build_persona_anchor
from src.domain.turn_event import TURN_EVENT_KEY, TurnEvent
from tests.contracts.adapter_contracts import PROJECT_TURN_OWN_WORDS_ARE_A_CACHE_BREAKPOINT
from tests.support.tool_e2e import smart_message
from tests.unit.adapters.openai_layout_requests import (
    DYNAMIC,
    PINNED_MODELS,
    REQUESTS,
    STATIC,
    SYSTEM,
    SYSTEM_UNMARKED,
    json_mode,
    project_turn,
    smart_turn,
)
from tests.unit.adapters.test_cache_keepalive_wire import _claude
from tests.unit.adapters.test_openai_adapter import _make_response

SOL_6_2 = "gpt-6.2-sol"
BREAKPOINT = {"mode": "explicit"}
PINNED = json.loads((Path(__file__).parent / "openai_pre_6_2_layout_payloads.json").read_text())
ANCHOR_ITEM = {"role": "developer", "content": f"{USER_TURN_SYSTEM_ANCHOR}\n\n{build_persona_anchor(SYSTEM)}"}


async def _send(request, overrides: str = "") -> dict:
    """The kwargs the adapter hands the SDK for `request`, as JSON (the form the capture was written in)."""
    previous = os.environ.get("OPENAI_TIER_OVERRIDES")
    os.environ["OPENAI_TIER_OVERRIDES"] = overrides
    try:
        adapter = OpenAIAdapter(api_key="test-key")
    finally:
        if previous is None:
            del os.environ["OPENAI_TIER_OVERRIDES"]
        else:
            os.environ["OPENAI_TIER_OVERRIDES"] = previous
    captured: dict = {}

    async def create(**kwargs):
        captured.update(copy.deepcopy(kwargs))
        return _make_response(text="OK")

    adapter.client.responses.create = create
    await adapter.generate_content(request=request)
    return json.loads(json.dumps(captured, sort_keys=True, ensure_ascii=False))


def _breakpoints(kw: dict) -> list:
    return [b["text"] for item in kw["input"] if isinstance(item.get("content"), list)
            for b in item["content"] if "prompt_cache_breakpoint" in b]


class TestOlderModelsKeepTodaysPayload:
    @pytest.mark.parametrize("model", sorted(PINNED_MODELS))
    @pytest.mark.parametrize("name", sorted(REQUESTS))
    async def test_the_payload_is_the_one_captured_on_main(self, model, name):
        kw = await _send(REQUESTS[name](model), PINNED_MODELS[model])

        assert json.dumps(kw, sort_keys=True) == json.dumps(PINNED[model][name], sort_keys=True)
        assert "instructions" in kw


class TestSol62SystemPromptLeadsInput:
    async def test_a_smart_turn_moves_the_prompt_into_the_leading_item_and_nothing_else_changes(self):
        old = PINNED["gpt-6.1-sol"]["smart_turn"]
        new = await _send(smart_turn(SOL_6_2))

        assert "instructions" not in new
        assert new["input"][0] == {"role": "developer", "content": [
            {"type": "input_text", "text": STATIC, "prompt_cache_breakpoint": BREAKPOINT},
            {"type": "input_text", "text": DYNAMIC},
        ]}
        assert new["input"][1] == ANCHOR_ITEM
        assert new["input"][1:] == old["input"]
        unchanged = {k: v for k, v in old.items() if k not in ("instructions", "input", "model")}
        assert {k: v for k, v in new.items() if k not in ("input", "model")} == unchanged
        assert new["model"] == SOL_6_2

    async def test_the_next_turn_sends_the_same_static_block_whatever_the_dynamic_part(self):
        turn_1 = await _send(smart_turn(SOL_6_2))
        request = smart_turn(SOL_6_2)
        request.system_instruction = SYSTEM.replace("Springfield", "Lisbon")
        turn_2 = await _send(request)

        assert turn_2["input"][0]["content"][0] == turn_1["input"][0]["content"][0]
        assert turn_2["input"][0]["content"][1] != turn_1["input"][0]["content"][1]
        assert turn_2["extra_body"] == turn_1["extra_body"]   # the prompt_cache_key follows the static part

    async def test_json_mode_without_caching_sends_the_prompt_whole_and_unmarked_before_the_json_item(self):
        kw = await _send(json_mode(SOL_6_2))

        assert "instructions" not in kw
        assert kw["input"][:2] == [
            {"role": "developer", "content": [{"type": "input_text", "text": SYSTEM_UNMARKED}]},
            {"role": "developer", "content": "Respond in JSON."},
        ]
        assert kw["input"][2:] == PINNED["gpt-6.1-sol"]["json_mode"]["input"][1:]
        assert _breakpoints(kw) == []

    @pytest.mark.parametrize("cache_config", [None, PromptCacheConfig(enabled=False)])
    async def test_no_breakpoint_when_the_request_does_not_cache(self, cache_config):
        request = smart_turn(SOL_6_2)
        request.cache_config = cache_config
        kw = await _send(request)

        assert kw["input"][0]["content"] == [{"type": "input_text", "text": STATIC}, {"type": "input_text", "text": DYNAMIC}]
        assert _breakpoints(kw) == []

    async def test_a_project_turn_keeps_its_breakpoints_and_adds_the_static_prompt_as_the_third(self):
        old = PINNED["gpt-6.1-sol"]["project_turn"]
        kw = await _send(project_turn(SOL_6_2))

        own = "[2026-11-02 Mon 10:07 WET] Alex wants the roofing felt ordered"
        assert _breakpoints(kw) == [STATIC, "[2026-11-02 Mon 09:58 WET] Alex wants a plan for the garden shed", own]
        # NATIVE_TURN_HISTORY_RFC §4.1: the turn's context (the anchor and persona, then the turn note) is the turn's
        # `instructions`; `input` holds the system prompt item and the history up to the own words, nothing after them.
        assert kw["input"][0] == {"role": "developer", "content": [
            {"type": "input_text", "text": STATIC, "prompt_cache_breakpoint": BREAKPOINT},
            {"type": "input_text", "text": DYNAMIC},
        ]}
        assert old["input"][0] == ANCHOR_ITEM
        assert old["input"][-1] == {"role": "user", "content": "Turn note: the roof is the open item of the garden shed."}
        assert kw["input"][1:] == old["input"][1:-1]
        assert kw["instructions"] == "\n\n".join([ANCHOR_ITEM["content"], old["input"][-1]["content"]])
        unchanged = {k: v for k, v in old.items() if k not in ("instructions", "input", "model")}
        assert {k: v for k, v in kw.items() if k not in ("instructions", "input", "model")} == unchanged
        PROJECT_TURN_OWN_WORDS_ARE_A_CACHE_BREAKPOINT.validate("openai_turn_context", {**kw, "own_text": own})

    @pytest.mark.parametrize("system, expected", [
        (STATIC + PROMPT_CACHE_BOUNDARY, [STATIC]),
        (PROMPT_CACHE_BOUNDARY + DYNAMIC, [DYNAMIC]),
    ])
    async def test_an_empty_part_of_the_prompt_is_left_out(self, system, expected):
        request = smart_turn(SOL_6_2)
        request.system_instruction = system
        kw = await _send(request)

        assert [b["text"] for b in kw["input"][0]["content"]] == expected
        assert "instructions" not in kw

    async def test_the_6_1_sol_keeps_instructions_while_the_6_2_sol_holds_performance(self):
        kw = await _send(smart_turn("gpt-6.1-sol"))

        assert kw["instructions"]
        assert kw["input"][0] == ANCHOR_ITEM
        assert "summary" not in kw["reasoning"]   # off the PERFORMANCE tier, no reasoning summary


class TestSol62Reasoning:
    @pytest.mark.parametrize("thinking, grounding, expected", [
        ("none", False, {"effort": "low", "summary": "concise"}),     # 400 on "none" (probed 2026-12-08)
        ("high", False, {"effort": "high", "summary": "concise"}),
        (None, True, {"effort": "low", "summary": "concise"}),
        (None, False, None),                                         # omitted: the model reasons at "medium"
    ])
    async def test_effort_floor_and_summary(self, thinking, grounding, expected):
        request = json_mode(SOL_6_2)
        request.thinking = thinking
        request.use_grounding = grounding
        kw = await _send(request)

        assert kw.get("reasoning") == expected


def _with_event(outside: bool):
    """A project turn whose run reports an event, as Smart adds it."""
    request = project_turn(SOL_6_2)
    event = TurnEvent("The call's file follows.", ("Alex: the roof comes first",), outside=outside)
    message = smart_message("", **{TURN_EVENT_KEY: event.to_context()})
    request.messages = SmartResponseAgent._with_turn_event(request.messages, message, "lamp-orbit-fern",
                                                           turn_local=True)
    return request


class TestARunsEventOfOutsideText:
    async def test_it_is_a_user_item_and_never_instructions(self):
        kw = await _send(_with_event(outside=True))

        assert "Alex: the roof comes first" not in kw["instructions"]
        assert "Alex: the roof comes first" in json.dumps(kw["input"][-1])
        assert kw["input"][-1]["role"] == "user"

    async def test_an_event_of_codes_own_text_stays_in_instructions(self):
        kw = await _send(_with_event(outside=False))

        assert "Alex: the roof comes first" in kw["instructions"]

    async def test_claude_gets_the_same_bytes_either_way(self):
        [outside], _ = await _claude(_with_event(outside=True).model_copy(update={"model_name": "claude-opus-5-5"}), [])
        [own], _ = await _claude(_with_event(outside=False).model_copy(update={"model_name": "claude-opus-5-5"}), [])

        assert outside == own and "Alex: the roof comes first" in json.dumps(outside)
