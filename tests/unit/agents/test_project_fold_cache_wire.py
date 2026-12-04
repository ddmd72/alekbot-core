"""The fold writes nothing to the provider's cache that nothing will read (PROJECT_CHANNELS_RFC §5.4, §5.5).

After a fold the generation rotates, so the fold's own message is never sent again: a cache write on it (1h, 2x input)
is paid for nothing. The fold message is request-local (`Message.request_local`): on Claude's wire it carries no
`cache_control`, and the message breakpoints sit on the last two stored user messages — exactly the positions the
owner's turns wrote (the last turn's own-words breakpoint and its previous-user breakpoint), so the fold still READS the
cached history there.

The world is the keep-alive test's: real Smart owner turns over a scripted model behind the real `CachingLLMProxy` and
`PromptCacheStrategy`, stored as the chat handler stores them; the fold is a real `ProjectFoldAgent`. The recorded
requests are replayed through the real `ClaudeAdapter` and Anthropic SDK over a mock transport (`_claude`)."""
from types import SimpleNamespace
from typing import Any, Dict, List

import pytest

from src.agents.project_fold_agent import create_project_fold_agent, fold_message
from src.domain.agent import AgentStatus
from src.domain.llm import LLMRequest
from tests.support.scripted_llm import ScriptedLLM
from tests.unit.adapters.test_cache_keepalive_wire import _claude
from tests.unit.agents.test_project_fold_agent import FOLD, FoldPromptBuilder, envelope
from tests.unit.agents.test_project_keepalive_agent import ACCOUNT, OWN, PARTS, SLUG, USER, ZONE, World

HOUR = {"type": "ephemeral", "ttl": "1h"}


def _strip(blocks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [{k: v for k, v in b.items() if k != "cache_control"} for b in blocks]


def _marked(messages: List[Dict[str, Any]]) -> List[tuple]:
    """(message index, block index) of every block that carries cache_control."""
    return [(i, j) for i, m in enumerate(messages) for j, b in enumerate(m["content"]) if "cache_control" in b]


async def _fold_request(world: World) -> LLMRequest:
    llm = ScriptedLLM([envelope(FOLD)])
    resolver = world.resolver(llm)
    ctx = resolver.context_builder.resolve_for_task("smart", None, SimpleNamespace(tier=None, provider_override=None))
    agent = create_project_fold_agent(user_id=USER, execution_context=ctx, prompt_builder=FoldPromptBuilder(),
                                      resolver=resolver, user_config=None, sessions=world.sessions,  # type: ignore[arg-type]
                                      user_timezone=ZONE)
    session = await world.sessions.load_session(USER, SLUG)
    assert session is not None
    response = await agent.process(fold_message(USER, ACCOUNT, SLUG, [t.seq for t in session.turns]))
    assert response.status == AgentStatus.SUCCESS and llm.pending() == 0 and llm.unanswered == 0
    [request] = llm.requests
    return request


@pytest.fixture
async def world(monkeypatch):
    w = World(monkeypatch, "claude")
    await w.create()
    return w


class TestTheFoldReadsTheHistoryAndWritesNothing:
    async def test_the_fold_message_carries_no_breakpoint_and_the_history_is_read_where_the_owner_turn_wrote(
            self, world):
        await world.owner_turn(OWN[0], PARTS[0])
        owner = await world.owner_turn(OWN[1], PARTS[1])
        fold = await _fold_request(world)
        assert fold.cache_config is not None and fold.messages[-1].request_local
        assert not any(m.request_local for m in fold.messages[:-1])

        [owner_wire], _ = await _claude(owner, [])
        [fold_wire], _ = await _claude(fold, [])
        om, fm = owner_wire["messages"], fold_wire["messages"]

        # After: the system's static part and two stored user messages; nothing on the fold message.
        assert [b.get("cache_control") for b in fold_wire["system"]][0] == HOUR
        marks = _marked(fm)
        assert len(marks) == 2 and all(i < len(fm) - 1 for i, _ in marks)
        assert not any("cache_control" in b for b in fm[-1]["content"])
        (prev, prev_block), (last, last_block) = marks
        assert last_block == len(fm[last]["content"]) - 1 and prev_block == len(fm[prev]["content"]) - 1

        # The last breakpoint is the owner turn's own-words breakpoint: the same bytes up to the same block.
        assert [{**m, "content": _strip(m["content"])} for m in fm[:last]] == [
            {**m, "content": _strip(m["content"])} for m in om[:last]]
        own = len(fm[last]["content"])
        assert _strip(fm[last]["content"]) == _strip(om[last]["content"][:own])
        assert om[last]["content"][own - 1].get("cache_control") == HOUR
        # The earlier one is the owner turn's previous-user breakpoint.
        assert om[prev]["content"][-1].get("cache_control") == HOUR and prev < last

    async def test_before_the_fix_the_fold_message_was_written_to_the_cache(self, world):
        """The same request with the fold message not marked is laid out as any multi-turn request: the last block of
        the fold message carries the 1h write, which no request ever reads."""
        await world.owner_turn(OWN[0], PARTS[0])
        await world.owner_turn(OWN[1], PARTS[1])
        fold = await _fold_request(world)
        unmarked = fold.model_copy(update={"messages": [
            *fold.messages[:-1], fold.messages[-1].model_copy(update={"request_local": False})]})
        [before], _ = await _claude(unmarked, [])
        [after], _ = await _claude(fold, [])
        assert before["messages"][-1]["content"][-1].get("cache_control") == HOUR
        assert not any("cache_control" in b for b in after["messages"][-1]["content"])
        # Everything but the breakpoints is the same request.
        assert [{**m, "content": _strip(m["content"])} for m in before["messages"]] == [
            {**m, "content": _strip(m["content"])} for m in after["messages"]]
        assert before["system"] == after["system"] and before["tools"] == after["tools"]

    async def test_the_flag_never_reaches_a_stored_or_dumped_message(self, world):
        await world.owner_turn(OWN[0], PARTS[0])
        fold = await _fold_request(world)
        assert "request_local" not in fold.messages[-1].model_dump()
        assert "request_local" not in fold.model_dump()["messages"][-1]
