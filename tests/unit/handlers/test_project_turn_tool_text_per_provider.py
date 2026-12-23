"""How often a tool result of a past project turn stands in the next request as each provider receives it
(PROJECT_CHANNELS_RFC §5.2, NATIVE_TURN_HISTORY_RFC §4.3): the turn goes through the real chat handler into the real
store over an in-memory database, its history is read back, and each adapter converts it to its own wire shape.

The harness is the reason for the file: a provider either re-sends the turn as text (its tool activity, then the
answer) or replays the run's native items in place of that text, so only the converted request can be counted."""
import json
from typing import Any, List
from unittest.mock import AsyncMock

import pytest

from src.adapters.claude_adapter import ClaudeAdapter
from src.adapters.gemini_adapter import GeminiAdapter
from src.adapters.grok_adapter import GrokAdapter
from src.adapters.openai_adapter import OpenAIAdapter
from src.domain.email_ref import EMAIL_FILE_CONTEXT_KEY
from src.domain.llm import LLMResponse, Message, MessagePart, NativeItems, ToolCall, build_tool_turn
from src.domain.project_tool_activity import render_tool_activity
from src.domain.project_turn_keys import NATIVE_ITEMS_METADATA_KEY, TOOL_ACTIVITY_METADATA_KEY
from src.domain.skill import SKILL_CONTEXT_KEY
from tests.unit.handlers import test_conversation_handler_project_mode as project_mode
from tests.unit.handlers.test_conversation_handler_project_mode import (
    ANSWER, OWNER, SLUG, Channel, World, _LateChannel, turn_context,
)

NATIVE_MODEL, TEXT_MODEL = "gpt-6.2-sol", "gpt-6.1-sol"
BODY = "Look at the roof first."
SKILL = f'[Skill "shed-check" v2]\n{BODY}'
REPORT = "Felt laid in two layers keeps a shed roof dry."
LABEL = '[Email file: "quote.pdf" (12 KB, application/pdf) ref=email:m1/1]'
LABEL_START = "[Email file: "       # the label's quotes are escaped inside a JSON block
RESULTS = [("use_skill", {"name": "shed-check"}, SKILL),
           ("delegate_to_specialist", {"intent": "search_web", "query": "shed roof"},
            f"Tool note: two specialists.\n\n[Primary specialist: Web Search]\n{REPORT}"),
           ("delegate_to_specialist", {"intent": "get_email_details", "query": "m1"}, f"Email m1:\n{LABEL}")]
CONTEXTS = {SKILL_CONTEXT_KEY: [{"name": "shed-check", "version": 2, "body": BODY}],
            "web_search_context": [{"query": "shed roof", "result": REPORT}],
            EMAIL_FILE_CONTEXT_KEY: [[{"label": LABEL, "ref": "email:m1/1"}]]}


async def _claude(history: List[Message]) -> Any:
    return await ClaudeAdapter(api_key="k")._convert_messages(history)


async def _gemini(history: List[Message]) -> Any:
    return [c.model_dump(mode="json") for c in await GeminiAdapter(api_key="k")._convert_messages(history)]


async def _grok(history: List[Message]) -> Any:
    return GrokAdapter(api_key="k")._convert_input(history)


async def _openai_text(history: List[Message]) -> Any:
    return await OpenAIAdapter(api_key="k")._convert_input(history, model_name=TEXT_MODEL)


async def _openai_native(history: List[Message]) -> Any:
    items = await OpenAIAdapter(api_key="k")._convert_input(history, model_name=NATIVE_MODEL)
    assert any(item.get("type") == "function_call_output" for item in items)       # replayed, not sent as text
    return items


def _run() -> List[Message]:
    calls = [ToolCall(name=name, args=args, thought_signature=f"call_{n}") for n, (name, args, _) in enumerate(RESULTS)]
    return build_tool_turn(LLMResponse(text=None, tool_calls=calls),
                           [(call, result) for call, (_, _, result) in zip(calls, RESULTS)])


def _native_items() -> NativeItems:
    items: List[dict] = []
    for n, (name, args, result) in enumerate(RESULTS):
        items += [{"type": "function_call", "call_id": f"call_{n}", "name": name, "arguments": json.dumps(args)},
                  {"type": "function_call_output", "call_id": f"call_{n}", "output": result}]
    return NativeItems(provider="openai", model=NATIVE_MODEL, items=[
        *items, {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": ANSWER}]}])


@pytest.mark.parametrize("convert, activity, native", [
    (_claude, True, True), (_gemini, True, True), (_grok, True, True), (_openai_text, True, True),
    (_openai_native, True, True),
    (_claude, False, False), (_openai_text, False, False),      # a run whose activity was lost: the answer holds it
])
async def test_each_tool_text_stands_once_in_what_a_provider_receives_of_a_past_project_turn(convert, activity, native):
    world = World()
    await world.bind()
    world.response.metadata.update({TOOL_ACTIVITY_METADATA_KEY: render_tool_activity(_run()) if activity else "",
                                    NATIVE_ITEMS_METADATA_KEY: _native_items() if native else None, **CONTEXTS})
    await world.handler.handle_message(turn_context("check the shed"), Channel())
    history = await world.projects.load_history(f"project:{OWNER}:{SLUG}")

    sent = json.dumps(await convert([*history, Message(role="user", parts=[MessagePart(text="And the door?")])]),
                      ensure_ascii=False, default=str)

    counts = {part: sent.count(part) for part in (BODY, REPORT, LABEL_START, ANSWER)}
    assert counts == dict.fromkeys(counts, 1)


async def test_a_long_turns_late_answer_holds_no_second_copy_either():
    world = World()
    await world.bind()
    world.response.metadata.update({TOOL_ACTIVITY_METADATA_KEY: render_tool_activity(_run()), **CONTEXTS})
    project_mode.TestLongTurnLateAnswer._long_turns(world, world.response)

    await world.handler.handle_message(turn_context("check the shed", turn_id="slack:E1", event_time=100.1),
                                       _LateChannel())

    [turn] = await world.turns()
    assert turn.answer == ANSWER
    assert [turn.prompt_text.count(part) for part in (BODY, REPORT, LABEL)] == [1, 1, 1]


@pytest.mark.parametrize("late", [False, True])
async def test_a_chat_that_keeps_no_activity_stores_every_block_whatever_the_run_returned(late):
    """An ordinary chat stores the answer's text alone, so a block left out of it because of an activity nobody
    stores would be lost."""
    world = World()                                             # the channel is bound to no project
    store = world.factory.get_session_store.return_value
    store.append_messages_batch = AsyncMock()
    world.response.metadata.update({TOOL_ACTIVITY_METADATA_KEY: render_tool_activity(_run()), **CONTEXTS})
    if late:
        project_mode.TestLongTurnLateAnswer._long_turns(world, world.response)
        world.handler._long_turns._sessions = store

    await world.handler.handle_message(turn_context("check the shed", turn_id="slack:E1", event_time=100.1),
                                       _LateChannel() if late else Channel())

    call = store.append_messages_batch.await_args
    [_, model] = call.kwargs["messages"] if "messages" in call.kwargs else call.args[1]
    web, files = (json.dumps({key: CONTEXTS[key]}, ensure_ascii=False, separators=(",", ":"))
                  for key in ("web_search_context", EMAIL_FILE_CONTEXT_KEY))
    assert model.parts[0].full_text == f"{ANSWER}\n\n{web}\n\n{files}\n\n{SKILL}"
