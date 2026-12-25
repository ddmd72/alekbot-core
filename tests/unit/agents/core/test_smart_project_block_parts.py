"""What a frozen project block holds, and the summary beside it, through a real Smart (COACHING_PLATFORM_RFC §5.7 hook 7,
§5.3.4; decisions/project_prefix_frozen_per_generation.md): the kernel's hooks as composition builds them over the toy
type, the project and the coaching records in one store, two processes with their own block caches. A plan version
written within a generation leaves the prompt's bytes as they are and is told in the summary's own part, whatever
process runs the turn; the next generation's prompt holds it and the summary is silent again."""
import json

import pytest

from src.adapters.firestore_coaching_store import FirestoreCoachingStore
from src.composition.coaching_setup import coaching_prompt_parts, coaching_run_hooks
from src.domain.coaching.envelope import TurnRef
from src.domain.coaching.run import CoachingRun
from src.domain.coaching.summary_texts import SUMMARY_HEADER
from src.domain.project import ProjectExecutionSetting, RequestFrame
from src.domain.user import PerformanceTier, UserBotConfig
from src.services.coaching.after_write import AfterWriteDispatch
from src.services.coaching.write_service import CoachingWriteService
from src.services.project_prefix_service import ProjectPrefixService
from src.services.project_prompt_service import ProjectPromptService
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import CLIENT_DAYS, SCHEMA
from tests.support.denied_profile import coordinator_denying
from tests.support.tool_e2e import smart_rig
from tests.unit.agents.core import project_prefix_world as host
from tests.unit.agents.core.turn_key_world import KEY
from tests.unit.agents.test_project_keepalive_agent import Resolver
from tests.unit.coaching.write_world import MORNING, REGISTRY, ROOT, ZONE, Clock, item



class CoachedProcess(host.Process):
    """A process whose prompt service and Smart carry the coaching kernel's hooks."""

    def __init__(self, world, digest_key=host.DIGEST_KEY) -> None:
        super().__init__(world, digest_key)
        self.prompts = ProjectPromptService(world.store, world.workspace, nonce_key=digest_key,
                                            prefixes=ProjectPrefixService(world.store),
                                            prompt_parts=coaching_prompt_parts(REGISTRY, world.coaching))
        self.hooks = coaching_run_hooks(REGISTRY, world.coaching, {toy.PACKAGE: toy.ToyServices()}, clock=Clock())

    def smart(self, llm):
        w = self.world
        return smart_rig(llm, user_id=host.USER, prompt_builder=host.AccountPromptBuilder(w.account),
                         session_store=w.reader, resolver=Resolver(llm, w.provider, w.model, w.capabilities),
                         user_timezone=w.zone, coordinator=coordinator_denying({}), user_config=UserBotConfig(),
                         repository=host._Facts(w.account), skill_service=host._Skills(w.account),
                         project_prompts=self.prompts, project_run_hooks=self.hooks, turn_key_source=lambda: KEY)


class CoachedWorld(host.PrefixWorld):
    def __init__(self) -> None:
        super().__init__()
        self.coaching = FirestoreCoachingStore(self.db, "eval_projects", CLIENT_DAYS, SCHEMA)
        self.writes = CoachingWriteService(self.coaching, REGISTRY, AfterWriteDispatch({}).dispatch, clock=Clock())
        self.process = CoachedProcess(self)

    async def create(self) -> "CoachedWorld":
        await self.sessions.create_project(host.USER, host.SLUG, toy.PACKAGE, ProjectExecutionSetting(
            provider=self.provider, tier=PerformanceTier.PERFORMANCE, thinking_effort="high"), state_snapshot="On one leg")
        await self.store.set_bound_channel(host.USER, host.SLUG, host.ROOM)
        await self.coaching.create_root(host.USER, host.SLUG, ROOT)
        return self

    async def plan(self, drill: str, turn: str) -> None:
        run = CoachingRun(user_id=host.USER, slug=host.SLUG, package=toy.PACKAGE, zone=ZONE, now=MORNING, origin="chat",
                          turn=TurnRef(turn, 1, 0, 1), turn_text="Toy answer one.")
        answer = await self.writes.write(run, {"step": "unit_plan", "records": [
            item("plan", kind="unit_plan", for_="u1", outline=[{"drill": drill}], in_force=True,
                 why="correction: toy reason")]})
        assert not answer.failed, answer.text


@pytest.fixture
async def world():
    made = await CoachedWorld().create()
    await made.plan("stand", "p-1")
    return made


def _summary(request) -> str:
    """The one part of the last message that holds the coaching summary."""
    [text] = [p.text for p in request.messages[-1].parts if p.text and SUMMARY_HEADER in p.text]
    return text


BEHIND = "is no longer the one in force"


async def test_the_plan_is_in_the_cached_prompt_and_a_newer_one_in_the_summary_until_the_fold(world):
    first = await world.owner_turn(host.OWN[0])
    assert "u1:l1 · drill: stand" in first.system_instruction and "client/plans/unit_plan-u1-v1.md" in first.system_instruction
    assert BEHIND not in _summary(first)

    await world.plan("hop", "p-2")
    second = await world.owner_turn(host.OWN[1])
    assert second.system_instruction == first.system_instruction
    assert BEHIND in _summary(second) and "client/plans/unit_plan-u1-v2.md" in _summary(second)
    assert _summary(second).count('u1:l1 · drill: "hop"') == 1                         # the summary's own next line
    assert len(second.messages[-1].parts) == len(first.messages[-1].parts)            # no part beside the summary's

    # Another process reads the newer version while it builds its own block, but sends the stored prefix: the summary
    # speaks of the block that is sent.
    third = await world.owner_turn(host.OWN[2], CoachedProcess(world))
    assert third.system_instruction == first.system_instruction and BEHIND in _summary(third)
    # Nothing of the notice is stored: the next turn re-sends the owner's words alone.
    assert not any(BEHIND in (p.text or "") for m in third.messages[:-1] for p in m.parts)

    await world.cut()
    folded = await world.owner_turn("the next drill, please")
    assert "u1:l1 · drill: hop" in folded.system_instruction and "drill: stand" not in folded.system_instruction
    assert BEHIND not in _summary(folded)


async def _down(*args, **kwargs):
    raise RuntimeError("the store is down")


async def test_a_turn_whose_plan_read_fails_is_answered_on_its_own_prefix_and_stores_none(world, monkeypatch):
    with monkeypatch.context() as patched:
        patched.setattr(world.coaching, "plans", _down)
        for own in host.OWN[:2]:                                                       # a lasting fault blocks no turn
            failing = await world.owner_turn(own)
            assert "project {" in failing.system_instruction and "unit_plan: '''" not in failing.system_instruction
            assert await world.store.get_prefix_frame(host.USER, host.SLUG) is None
    healed = await world.owner_turn(host.OWN[2])
    assert "u1:l1 · drill: stand" in healed.system_instruction
    assert (await world.store.get_prefix_frame(host.USER, host.SLUG)).system_prompt == healed.system_instruction


async def test_a_turn_whose_plan_read_fails_on_a_cold_process_sends_the_stored_prefix(world, monkeypatch):
    first = await world.owner_turn(host.OWN[0])
    with monkeypatch.context() as patched:
        patched.setattr(world.coaching, "plans", _down)
        failing = await world.owner_turn(host.OWN[1], CoachedProcess(world))
    assert failing.system_instruction == first.system_instruction and "u1:l1 · drill: stand" in first.system_instruction


async def test_an_incomplete_block_is_never_stored_when_the_stored_prefix_has_another_key(world, monkeypatch):
    await world.owner_turn(host.OWN[0])
    stored = await world.store.get_prefix_frame(host.USER, host.SLUG)
    await world.cut()                                                                  # a new generation, another key
    with monkeypatch.context() as patched:
        patched.setattr(world.coaching, "plans", _down)
        failing = await world.owner_turn(host.OWN[1], CoachedProcess(world))
    assert "unit_plan: '''" not in failing.system_instruction
    assert await world.store.get_prefix_frame(host.USER, host.SLUG) in (stored, None)
    assert "unit_plan: '''" in (await world.owner_turn(host.OWN[2])).system_instruction


async def test_the_stored_prefix_keeps_what_its_block_holds_and_a_frame_from_before_reads_as_holding_nothing(world):
    await world.owner_turn(host.OWN[0])
    frame = await world.store.get_prefix_frame(host.USER, host.SLUG)
    [held] = frame.block_holds
    assert held.startswith("unit_plan=")
    owners = await world.store.get_request_frame(host.USER, host.SLUG)
    assert owners.block_holds == frame.block_holds
    old = {k: v for k, v in json.loads(frame.model_dump_json()).items() if k != "block_holds"}
    assert RequestFrame(**old).block_holds == ()
