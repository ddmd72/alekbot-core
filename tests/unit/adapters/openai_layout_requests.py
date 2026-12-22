"""The requests the OpenAI layout wire tests send (`test_openai_instructions_layout_wire.py`), shared with the script
that captured the older models' payloads from `main` before the GPT-6.2 layout landed
(`openai_pre_6_2_layout_payloads.json`, next to this file).

Each request is built the same way for every model, so a pair of tests (an older model, the 6.2 model) runs one
`LLMRequest` through the adapter and compares the payloads. The cast is invented (tests/CLAUDE.md, Invented cast).
"""
import copy
from typing import Callable, Dict

from src.domain.llm import (
    PROMPT_CACHE_BOUNDARY,
    USER_TURN_SYSTEM_ANCHOR,
    CacheLifetime,
    LLMRequest,
    Message,
    MessagePart,
    PromptCacheConfig,
)

STATIC = "identity {\n Alex's assistant\n}\nvoice {\n plain\n}\nhumor_engine {\n dry\n}\n"
DYNAMIC = "\nuser_context {\n Alex lives at 12 Oak Street in Springfield\n}"
SYSTEM = STATIC + PROMPT_CACHE_BOUNDARY + DYNAMIC
SYSTEM_UNMARKED = "You classify one email of Alex's. Answer in JSON."
TOOLS = [{"name": "delegate_to_specialist", "description": "Delegate a sub-task.",
          "parameters": {"type": "object", "properties": {"intent": {"type": "string"}}}}]
SCHEMA = {"type": "OBJECT", "properties": {"response": {"type": "STRING"}}}
CACHE = PromptCacheConfig(enabled=True, cache_last_message=True)
LONG = PromptCacheConfig(enabled=True, cache_last_message=True, lifetime=CacheLifetime.LONG)


def _user(text: str) -> Message:
    return Message(role="user", parts=[MessagePart(text=text)])


def _model(text: str) -> Message:
    return Message(role="model", parts=[MessagePart(text=text)])


def smart_turn(model: str) -> LLMRequest:
    """A main-chat Smart turn: a marked system prompt with persona sections, the anchor on the latest user message,
    tools, a response schema, thinking and caching on."""
    return LLMRequest(
        model_name=model, system_instruction=SYSTEM, tools=copy.deepcopy(TOOLS), response_schema=SCHEMA,
        thinking="medium", cache_config=CACHE, messages=[
            _user("[2026-11-02 Mon 09:58 WET] What is on the shed plan?"),
            _model("Three steps."),
            _user(f"{USER_TURN_SYSTEM_ANCHOR}\n\n[2026-11-02 Mon 10:00 WET] And the roof?"),
        ])


def json_mode(model: str) -> LLMRequest:
    """A single-shot agent in JSON mode (mime type only): an unmarked system prompt, no anchor, no caching."""
    return LLMRequest(model_name=model, system_instruction=SYSTEM_UNMARKED, response_mime_type="application/json",
                      messages=[_user("Subject: the shed roof. Body: the felt arrives on Friday.")])


def project_turn(model: str) -> LLMRequest:
    """A project turn: the owner's own words, then the anchor and the turn note as turn-local parts, long caching."""
    return LLMRequest(
        model_name=model, system_instruction=SYSTEM, cache_config=LONG, turn_key="lamp-orbit-fern", messages=[
            _user("[2026-11-02 Mon 09:58 WET] Alex wants a plan for the garden shed"),
            _model("The shed plan has three steps."),
            Message(role="user", parts=[
                MessagePart(text="[2026-11-02 Mon 10:07 WET] Alex wants the roofing felt ordered"),
                MessagePart(text=USER_TURN_SYSTEM_ANCHOR, turn_local=True),
                MessagePart(text="Turn note: the roof is the open item of the garden shed.", turn_local=True),
            ]),
        ])


REQUESTS: Dict[str, Callable[[str], LLMRequest]] = {
    "smart_turn": smart_turn, "json_mode": json_mode, "project_turn": project_turn}

# The older models whose payloads are pinned, and the tier overrides each runs under (the rollback lever puts the 6.1
# Sol back on PERFORMANCE and gpt-6-astra back on ULTRA, where each runs with the reasoning summary it had on `main`).
PINNED_MODELS: Dict[str, str] = {
    "gpt-6-luna": "",
    "gpt-6-astra": "ultra=gpt-6-astra",
    "gpt-6.1-terra": "",
    "gpt-6.1-sol": "performance=gpt-6.1-sol",
    "gpt-5.4-mini": "",
    "gpt-5.5": "",
}
