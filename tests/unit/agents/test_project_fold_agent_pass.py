"""One request of a pass of the fold (`domain/project_fold_pass.py`, decisions/project_fold_passes.md) as the model gets it: the
fold's own request up to its final message, so it is read from the cache the owner's turn and the fold's call left; what a pass
may not do that the fold's call may (another provider); a rejected answer, asked again by the fold's rule. The worlds are
`test_project_fold_agent`'s and, for Claude's wire, `test_project_fold_cache_wire`'s."""
import json
from types import SimpleNamespace

import pytest

from src.agents.agent_runtime import AgentRuntime
from src.agents.project_fold_agent import create_project_fold_agent, pass_message
from src.composition.project_fold_setup import make_ask_pass
from src.domain.agent import AgentStatus
from src.domain.project_fold_pass import PassCall
from src.domain.project_fold_request import FOLD_INVALID_OUTPUT, render_pass_message
from src.domain.project_spend import ProjectSpendKind
from src.infrastructure.agent_config import PROJECT_FOLD
from tests.support.scripted_llm import ScriptedLLM, text, tools
from tests.unit.adapters.test_cache_keepalive_wire import _claude
from tests.unit.agents import test_project_fold_cache_wire as wire
from tests.unit.agents.core.turn_key_world import KEY
from tests.unit.agents.test_project_fold_agent import (  # noqa: F401 — `world` is a fixture
    FOLD, SLUG, Resolver, envelope, final_text, run_fold, world)
from tests.unit.agents.test_project_fold_agent_cached_retry import CLOSING, MISS, OPENING, SAME, answered, said

ASKED = "Name the topics of the session."
FOUND = {"topics": ["Topic alpha", "Topic beta"]}


def read(answer) -> None:
    if not isinstance(answer.get("topics"), list):
        raise ValueError("topics is no list")


async def run_pass(world, llm, *, budget_s=1320.0, resolver=None):
    agent, builder = world.fold_agent(llm, resolver=resolver)
    agent.bind_runtime(AgentRuntime(project_spend=world.store))
    response = await agent.process(pass_message("u1", "a1", SLUG, await world.seqs(), PassCall(
        ASKED, read, ProjectSpendKind.TALK_READ, budget_s)))
    return response, builder


async def test_a_pass_is_the_folds_request_up_to_its_final_message(world):
    owner = await world.owner_turn()
    llm = ScriptedLLM([envelope(FOLD), envelope(FOUND)])
    await run_fold(world, llm)
    response, builder = await run_pass(world, llm)
    assert response.status == AgentStatus.SUCCESS and response.result == FOUND
    fold, asked = llm.requests
    assert {f: getattr(asked, f) for f in SAME} == {f: getattr(fold, f) for f in SAME}
    assert asked.messages[:-1] == fold.messages[:-1] and len(asked.messages) == len(fold.messages)
    assert asked.messages[:len(owner.messages) - 1] == owner.messages[:-1]
    assert asked.messages[-1].request_local and final_text(asked).endswith(render_pass_message(ASKED, KEY))
    assert builder.calls == []                              # its text is code's: no token is assembled


async def test_on_claudes_wire_a_pass_reads_what_the_fold_reads_and_writes_nothing_of_its_own(monkeypatch):
    world = wire.World(monkeypatch, "claude")
    await world.create()
    await world.owner_turn(wire.OWN[0], wire.PARTS[0])
    await world.owner_turn(wire.OWN[1], wire.PARTS[1])
    fold = await wire._fold_request(world)
    llm = ScriptedLLM([envelope(FOUND)])
    resolver = world.resolver(llm)
    ctx = resolver.context_builder.resolve_for_task("smart", None, SimpleNamespace(tier=None, provider_override=None))
    agent = create_project_fold_agent(user_id=wire.USER, execution_context=ctx, prompt_builder=None, resolver=resolver,
                                      user_config=None, sessions=world.sessions, user_timezone=wire.ZONE)
    turns = (await world.sessions.load_session(wire.USER, wire.SLUG)).turns
    response = await agent.process(pass_message(wire.USER, wire.ACCOUNT, wire.SLUG, [t.seq for t in turns], PassCall(
        ASKED, read, ProjectSpendKind.TALK_READ, 1320.0)))
    assert response.status == AgentStatus.SUCCESS
    [fold_wire], _ = await _claude(fold, [])
    [pass_wire], _ = await _claude(llm.requests[0], [])
    assert json.dumps(pass_wire["messages"][:-1]) == json.dumps(fold_wire["messages"][:-1])      # breakpoints included
    assert {k: v for k, v in pass_wire.items() if k != "messages"} == {k: v for k, v in fold_wire.items() if k != "messages"}
    assert not any("cache_control" in block for block in pass_wire["messages"][-1]["content"])


async def test_no_other_provider_or_model_serves_a_pass(world):
    await world.owner_turn()
    spare, llm = ScriptedLLM([envelope(FOUND)]), ScriptedLLM([RuntimeError("503 overloaded")] * 5)
    resolver = Resolver(llm)
    resolve = resolver.context_builder.resolve_for_task

    def with_fallback(*args, **kwargs):
        return resolve(*args, **kwargs).model_copy(update={
            "fallback_provider": spare, "fallback_provider_name": "openai", "fallback_model_name": "spare-model"})
    resolver.context_builder.resolve_for_task = with_fallback
    response, _ = await run_pass(world, llm, resolver=resolver)
    assert response.status == AgentStatus.FAILED
    assert spare.requests == [] and llm.requests and all(r.no_model_fallback for r in llm.requests)


@pytest.mark.parametrize("bad", [envelope("{not json"), envelope({"topics": "Topic alpha"}), text("Topic alpha")])
async def test_an_answer_that_cannot_be_read_is_corrected_from_the_cache(world, bad):
    await world.owner_turn()
    llm = ScriptedLLM([answered(bad), answered(envelope(FOUND))])
    response, _ = await run_pass(world, llm)
    assert response.status == AgentStatus.SUCCESS and response.result == FOUND and response.metadata["calls"] == 2
    first, retry = llm.requests
    assert retry.messages[:len(first.messages)] == first.messages
    correction = retry.messages[-1]
    assert correction.request_local and said(correction).startswith(OPENING) and said(correction).endswith(CLOSING)


async def test_what_the_pass_refused_an_answer_for_is_told_and_answers_that_stay_bad_fail_with_nothing_of_them(world):
    await world.owner_turn()
    llm = ScriptedLLM([answered(envelope({"topics": "Topic alpha"})) for _ in range(PROJECT_FOLD.max_parse_retries + 2)])
    response, _ = await run_pass(world, llm)
    assert response.status == AgentStatus.FAILED and response.error.startswith(f"{FOLD_INVALID_OUTPUT}: retries exhausted")
    assert response.result is None and len(llm.requests) == PROJECT_FOLD.max_parse_retries + 1
    assert "topics is no list" in said(llm.requests[1].messages[-1])


async def test_the_runner_is_handed_the_answer_of_an_agent_of_each_requests_own_and_a_failure_raises_with_its_error(world):
    await world.owner_turn()
    llm, built = ScriptedLLM([answered(envelope(FOUND)), answered(envelope("{not json"), MISS)]), []

    async def build_project_fold_agent(user_id, sessions):
        assert (user_id, sessions) == ("u1", world.sessions)
        built.append(world.fold_agent(llm)[0])
        return built[-1]
    ask = make_ask_pass(SimpleNamespace(build_project_fold_agent=build_project_fold_agent), SimpleNamespace(sessions=world.sessions))
    call, seqs = PassCall(ASKED, read, ProjectSpendKind.TALK_READ, 1320.0), await world.seqs()
    assert await ask("u1", "a1", SLUG, seqs, call) == FOUND
    with pytest.raises(RuntimeError, match=f"{FOLD_INVALID_OUTPUT}: no retry .cache_miss."):
        await ask("u1", "a1", SLUG, seqs, call)
    assert len(built) == 2 and built[0] is not built[1]


@pytest.mark.parametrize("usage, budget_s, why", [(MISS, 1320.0, "cache_miss"), (None, 1.0, "no_time")])
async def test_no_retry_is_paid_past_the_cache_or_past_the_time_of_the_pass(world, usage, budget_s, why):
    await world.owner_turn()
    bad = envelope("{not json")
    llm = ScriptedLLM([answered(bad, usage) if usage else answered(bad)])
    response, _ = await run_pass(world, llm, budget_s=budget_s)
    assert response.status == AgentStatus.FAILED and response.error.startswith(f"{FOLD_INVALID_OUTPUT}: no retry ({why})")
    assert len(llm.requests) == 1


async def test_a_pass_is_billed_to_the_project_as_the_work_it_names_and_the_sessions_key_leaves_its_answer(world):
    await world.owner_turn()
    llm = ScriptedLLM([answered(envelope({"topics": [f"Topic {KEY}"]}))])
    response, _ = await run_pass(world, llm)
    assert KEY not in json.dumps(response.result)
    [spend] = (await world.store.get_spend("u1", SLUG)).values()
    assert set(spend.by_kind) == {ProjectSpendKind.TALK_READ}


async def test_a_tool_call_is_no_answer_of_a_pass(world):
    await world.owner_turn()
    llm = ScriptedLLM([answered(tools(("workspace", {}))), answered(envelope(FOUND))])
    response, _ = await run_pass(world, llm)
    assert response.status == AgentStatus.SUCCESS and len(llm.requests) == 2
