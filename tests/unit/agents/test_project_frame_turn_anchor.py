"""The turn anchor rides a project's replays exactly when the owner turn sent it (`RequestFrame.turn_anchor`).

A turn the playbook pilot runs sends no `USER_TURN_SYSTEM_ANCHOR` (its standing rules replace it); a turn without the
pilot sends it after the owner's words. OpenAI and Grok lift the anchor into the request's leading developer item, so a
keep-alive ping or a fold that added an anchor the turn never sent would differ from the turn from its first input item
on and read nothing from the cache. Smart records the choice on the frame it stores for the owner turn; the keep-alive
and the fold follow the frame; a frame stored before the field reads as sent (every turn then sent it).

The worlds are the pilot test's (real Smart, real pilot, the prefix world's store) and the keep-alive test's; the
keep-alive and the fold are real agents over scripted models; the wire comparison is the real OpenAI adapter at its SDK
boundary."""
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import List

from src.adapters.firestore_project_store import FirestoreProjectStore
from src.agents.project_fold_agent import create_project_fold_agent, fold_message
from src.agents.project_keepalive_agent import create_project_keepalive_agent, keepalive_message
from src.domain.agent import AgentStatus
from src.domain.llm import USER_TURN_SYSTEM_ANCHOR, LLMRequest, LLMResponse
from src.domain.project import RequestFrame
from tests.support.firestore_eval import EvalDb
from tests.support.scripted_llm import ScriptedLLM
from tests.unit.adapters.test_cache_keepalive_wire import _openai
from tests.unit.agents.core.project_prefix_world import OWN, PROVIDERS, SLUG, USER, ACCOUNT, Process
from tests.unit.agents.core.test_smart_playbook_pilot import _PilotWorld, _Selector, COMMON, GOAL
from tests.unit.agents.test_project_fold_agent import FOLD, FoldPromptBuilder, envelope
from tests.unit.agents.test_project_keepalive_agent import HIT, Resolver


async def _pilot_world(provider: str = "claude") -> _PilotWorld:
    """The pilot test's world (a `goal` project the pilot runs), on `provider`."""
    selector = _Selector([e.removeprefix("playbook/") for e in (COMMON, GOAL)])
    world = _PilotWorld(selector)
    world.selector = selector
    if provider != world.provider:
        world.provider = provider
        world.model, world.capabilities = PROVIDERS[provider]
        world.setting = world.setting.model_copy(update={"provider": provider})
    return await world.create()


def _texts(request: LLMRequest) -> List[str]:
    return [p.text or "" for m in request.messages for p in m.parts]


def _carries_anchor(request: LLMRequest) -> bool:
    return any(USER_TURN_SYSTEM_ANCHOR in text for text in _texts(request))


async def _ping(world) -> LLMRequest:
    llm = ScriptedLLM([LLMResponse(text="", usage_metadata=HIT)])
    resolver = Resolver(llm, world.provider, world.model, world.capabilities)
    ctx = resolver.context_builder.resolve_for_task("smart", None, SimpleNamespace(tier=None, provider_override=None))
    agent = create_project_keepalive_agent(user_id=USER, execution_context=ctx, resolver=resolver,  # type: ignore[arg-type]
                                           user_config=None, sessions=world.sessions,  # type: ignore[arg-type]
                                           user_timezone=world.zone)
    response = await agent.process(keepalive_message(USER, ACCOUNT, SLUG, world.turns, 0))
    assert response.status == AgentStatus.SUCCESS, response.error
    [request] = llm.requests
    return request


async def _fold(world) -> LLMRequest:
    llm = ScriptedLLM([envelope(FOLD)])
    resolver = Resolver(llm, world.provider, world.model, world.capabilities)
    ctx = resolver.context_builder.resolve_for_task("smart", None, SimpleNamespace(tier=None, provider_override=None))
    agent = create_project_fold_agent(user_id=USER, execution_context=ctx, prompt_builder=FoldPromptBuilder(),
                                      resolver=resolver, user_config=None, sessions=world.sessions,  # type: ignore[arg-type]
                                      user_timezone=world.zone)
    session = await world.sessions.load_session(USER, SLUG)
    assert session is not None
    await agent.process(fold_message(USER, ACCOUNT, SLUG, [t.seq for t in session.turns]))
    [request] = llm.requests
    return request


class TestTheFrameRecordsTheTurnsAnchor:
    async def test_a_pilot_turn_is_stored_without_the_anchor_and_a_turn_without_the_pilot_with_it(self):
        world = await _pilot_world()
        await world.owner_turn(OWN[0])
        assert (await world.sessions.get_request_frame(USER, SLUG)).turn_anchor is False
        await world.owner_turn(OWN[1], Process(world))                     # the prefix world's own, pilot-less
        assert (await world.sessions.get_request_frame(USER, SLUG)).turn_anchor is True

    async def test_a_frame_stored_before_the_field_reads_as_sent_and_a_stored_false_stays_false(self):
        world = await _pilot_world()
        await world.owner_turn(OWN[0])
        frame = await world.sessions.get_request_frame(USER, SLUG)
        legacy = json.loads(frame.model_dump_json())
        del legacy["turn_anchor"]
        assert RequestFrame.model_validate(legacy).turn_anchor is True
        store = FirestoreProjectStore(EvalDb(), "eval_projects")
        await store.create_project(await world.store.get_project(USER, SLUG))
        assert await store.save_request_frame(USER, SLUG, frame)
        assert (await store.get_request_frame(USER, SLUG)).turn_anchor is False


class TestTheReplaysFollowTheFrame:
    async def test_the_keepalive_and_the_fold_of_a_pilot_turn_send_no_anchor(self):
        world = await _pilot_world()
        await world.owner_turn(OWN[0])
        turn = await world.owner_turn(OWN[1])
        assert not _carries_anchor(turn)
        ping = await _ping(world)
        assert not _carries_anchor(ping) and ping.messages[-1].role == "user"
        assert not _carries_anchor(await _fold(world))

    async def test_the_keepalive_and_the_fold_of_a_turn_without_the_pilot_still_send_it(self):
        world = await _pilot_world()
        process = Process(world)
        await world.owner_turn(OWN[0], process)
        turn = await world.owner_turn(OWN[1], process)
        assert _carries_anchor(turn)
        ping = await _ping(world)
        assert [p.text for p in ping.messages[-1].parts if p.turn_local] == [USER_TURN_SYSTEM_ANCHOR]
        assert _carries_anchor(await _fold(world))


def _without_breakpoints(items):
    return [{**i, "content": [{k: v for k, v in b.items() if k != "prompt_cache_breakpoint"} for b in i["content"]]}
            if isinstance(i.get("content"), list) else i for i in items]


class TestOnOpenAIsWire:
    async def test_a_pilot_turns_ping_is_the_next_turns_prefix_from_the_leading_item_on(self):
        """No anchor lifted into a leading developer item, and the project layout kept although the ping carries no
        turn-local part: every item of the ping is the next turn's, in order (breakpoints aside: every project request
        marks its own words and its previous user item, so the owner's first turn is marked in the ping, as the previous
        user before turn 2's words, and not in turn 3)."""
        world = await _pilot_world("openai")
        await world.owner_turn(OWN[0])
        await world.owner_turn(OWN[1])
        ping = await _ping(world)
        nxt = await world.owner_turn(OWN[2])
        ping_wire, next_wire = await _openai(ping), await _openai(nxt)
        assert USER_TURN_SYSTEM_ANCHOR not in json.dumps(ping_wire["input"])
        assert not [i for i in ping_wire["input"] if i.get("role") == "developer"]
        pi, ni = _without_breakpoints(ping_wire["input"]), _without_breakpoints(next_wire["input"])
        assert pi[0]["role"] == ni[0]["role"] == "user" and OWN[0] in pi[0]["content"][-1]["text"]
        assert pi == ni[:len(pi)]
        assert ping_wire["input"][-1]["content"][-1]["prompt_cache_breakpoint"] == {"mode": "explicit"}
