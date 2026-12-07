"""Cards delivered within one project run stay in front of the model until the run ends, on every provider's wire
(owner requirement 2026-12-07; the cards are the playbook entries code places: run-start bodies as a turn-local part of
the owner's message, in-run bodies as a note on each tool-results message). The THIRD request of a run, after two sync
delegate batches, must carry the run-start body, then note 1, then note 2, each exactly once and in that order.

Mock boundaries as in `test_turn_local_parts_wire.py`: `client.messages.stream` (Claude), `client.responses.create`
(OpenAI, Grok), `client.aio.models.generate_content` (Gemini)."""
import copy
from typing import Any, List

from src.adapters.grok_adapter import GrokAdapter
from src.domain.llm import LLMRequest, Message, MessagePart, ToolCall
from tests.unit.adapters.test_gemini_adapter_inline_bytes_wire import _adapter as _gemini_adapter
from tests.unit.adapters.test_grok_adapter import _install, _make_response as _grok_response
from tests.unit.adapters.test_turn_local_parts_wire import (
    FIRST, FIRST_ANSWER, KEY, OWN_N, SYSTEM, _claude, _model, _openai, _user,
)

BODY0 = "<roofing-felt-check>Check the felt order against the 10 m2 roof.</roofing-felt-check>"
NOTE1 = "<price-reading>A specialist price is read against the budget.</price-reading>"
NOTE2 = "<delivery-reading>A delivery date is read against June.</delivery-reading>"
CARDS = [BODY0, NOTE1, NOTE2]


def _round(call_id: str, query: str, note: str) -> List[Message]:
    """One sync delegate batch: the model's call, then the results message with the note as its last text part."""
    return [
        Message(role="model", parts=[MessagePart(tool_call=ToolCall(
            name="delegate_to_specialist", args={"intent": "search_web", "query": query},
            thought_signature=call_id))]),
        Message(role="user", parts=[
            MessagePart(tool_response={"name": "delegate_to_specialist", "response": {"result": f"result of {query}"},
                                       "tool_use_id": call_id}),
            MessagePart(text=note),
        ]),
    ]


def _third_request() -> List[Message]:
    run_start = Message(role="user", parts=[MessagePart(text=OWN_N), MessagePart(text=BODY0, turn_local=True)])
    return [_user(FIRST), _model(FIRST_ANSWER), run_start,
            *_round("call_1", "felt price", NOTE1), *_round("call_2", "felt delivery", NOTE2)]


def _flatten(text: str) -> str:
    return text


def _assert_cards_once_in_order(wire_text: str) -> None:
    positions = [wire_text.index(c) for c in CARDS]
    assert positions == sorted(positions)
    assert [wire_text.count(c) for c in CARDS] == [1, 1, 1]


async def test_claude_third_request_carries_the_run_start_body_and_both_notes_once_in_order():
    kw = await _claude(_third_request())
    texts = [b["text"] for m in kw["messages"] for b in m["content"] if b.get("type") == "text"]
    _assert_cards_once_in_order("\n".join(texts))
    own = next(m for m in kw["messages"] if m["role"] == "user" and any(b.get("text") == OWN_N for b in m["content"]))
    assert [b["text"] for b in own["content"] if b.get("type") == "text"] == [OWN_N, BODY0]   # body stays in its place
    results = [m for m in kw["messages"] if any(b.get("type") == "tool_result" for b in m["content"])]
    assert [[b["text"] for b in m["content"] if b.get("type") == "text"] for m in results] == [[NOTE1], [NOTE2]]


async def test_openai_third_request_carries_the_run_start_body_and_both_notes_once_in_order():
    kw = await _openai(_third_request())
    items = kw["input"]
    flat = "\n".join(str(i.get("content") or i.get("output") or "") for i in items)
    _assert_cards_once_in_order(flat)
    order = [next(n for n, i in enumerate(items) if c in str(i)) for c in CARDS]
    assert order == sorted(order) and len(set(order)) == 3


async def test_grok_third_request_carries_the_run_start_body_and_both_notes_once_in_order():
    adapter = GrokAdapter(api_key="test-key")
    captured: dict = {}
    _install(adapter, _grok_response("OK"), captured)
    await adapter.generate_content(request=LLMRequest(
        model_name="grok-4.6", system_instruction=SYSTEM, messages=_third_request(), turn_key=KEY))
    items = captured["input"]
    _assert_cards_once_in_order("\n".join(repr(i) for i in items))
    order = [next(n for n, i in enumerate(items) if c in repr(i)) for c in CARDS]
    assert order == sorted(order) and len(set(order)) == 3


async def test_gemini_third_request_carries_the_run_start_body_and_both_notes_once_in_order():
    adapter, captured = _gemini_adapter()
    await adapter.generate_content(request=LLMRequest(
        model_name="gemini-3.8-flash", system_instruction=SYSTEM, messages=_third_request(), turn_key=KEY))
    texts: List[Any] = [p.text for c in captured["contents"] for p in c.parts if getattr(p, "text", None)]
    _assert_cards_once_in_order("\n".join(texts))
