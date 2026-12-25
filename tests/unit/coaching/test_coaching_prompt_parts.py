"""What a programme puts into the project block (COACHING_PLATFORM_RFC §5.7 hook 7), as composition builds it, over the
store kit and the toy type, whose subject is balance drills: that the project has pages, and nothing of the programme's
texts. Every value is invented."""
from types import SimpleNamespace

import pytest

from src.composition.coaching_setup import coaching_prompt_parts
from src.domain.coaching.registry import CoachingRegistry
from src.domain.coaching_hooks import ProjectView, PromptParts, no_prompt_parts
from src.domain.coaching_hooks import ProjectRunHooks, RunStart, joined_run_hooks
from src.domain.project import ProjectExecutionSetting
from src.domain.user import PerformanceTier
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.write_world import REGISTRY, World, item

VIEW = ProjectView(slug=SLUG, project_type=toy.PACKAGE)
ROOT_ALONE = PromptParts(read_root="client/")             # a programme with no part to show
OUTLINE = [{"drill": "stand"}, {"drill": "heel walk"}]

def _project(template=toy.PACKAGE):
    session = SimpleNamespace(generation=0)
    return SimpleNamespace(slug=SLUG, template=template, session=session,
                           execution=ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE))


@pytest.fixture
async def world(kit_db):
    made = World(kit_db)
    await made.root()
    return made


async def _planned(world, unit="u1", outline=OUTLINE, text="", turn="t-plan", days=0):
    extra = {"text": text} if text else {}
    answer = await world.write("unit_plan", item("plan", kind="unit_plan", for_=unit, outline=outline, in_force=True,
                                                 why="correction: toy reason", **extra), run=world.run(turn, days=days))
    assert not answer.failed, answer.text


async def _parts(world, registry=REGISTRY, template=toy.PACKAGE):
    return await coaching_prompt_parts(registry, world.store)(USER, _project(template))


async def test_no_registered_type_gives_the_no_op_and_another_projects_type_costs_no_read(world):
    assert coaching_prompt_parts(CoachingRegistry.build([]), world.store) is no_prompt_parts
    world.kit.meter.take()
    assert await _parts(world, template="journal") == PromptParts() and world.kit.meter.take() == 0


async def test_a_project_with_no_programme_and_a_programme_with_no_unit_give_no_part(kit_db):
    world = World(kit_db)
    assert await _parts(world) == PromptParts()
    await world.root()
    assert await _parts(world) == ROOT_ALONE


async def test_a_programme_names_its_pages_root_from_its_first_day_and_a_project_without_one_does_not(kit_db):
    world = World(kit_db)
    assert (await _parts(world)).read_root == "" == (await _parts(world, template="journal")).read_root
    await world.root()
    assert (await _parts(world)).read_root == "client/"
    await _planned(world)
    assert (await _parts(world)).read_root == "client/"


async def test_joined_hooks_give_both_summaries_beside_the_block_and_one_that_never_asks_keeps_its_own():
    def pair(**answer):
        async def run_start(project, run):
            return RunStart(**answer)
        return ProjectRunHooks(run_start=run_start)
    first = pair(summary=("one",), summary_for=lambda holds: (f"one beside {holds[0]}",))
    start = await joined_run_hooks(first, pair(summary=("two",))).run_start(VIEW, SimpleNamespace(programme=None))
    assert start.summary == ("one", "two") and start.summary_beside(("x",)) == ("one beside x", "two")


async def test_a_unit_plan_in_force_puts_nothing_into_the_block_and_costs_it_no_read(world):
    await _planned(world, text="Final task: cross the yard on one leg.")
    world.kit.meter.take()
    assert await _parts(world) == ROOT_ALONE and world.kit.meter.take() == 1             # the root alone


async def test_a_root_that_cannot_be_read_raises_and_never_passes_for_a_project_without_pages(world, monkeypatch):
    async def down(*args, **kwargs):
        raise RuntimeError("the store is down")

    monkeypatch.setattr(world.store, "read_root", down)
    with pytest.raises(RuntimeError, match="the store is down"):
        await _parts(world)
