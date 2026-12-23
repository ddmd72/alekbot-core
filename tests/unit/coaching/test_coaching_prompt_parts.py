"""The kernel's part of the project block and what the summary says of an older block (COACHING_PLATFORM_RFC §5.3.4,
§5.7 hook 7), as composition builds both, over the store kit and the toy type, whose subject is balance drills: a unit's
plan in force stands in the block whole for any type, a section of the type's beside it, and the summary ends with what
is newer than the block holds. Every value is invented."""
import re
from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from src.composition.coaching_setup import coaching_prompt_parts, coaching_run_hooks
from src.domain.coaching import validation
from src.domain.coaching.extension.boxes import NamedThings
from src.domain.coaching.extension.views import PromptSection, PromptView
from src.domain.coaching.names import PlanKind, RecordKind
from src.domain.coaching.prompt_block import UNIT_ENDED, UNIT_PLAN_ABOUT, UNIT_PLAN_PART
from src.domain.coaching.records import PlanRecord
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.validation import TypeAssets, descriptor_problems
from src.domain.coaching_hooks import ProjectRun, ProjectView, PromptPart, PromptParts, no_prompt_parts
from src.domain.coaching_hooks import ProjectRunHooks, RunStart, joined_run_hooks
from src.domain.moment_vocabulary import MODES
from src.domain.project import ProjectExecutionSetting
from src.domain.project_prompt import render_project_block
from src.domain.subproject import Subproject
from src.domain.turn_identity import TURN_ID_CONTEXT_KEY
from src.domain.user import PerformanceTier
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER, env, value
from tests.unit.coaching.test_coaching_page_reads import _copied
from tests.unit.coaching.write_world import REGISTRY, Clock, World, item

VIEW = ProjectView(slug=SLUG, project_type=toy.PACKAGE)
ROOT_ALONE = PromptParts(read_root="client/")             # a programme with no part to show
OUTLINE = [{"drill": "stand"}, {"drill": "heel walk"}]
SECTION = PromptSection(
    "toy_drills", "the drills of this grade",
    holds=lambda facts: f"grade-{facts.value('toy:level').fields['grade']:g}" if facts.value("toy:level") else "",
    parts=lambda facts, held: tuple(name for name in held if name == "drills-left"),
    render=lambda facts, parts: "\n".join(f"- {r['id']}" for r in parts.get("drills-left", ())),
    newer=lambda facts: f"The drills of grade {facts.value('toy:level').fields['grade']:g} are on sides.md.")
HELD = replace(toy.BOXES[0], named=NamedThings(addresses=lambda facts: "client/gear.md"))
TYPED = replace(toy.descriptor(), boxes=(HELD, *toy.BOXES[1:]), views=replace(toy.VIEWS, prompt=PromptView(
    attributes=("toy:level",), sections=(SECTION,))))
SECTIONED = CoachingRegistry.build([TypeRegistration(TYPED, assets=TypeAssets(toy.SKILLS, toy.TEXTS))])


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


async def _notice(world, holds, registry=REGISTRY):
    hooks = coaching_run_hooks(registry, world.store, {toy.PACKAGE: world.services}, clock=Clock())
    run = ProjectRun(user_id=USER, owner_present=True, context={
        TURN_ID_CONTEXT_KEY: "slack:ev-9", "current_message_parts": [SimpleNamespace(text="Toy answer one.")]},
        zone="Europe/Berlin", run_origin="chat", generation=0)
    start = await hooks.run_start(VIEW, run)
    [plain], [beside] = start.summary, start.summary_beside(holds)
    assert beside == plain or beside.startswith(plain + "\n")         # the summary itself, with last lines of its own
    return beside[len(plain) + 1:]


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


async def test_the_unit_plan_in_force_is_in_the_block_whole_with_its_page_and_every_line(world):
    await world.kit.append(
        PlanRecord(envelope=env("plan-90", RecordKind.PLAN, by="plan"), plan_kind="programme_plan", for_="programme",
                   version=1, outline=({"id": "u1", "what": "Standing on one leg"},)),
        value("val-90", "programme_plan", {"plan": "plan-90", "version": 1}, by="plan"))
    await _planned(world, text="Final task: cross the yard on one leg.\n\nSuccess: no foot down.")
    found = await _parts(world)
    [part] = found.parts
    assert (part.name, part.about) == ("unit_plan", UNIT_PLAN_ABOUT)
    assert part.text.split("\n") == [
        'u1 "Standing on one leg" · version 1, 2027-03-08 · page: client/plans/unit_plan-u1-v1.md',
        "Final task: cross the yard on one leg.", "Success: no foot down.",
        "u1:l1 · drill: stand", "u1:l2 · drill: heel walk",
        "What the client answered with an id: grep it in client/evidence/."]
    page = await world.store.plans(USER, SLUG, PlanKind.UNIT_PLAN, "u1")
    assert found.holds == (f"unit_plan={page.records[0].envelope.id}",)


async def test_a_block_that_holds_the_plan_in_force_gets_the_plain_summary(world):
    await _planned(world)
    assert await _notice(world, (await _parts(world)).holds) == ""


async def test_a_newer_version_is_named_with_its_page_in_one_line(world):
    await _planned(world)
    holds = (await _parts(world)).holds
    await _planned(world, outline=[{"drill": "hop", "what": "Hop on the spot"}, {"drill": "stand"}], turn="t-2", days=1)
    [moved] = (await _notice(world, holds)).split("\n")
    assert "is no longer the one in force" in moved and "u1, version 2" in moved
    assert "client/plans/unit_plan-u1-v2.md" in moved
    # The fold builds the next block from the version in force, and the notice is gone.
    rebuilt = await _parts(world)
    assert "version 2" in rebuilt.parts[0].text and "Hop on the spot" in rebuilt.parts[0].text
    assert await _notice(world, rebuilt.holds) == ""


async def test_another_unit_in_force_is_named_too_and_a_plan_the_block_never_held_says_so(world):
    await _planned(world)
    first = (await _parts(world)).holds
    came = await _notice(world, ())
    assert came.startswith("Your instructions do not hold the unit plan in force: u1, version 1, whole in ")
    await _planned(world, unit="u2", outline=[{"drill": "hop"}], turn="t-2", days=1)
    text = await _notice(world, first)
    assert "u2, version 1, whole in client/plans/unit_plan-u2-v1.md" in text


async def test_a_unit_that_ended_is_in_no_new_block_and_a_block_that_holds_its_plan_is_told_so(world):
    await _planned(world)
    holds = (await _parts(world)).holds
    answer = await world.write("unit_end", item("set", attribute="unit_result", fields={"result": "met"}),
                               run=world.run("t-2"))
    assert not answer.failed, answer.text
    assert await _notice(world, holds) == UNIT_ENDED
    assert await _parts(world) == ROOT_ALONE and await _notice(world, ()) == ""


async def test_a_types_section_shows_the_parts_it_chose_from_the_copy_in_force(world):
    assert descriptor_problems(TYPED, TypeAssets(toy.SKILLS, toy.TEXTS)) == ()
    await _copied(world, **{"drills-left": ({"id": "D1"}, {"id": "D2"}), "drills-right": ({"id": "D9"},)})
    assert await _parts(world, SECTIONED) == ROOT_ALONE                  # no grade yet: the section has no state
    await world.kit.append(value("val-91", "toy:level", {"grade": 3}))
    found = await _parts(world, SECTIONED)
    assert found == PromptParts((PromptPart("toy_drills", "the drills of this grade", "- D1\n- D2"),),
                                ("toy_drills=grade-3",), "client/")
    await _planned(world)
    both = await _parts(world, SECTIONED)
    assert [p.name for p in both.parts] == ["unit_plan", "toy_drills"]
    assert both.parts[0].text.endswith("Where an id is explained: client/gear.md. "
                                       "What the client answered with an id: grep it in client/evidence/.")


async def test_a_state_with_nothing_to_show_is_held_so_that_the_coach_is_not_told_of_it(world):
    await world.kit.append(value("val-91", "toy:level", {"grade": 3}))
    found = await _parts(world, SECTIONED)
    assert found == PromptParts((), ("toy_drills=grade-3",), "client/") and await _notice(world, found.holds, SECTIONED) == ""


async def test_a_sections_new_state_is_told_by_the_type_after_the_plans(world):
    await world.kit.append(value("val-91", "toy:level", {"grade": 3}))
    holds = (await _parts(world, SECTIONED)).holds
    await world.kit.append(value("val-92", "toy:level", {"grade": 4}, minute=1, supersedes="val-91"))
    assert await _notice(world, holds, SECTIONED) == "The drills of grade 4 are on sides.md."
    await _planned(world)
    text = await _notice(world, holds, SECTIONED)
    assert text.startswith("Your instructions do not hold the unit plan in force") and text.endswith("\nThe drills of grade 4 are on sides.md.")


@pytest.mark.parametrize("read", ["read_root", "read_projection", "plans", "read_pack_part"])
async def test_a_failed_read_raises_and_never_gives_a_block_without_the_part(world, monkeypatch, read):
    await _copied(world, **{"drills-left": ({"id": "D1"},)})
    await world.kit.append(value("val-91", "toy:level", {"grade": 3}))
    await _planned(world)

    async def down(*args, **kwargs):
        raise RuntimeError("the store is down")

    with monkeypatch.context() as patched:
        patched.setattr(world.store, read, down)
        with pytest.raises(RuntimeError, match="the store is down"):
            await _parts(world, SECTIONED)
    assert len((await _parts(world, SECTIONED)).parts) == 2


async def test_joined_hooks_give_both_summaries_beside_the_block_and_one_that_never_asks_keeps_its_own():
    def pair(**answer):
        async def run_start(project, run):
            return RunStart(**answer)
        return ProjectRunHooks(run_start=run_start)
    first = pair(summary=("one",), summary_for=lambda holds: (f"one beside {holds[0]}",))
    start = await joined_run_hooks(first, pair(summary=("two",))).run_start(VIEW, SimpleNamespace(programme=None))
    assert start.summary == ("one", "two") and start.summary_beside(("x",)) == ("one beside x", "two")


def test_the_keys_no_section_may_take_are_those_of_a_block_with_every_input():
    shed = Subproject(id="S1", title="Garden shed", template="journal", description="The shed by the fence",
                      created_at=datetime(2026, 11, 2, tzinfo=timezone.utc), generation=0, proposal=None)
    block = render_project_block("demo-project", "Keep the log.", "Answer in short lines.", "Topic alpha: open", "n0nce1234",
                                 generation=0, recent_log="## Session 2026-11-01\n\n- line", title="Demo",
                                 aliases=("the demo",), mode=next(iter(MODES)), subprojects=[shed],
                                 parts=(PromptPart("toy_part", "what the toy says", "- one"),))
    keys = set(re.findall(r"^    ([a-z][a-z_]*):(?: |$)", block, re.M))
    commented = set(re.findall(r"^    // ([a-z][a-z_]*): ", block, re.M))
    assert (keys | commented) - {"toy_part"} == validation._BLOCK_KEYS - {UNIT_PLAN_PART}


@pytest.mark.parametrize("view, problem", [
    (PromptView(attributes=("toy:mood",)), "reads 'toy:mood', no attribute with one document"),
    (PromptView(attributes=("toy:skill_label",)), "reads 'toy:skill_label', no attribute with one document"),
    (PromptView(sections=(replace(SECTION, id="rules"),)), "section 'rules' is no free key"),
    (PromptView(sections=(replace(SECTION, id="unit_plan"),)), "section 'unit_plan' is no free key"),
    (PromptView(sections=(replace(SECTION, id="Toy list"),)), "section 'Toy list' is no free key"),
    (PromptView(sections=(replace(SECTION, about="one\ntwo"),)), "what it is for is one line"),
    (PromptView(sections=(SECTION, SECTION)), "section 'toy_drills' is declared twice"),
])
def test_startup_refuses_a_prompt_view_the_block_cannot_carry(view, problem):
    descriptor = replace(TYPED, views=replace(TYPED.views, prompt=view))
    problems = descriptor_problems(descriptor, TypeAssets(toy.SKILLS, toy.TEXTS))
    assert any(p.startswith("prompt: ") and problem in p for p in problems), problems


