"""A fold retry reads the cache where the first fold call read it (decisions/project_fold_cached_retry.md).

The retry request is the first fold request plus the rejected answer and the correction, both request-local. On
Claude's wire it must carry its breakpoints on exactly the stored owner messages the first call's breakpoints sat on
(the positions the owner's turns wrote), none on the fold message or on anything a retry adds: the retry then reads
the same cached prefix and writes nothing that no request reads.

The world is `test_project_fold_cache_wire`'s: real Smart owner turns stored as the chat handler stores them, a real
`ProjectFoldAgent`, the recorded requests replayed through the real `ClaudeAdapter` and Anthropic SDK (`_claude`)."""
from types import SimpleNamespace
from typing import List

import pytest

from src.agents.project_fold_agent import create_project_fold_agent, fold_message
from src.domain.agent import AgentStatus
from src.domain.llm import LLMRequest, UsageMetadata
from tests.support.scripted_llm import ScriptedLLM, tools
from tests.unit.adapters.test_cache_keepalive_wire import _claude
from tests.unit.agents.test_project_fold_agent import FOLD, FoldPromptBuilder, envelope
from tests.unit.agents.test_project_fold_cache_wire import _marked
from tests.unit.agents.test_project_keepalive_agent import ACCOUNT, OWN, PARTS, SLUG, USER, ZONE, World

HIT = UsageMetadata(prompt_tokens=1000, cache_read_tokens=9000, completion_tokens=2000, total_tokens=12000)


async def _fold_requests(world: World, first) -> List[LLMRequest]:
    first.usage_metadata = HIT
    llm = ScriptedLLM([first, envelope(FOLD)])
    resolver = world.resolver(llm)
    ctx = resolver.context_builder.resolve_for_task("smart", None, SimpleNamespace(tier=None, provider_override=None))
    agent = create_project_fold_agent(user_id=USER, execution_context=ctx, prompt_builder=FoldPromptBuilder(),
                                      resolver=resolver, user_config=None, sessions=world.sessions,  # type: ignore[arg-type]
                                      user_timezone=ZONE)
    session = await world.sessions.load_session(USER, SLUG)
    assert session is not None
    response = await agent.process(fold_message(USER, ACCOUNT, SLUG, [t.seq for t in session.turns]))
    assert response.status == AgentStatus.SUCCESS and response.result.calls == 2
    assert llm.pending() == 0 and llm.unanswered == 0
    return llm.requests


@pytest.fixture
async def world(monkeypatch):
    w = World(monkeypatch, "claude")
    await w.create()
    return w


class TestTheRetryReadsWhereTheFirstCallRead:
    async def test_the_retry_carries_the_first_calls_breakpoints_and_none_on_what_it_adds(self, world):
        await world.owner_turn(OWN[0], PARTS[0])
        await world.owner_turn(OWN[1], PARTS[1])
        first, retry = await _fold_requests(world, envelope("{not json"))
        assert retry.cache_config is not None and all(m.request_local for m in retry.messages[-3:])

        [first_wire], _ = await _claude(first, [])
        [retry_wire], _ = await _claude(retry, [])
        fm, rm = first_wire["messages"], retry_wire["messages"]

        assert len(rm) == len(fm) + 2 and [m["role"] for m in rm[len(fm):]] == ["assistant", "user"]
        assert rm[:len(fm)] == fm                          # the same bytes, breakpoints included
        marks = _marked(rm)
        assert marks == _marked(fm) and len(marks) == 2
        assert all(i < len(fm) - 1 for i, _ in marks)      # on stored owner messages only
        assert retry_wire["system"] == first_wire["system"] and retry_wire["tools"] == first_wire["tools"]

    async def test_after_a_tool_call_the_correction_follows_the_fold_message_with_the_same_breakpoints(self, world):
        await world.owner_turn(OWN[0], PARTS[0])
        await world.owner_turn(OWN[1], PARTS[1])
        first, retry = await _fold_requests(world, tools(("workspace", {"op": "view", "path": "x"})))

        [first_wire], _ = await _claude(first, [])
        [retry_wire], _ = await _claude(retry, [])
        fm, rm = first_wire["messages"], retry_wire["messages"]

        # Two user messages in a row (the fold message, the correction): the Messages API joins consecutive turns.
        assert len(rm) == len(fm) + 1 and [m["role"] for m in rm[-2:]] == ["user", "user"]
        assert rm[:len(fm)] == fm and _marked(rm) == _marked(fm)
        assert not any("cache_control" in b for b in rm[-1]["content"])
