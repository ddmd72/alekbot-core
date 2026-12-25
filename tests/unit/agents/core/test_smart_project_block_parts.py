"""A coached project's block in the cached prompt, and the summary beside it, through a real Smart (COACHING_PLATFORM_RFC
§5.7 hook 7, §5.3.4; decisions/coaching_texts_read_from_pages.md): the kernel's hooks as composition builds them over the
toy type, the project and the coaching records in one store, two processes with their own block caches. The plan is in the
summary and on its page, never in the prompt, and a block built while the programme could not be read is never kept."""
import json

import pytest

from src.adapters.firestore_coaching_store import FirestoreCoachingStore
from src.composition.coaching_setup import coaching_prompt_parts, coaching_run_hooks
from src.domain.coaching.envelope import TurnRef
from src.domain.coaching.run import CoachingRun
from src.domain.coaching.summary_texts import SUMMARY_HEADER
from src.domain.coaching_hooks import ProjectRunHooks, PromptParts, RunStart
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


async def _down(*args, **kwargs):
    raise RuntimeError("the store is down")


PAGES = "client/"


async def test_the_plan_is_in_the_summary_and_never_in_the_cached_prompt_whatever_version_is_in_force(world):
    first = await world.owner_turn(host.OWN[0])
    await world.plan("hop", "p-2")
    second = await world.owner_turn(host.OWN[1])
    third = await world.owner_turn(host.OWN[2], CoachedProcess(world))
    assert first.system_instruction == second.system_instruction == third.system_instruction
    assert 'drill: "stand"' in _summary(first) and 'drill: "hop"' in _summary(second) and 'drill: "hop"' in _summary(third)
    await world.cut()
    folded = await world.owner_turn("the next drill, please")
    for request in (first, folded):
        assert PAGES in request.system_instruction
        assert not any(said in request.system_instruction for said in ("unit_plan", "drill: stand", "drill: hop"))


async def test_a_turn_whose_programme_cannot_be_read_is_answered_on_its_own_prefix_and_stores_none(world, monkeypatch):
    with monkeypatch.context() as patched:
        patched.setattr(world.coaching, "read_root", _down)
        for own in host.OWN[:2]:                                                       # a lasting fault blocks no turn
            failing = await world.owner_turn(own)
            assert "project {" in failing.system_instruction and PAGES not in failing.system_instruction
            assert await world.store.get_prefix_frame(host.USER, host.SLUG) is None
    healed = await world.owner_turn(host.OWN[2])
    assert PAGES in healed.system_instruction
    assert (await world.store.get_prefix_frame(host.USER, host.SLUG)).system_prompt == healed.system_instruction


async def test_a_cold_process_that_cannot_read_the_programme_sends_the_stored_prefix(world, monkeypatch):
    first = await world.owner_turn(host.OWN[0])
    with monkeypatch.context() as patched:
        patched.setattr(world.coaching, "read_root", _down)
        failing = await world.owner_turn(host.OWN[1], CoachedProcess(world))
    assert failing.system_instruction == first.system_instruction and PAGES in first.system_instruction


async def test_an_incomplete_block_is_never_stored_when_the_stored_prefix_has_another_key(world, monkeypatch):
    await world.owner_turn(host.OWN[0])
    stored = await world.store.get_prefix_frame(host.USER, host.SLUG)
    await world.cut()                                                                  # a new generation, another key
    with monkeypatch.context() as patched:
        patched.setattr(world.coaching, "read_root", _down)
        failing = await world.owner_turn(host.OWN[1], CoachedProcess(world))
    assert PAGES not in failing.system_instruction
    assert await world.store.get_prefix_frame(host.USER, host.SLUG) in (stored, None)
    assert PAGES in (await world.owner_turn(host.OWN[2])).system_instruction


async def test_the_summary_is_asked_beside_what_the_stored_prefix_holds_whatever_the_process_built(world):
    """The host's seam for a block that holds texts of a type's: no type fills it now, and Smart still carries it."""
    def process(state):
        async def parts(user_id, project):
            return PromptParts(holds=(state,), read_root=PAGES)

        async def run_start(project, run):
            return RunStart(summary=("plain",), summary_for=lambda holds: (f"beside {', '.join(holds)}",))
        made = CoachedProcess(world)
        made.prompts = ProjectPromptService(world.store, world.workspace, nonce_key=host.DIGEST_KEY,
                                            prefixes=ProjectPrefixService(world.store), prompt_parts=parts)
        made.hooks = ProjectRunHooks(run_start=run_start)
        return made

    for own, state in zip(host.OWN[:2], ("toy=1", "toy=2")):
        request = await world.owner_turn(own, process(state))
        assert any("beside toy=1" in (p.text or "") for p in request.messages[-1].parts)
    frame = await world.store.get_prefix_frame(host.USER, host.SLUG)
    assert frame.block_holds == ("toy=1",) == (await world.store.get_request_frame(host.USER, host.SLUG)).block_holds
    old = {k: v for k, v in json.loads(frame.model_dump_json()).items() if k != "block_holds"}
    assert RequestFrame(**old).block_holds == ()                # a frame stored before the field was
