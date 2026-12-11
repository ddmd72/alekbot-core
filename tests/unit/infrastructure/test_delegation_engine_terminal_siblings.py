"""
Terminal-tool turns that also carry real work.

The engine terminates on `terminal_tool` (Smart passes "deliver_response"). That
branch used to return BEFORE dispatching the turn's other tool calls, which was
harmless only while no adapter declared the terminal tool as a real function.

GrokAdapter does declare it — constrained JSON and function calling compete on
xAI, so the schema becomes the parameters of a synthesized `deliver_response`
(see `GrokAdapter._build_request` / `TERMINAL_TOOL_NAME`). The model can then
legitimately commit to work and answer in one batch, and on 2026-08-17 the
morning briefing did exactly that: `create_html_page` next to
`deliver_response`. The page was never enqueued.

These tests pin the contract: a co-emitted call is dispatched, its metadata
lands in the result, and the terminal answer is still what comes back.
"""

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.domain.agent import AgentResponse, DeliveryItem
from src.domain.llm import LLMRequest, LLMResponse, Message, MessagePart, ToolCall
from src.infrastructure.agent_coordinator import AgentCoordinator
from src.infrastructure.delegation_engine import DelegationEngine

TERMINAL = "deliver_response"


def _terminal_call(text: str = "here is your answer") -> ToolCall:
    return ToolCall(name=TERMINAL, args={"full_response": text})


def _delegation_call(intent: str, query: str = "do the thing") -> ToolCall:
    return ToolCall(
        name="delegate_to_specialist",
        args={"intent": intent, "query": query},
    )


def _base_request() -> LLMRequest:
    return LLMRequest(
        model_name="grok-4.6",
        messages=[Message(role="user", parts=[MessagePart(text="brief me")])],
    )


@pytest.fixture
def coordinator():
    coord = MagicMock(spec=AgentCoordinator)
    coord.handle_delegation = AsyncMock(
        return_value=AgentResponse.success(
            task_id="t1", agent_id="html_page_generator_agent", result="queued",
        )
    )
    return coord


async def _run(coordinator, tool_calls):
    """Drive one turn that returns `tool_calls`, then assert we never loop again."""
    engine = DelegationEngine(coordinator=coordinator)
    call_llm = AsyncMock(return_value=LLMResponse(text="", tool_calls=tool_calls))
    result = await engine.execute(
        call_llm=call_llm,
        base_request=_base_request(),
        context={"user_id": "u1"},
        max_turns=5,
        terminal_tool=TERMINAL,
        calling_agent_id="smart_u1",
    )
    # The terminal tool ends the loop — exactly one LLM turn, never a second.
    assert call_llm.await_count == 1
    return result


class TestTerminalToolWithSiblings:
    async def test_co_emitted_delegation_is_dispatched(self, coordinator):
        """The regression: create_html_page beside deliver_response must reach the queue."""
        result = await _run(
            coordinator,
            [_delegation_call("create_html_page", "render the briefing"), _terminal_call()],
        )

        coordinator.handle_delegation.assert_awaited_once()
        kwargs = coordinator.handle_delegation.await_args.kwargs
        assert kwargs["intent"] == "create_html_page"
        assert kwargs["query"] == "render the briefing"
        assert kwargs["calling_agent_id"] == "smart_u1"
        # ...and the terminal answer is still what the caller gets back.
        assert result.terminal_tool_args == {"full_response": "here is your answer"}

    async def test_sibling_order_does_not_matter(self, coordinator):
        """Terminal call first in the batch must not shadow the work after it."""
        result = await _run(
            coordinator,
            [_terminal_call(), _delegation_call("create_html_page")],
        )

        coordinator.handle_delegation.assert_awaited_once()
        assert coordinator.handle_delegation.await_args.kwargs["intent"] == "create_html_page"
        assert result.terminal_tool_args["full_response"] == "here is your answer"

    async def test_multiple_siblings_all_dispatched(self, coordinator):
        await _run(
            coordinator,
            [
                _delegation_call("create_html_page"),
                _delegation_call("save_to_memory"),
                _terminal_call(),
            ],
        )

        assert coordinator.handle_delegation.await_count == 2
        dispatched = {
            c.kwargs["intent"] for c in coordinator.handle_delegation.await_args_list
        }
        assert dispatched == {"create_html_page", "save_to_memory"}

    async def test_terminal_alone_dispatches_nothing(self, coordinator):
        """The normal Grok path: no work co-emitted, no delegation attempted."""
        result = await _run(coordinator, [_terminal_call()])

        coordinator.handle_delegation.assert_not_awaited()
        assert result.terminal_tool_args == {"full_response": "here is your answer"}

    async def test_duplicate_terminal_call_is_not_dispatched(self, coordinator):
        """A second deliver_response is not work — dispatching it would be an empty intent."""
        result = await _run(coordinator, [_terminal_call("first"), _terminal_call("second")])

        coordinator.handle_delegation.assert_not_awaited()
        assert result.terminal_tool_args == {"full_response": "first"}


class TestSiblingMetadataReachesResult:
    async def test_delivery_items_and_history_context_are_kept(self, coordinator):
        item = DeliveryItem(type="html_gcs_link", data={"link_text": "Ранковий вісник"})
        coordinator.handle_delegation = AsyncMock(
            return_value=AgentResponse.success(
                task_id="t1",
                agent_id="html_page_generator_agent",
                result="queued",
                delivery_items=[item],
                history_context={"web_search_context": "sources"},
                metadata={"structured_data": {"page": 1}},
            )
        )

        result = await _run(
            coordinator, [_delegation_call("create_html_page"), _terminal_call()],
        )

        assert result.delivery_items == [item]
        assert result.history_contexts == {"web_search_context": ["sources"]}
        assert result.structured_data == {"page": 1}


class TestSiblingFailureIsContained:
    async def test_failing_sibling_still_returns_the_answer(self, coordinator):
        """A dropped page is a bug; a swallowed answer would be a worse one."""
        coordinator.handle_delegation = AsyncMock(side_effect=RuntimeError("queue down"))

        result = await _run(
            coordinator, [_delegation_call("create_html_page"), _terminal_call()],
        )

        coordinator.handle_delegation.assert_awaited_once()
        assert result.terminal_tool_args == {"full_response": "here is your answer"}
        assert result.failed is False


# --- the repair round: a refused sibling holds the reply back once (repair_refused_siblings) --------------------------

RECORD = "learner_record"


def _record_call(word: str) -> ToolCall:
    return ToolCall(name=RECORD, args={"kind": "word", "op": "add", "word": word}, thought_signature=f"id-{word}")


class _Records:
    """A local record tool: a word already held is refused, any other is written; every call is kept."""

    def __init__(self, held=("das Haus",)):
        self.held = set(held)
        self.calls = []

    async def __call__(self, tool_call: ToolCall):
        from src.infrastructure.delegation_engine import ToolResult
        word = tool_call.args["word"]
        self.calls.append(word)
        if word in self.held:
            return ToolResult(name=tool_call.name, result_str=f"Tool note: nothing was written: {word} is held.",
                              failed=True)
        self.held.add(word)
        return ToolResult(name=tool_call.name, result_str=f"Tool note: added {word}.")


async def _run_repair(responses, records, repair=True):
    engine = DelegationEngine(coordinator=MagicMock(spec=AgentCoordinator))
    call_llm = AsyncMock(side_effect=list(responses))
    result = await engine.execute(
        call_llm=call_llm, base_request=_base_request(), context={"user_id": "u1"}, max_turns=5,
        terminal_tool=TERMINAL, calling_agent_id="smart_u1", local_tools={RECORD: records},
        repair_refused_siblings=repair,
    )
    return result, call_llm


def _tool_responses(message: Message):
    return [(p.tool_response["name"], p.tool_response["response"]["result"]) for p in message.parts if p.tool_response]


class TestTheRepairRound:
    async def test_a_refused_sibling_holds_the_reply_back_for_one_round_with_every_result_answered(self):
        records = _Records()
        first = LLMResponse(text="", tool_calls=[_record_call("die Tür"), _record_call("das Haus"),
                                                 _terminal_call("first reply")])
        second = LLMResponse(text="", tool_calls=[_terminal_call("fixed reply")])

        result, call_llm = await _run_repair([first, second], records)

        assert call_llm.await_count == 2 and result.terminal_tool_args == {"full_response": "fixed reply"}
        # The second call read the whole round as a normal tool turn: every call answered, the reply held back.
        seen = call_llm.await_args_list[1].args[0].messages
        assert [p.tool_call.name for p in seen[-2].parts] == [RECORD, RECORD, TERMINAL]
        answered = _tool_responses(seen[-1])
        assert answered[:2] == [(RECORD, "Tool note: added die Tür."),
                                (RECORD, "Tool note: nothing was written: das Haus is held.")]
        assert answered[2][0] == TERMINAL and answered[2][1].startswith("Tool note: this reply was not sent")
        assert "[System" not in answered[2][1]
        # The written sibling is never run again by the engine.
        assert records.calls == ["die Tür", "das Haus"]
        assert result.messages == seen and result.terminal_round == []

    async def test_a_second_refusal_returns_the_reply_as_it_came(self):
        records = _Records()
        first = LLMResponse(text="", tool_calls=[_record_call("das Haus"), _terminal_call("first reply")])
        second = LLMResponse(text="", tool_calls=[_record_call("das Haus"), _terminal_call("second reply")])

        result, call_llm = await _run_repair([first, second], records)

        assert call_llm.await_count == 2 and result.terminal_tool_args == {"full_response": "second reply"}
        assert result.failed is False and records.calls == ["das Haus", "das Haus"]
        # The second round's refusal is kept for the turn's record, beside the history the model read.
        assert [p.tool_call.name for p in result.terminal_round[0].parts] == [RECORD]
        assert _tool_responses(result.terminal_round[1]) == [
            (RECORD, "Tool note: nothing was written: das Haus is held.")]

    async def test_siblings_that_all_went_through_return_the_reply_at_once_and_are_kept_for_the_record(self):
        records = _Records()
        response = LLMResponse(text="", tool_calls=[_record_call("die Tür"), _terminal_call("reply")])

        result, call_llm = await _run_repair([response], records)

        assert call_llm.await_count == 1 and result.terminal_tool_args == {"full_response": "reply"}
        assert [m.role for m in result.messages] == ["user"]   # the history the model read: the opening message
        call, answer = result.terminal_round
        assert [p.tool_call.name for p in call.parts] == [RECORD] and call.raw_content is None
        assert _tool_responses(answer) == [(RECORD, "Tool note: added die Tür.")]

    async def test_without_the_repair_a_refused_sibling_still_returns_at_once(self):
        records = _Records()
        response = LLMResponse(text="", tool_calls=[_record_call("das Haus"), _terminal_call("reply")])

        result, call_llm = await _run_repair([response], records, repair=False)

        assert call_llm.await_count == 1 and result.terminal_tool_args == {"full_response": "reply"}
        assert _tool_responses(result.terminal_round[1]) == [
            (RECORD, "Tool note: nothing was written: das Haus is held.")]


# --- the held reply: the turn's answer of last resort once a reply was held for repair ---------------------------------

def _refused_round(draft: str = "first reply") -> LLMResponse:
    return LLMResponse(text="", tool_calls=[_record_call("das Haus"), _terminal_call(draft)])


async def _run_held(responses, records, *, max_turns=5, clock=None, turn_key=None):
    from src.domain.turn_clock import CURRENT_TURN_CLOCK
    engine = DelegationEngine(coordinator=MagicMock(spec=AgentCoordinator))
    call_llm = AsyncMock(side_effect=list(responses))
    token = CURRENT_TURN_CLOCK.set(clock)
    try:
        result = await engine.execute(
            call_llm=call_llm, base_request=_base_request(), context={"user_id": "u1"}, max_turns=max_turns,
            terminal_tool=TERMINAL, calling_agent_id="smart_u1", local_tools={RECORD: records},
            repair_refused_siblings=True, use_turn_clock=clock is not None, turn_key=turn_key,
        )
    finally:
        CURRENT_TURN_CLOCK.reset(token)
    return result, call_llm


class TestTheHeldReply:
    async def test_a_repair_round_that_raises_returns_the_held_reply_so_the_caller_never_rotates(self):
        from src.domain.exceptions import LLMError, TranscriptLockedError
        locked = TranscriptLockedError(provider_name="stub", cause=LLMError("529 overloaded"), turn=2)

        result, call_llm = await _run_held([_refused_round(), locked], _Records())

        assert call_llm.await_count == 2 and result.failed is False
        assert result.terminal_tool_args == {"full_response": "first reply"}
        # The refusal stays in the turn's record: the held round is in the history the model read.
        assert any(name == RECORD and "das Haus is held" in text
                   for message in result.messages for name, text in _tool_responses(message))

    async def test_a_turn_cap_after_a_held_reply_returns_it_instead_of_failing(self):
        records = _Records()
        only_a_record = LLMResponse(text="", tool_calls=[_record_call("der Tisch")])

        result, call_llm = await _run_held([_refused_round(), only_a_record], records, max_turns=2)

        assert call_llm.await_count == 2 and result.failed is False
        assert result.terminal_tool_args == {"full_response": "first reply"} and records.calls[-1] == "der Tisch"

    async def test_an_empty_answer_after_a_held_reply_returns_it(self):
        result, _ = await _run_held([_refused_round(), LLMResponse(text="  ", tool_calls=[])], _Records())

        assert result.failed is False and result.terminal_tool_args == {"full_response": "first reply"}

    async def test_a_wrap_up_with_no_answer_after_a_held_reply_returns_it(self):
        from src.domain.turn_clock import TurnClock
        clock = TurnClock.start(budget_s=10_000, wrap_up_reserve_s=10)   # the last allowed round is the wrap-up
        no_answer = LLMResponse(text="", tool_calls=[_record_call("der Tisch")])

        result, call_llm = await _run_held([_refused_round(), no_answer], _Records(), max_turns=2, clock=clock)

        assert call_llm.await_count == 2 and result.failed is False
        assert result.terminal_tool_args == {"full_response": "first reply"}

    async def test_a_new_answer_in_the_repair_round_wins_over_the_held_one(self):
        result, _ = await _run_held([_refused_round(), LLMResponse(text="fixed reply", tool_calls=[])], _Records())

        assert result.text == "fixed reply" and result.terminal_tool_args is None

    async def test_the_held_note_says_to_send_again_only_the_refused_items(self):
        _, call_llm = await _run_held([_refused_round(), LLMResponse(text="fixed reply", tool_calls=[])], _Records())

        held = dict(_tool_responses(call_llm.await_args_list[1].args[0].messages[-1]))[TERMINAL]
        assert "send again only the items it marks refused" in held and "never the items it marks written" in held

    async def test_the_held_reply_is_scrubbed_of_the_turn_key_in_history_and_when_returned(self):
        leaked = _refused_round("first reply lamp orbit fern")

        result, call_llm = await _run_held([leaked, RuntimeError("provider down")], _Records(),
                                           turn_key="lamp-orbit-fern")

        held_call = next(p.tool_call for m in call_llm.await_args_list[1].args[0].messages for p in m.parts
                         if p.tool_call is not None and p.tool_call.name == TERMINAL)
        assert "lamp" not in held_call.args["full_response"] and "first reply" in held_call.args["full_response"]
        assert "lamp" not in result.terminal_tool_args["full_response"]


class TestTheCallsBesideTheAnswerAreBounded:
    async def test_a_sibling_past_the_budget_is_not_confirmed_and_the_reply_returns_without_repair(self):
        import asyncio
        from src.domain.turn_clock import TurnClock
        clock = TurnClock.start(budget_s=10_000, wrap_up_reserve_s=10)
        clock.call_timeout = lambda now=None: 0.05   # the budget left for this round's calls
        records = _Records()

        async def handler(tool_call):
            if tool_call.args["word"] == "die Tür":
                await asyncio.sleep(5)
            return await records(tool_call)
        response = LLMResponse(text="", tool_calls=[_record_call("die Tür"), _record_call("der Tisch"),
                                                    _terminal_call("reply")])

        result, call_llm = await _run_held([response], handler, clock=clock)

        assert call_llm.await_count == 1 and result.terminal_tool_args == {"full_response": "reply"}
        answered = _tool_responses(result.terminal_round[1])
        assert answered[0][1].startswith("Tool note: not confirmed") and "may or may not have been done" in answered[0][1]
        assert answered[1] == (RECORD, "Tool note: added der Tisch.")

    async def test_a_wrap_up_sibling_past_the_budget_is_not_confirmed(self):
        import asyncio
        from src.domain.turn_clock import TurnClock
        clock = TurnClock.start(budget_s=100, wrap_up_reserve_s=200)   # in reserve: the first call is the wrap-up
        clock.wrap_up_timeout = lambda now=None: 0.05
        records = _Records()

        async def slow(tool_call):
            await asyncio.sleep(5)
            return await records(tool_call)
        response = LLMResponse(text="", tool_calls=[_record_call("die Tür"), _terminal_call("reply")])

        result, call_llm = await _run_held([response], slow, clock=clock)

        assert call_llm.await_count == 1 and result.terminal_tool_args == {"full_response": "reply"}
        assert _tool_responses(result.terminal_round[1])[0][1].startswith("Tool note: not confirmed")
