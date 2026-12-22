"""The plans and I7 rules a review round required (COACHING_PLATFORM_RFC §5.3.6, §5.3.1, §9; R1-R7 of P14)."""
import pytest
from dataclasses import replace
from tests.fixtures.coaching_types import toy
from tests.unit.coaching.test_coaching_write_service import (FRAME_A, FRAME_B, _checks, _first_in_force, _toy_steps)
from tests.unit.coaching.write_world import World, findings_in, item, programme_item

pytestmark = pytest.mark.asyncio
UNIT = {"kind": "unit_plan", "outline": [{"drill": "toy stand"}], "in_force": True}


@pytest.fixture
async def world(kit_db):
    w = World(kit_db)
    await w.root()
    return w


def bind(plan, **kw):
    return item("set", attribute="programme_plan", value=plan, **kw)


async def in_force(world):
    value = await world.current("programme_plan")
    return value.fields["plan"] if value else None


async def test_r1_an_unchecked_first_plan_stays_gated_after_another_frames_plan_binds(world):
    await world.write("plan", programme_item(FRAME_A))
    await world.write("plan", programme_item(FRAME_B), run=world.run("t-2"))
    await findings_in(world, plan="plan-2")
    await world.write("plan", bind("plan-2"), run=world.run("t-3"))
    world.clock.day(1)
    await world.write("plan", bind("plan-1"), run=world.run("t-4", days=1))
    assert await in_force(world) == "plan-2"


async def test_r1_a_unit_plans_check_never_replaces_an_open_programme_plan_check(world, monkeypatch):
    from src.domain.coaching.api import Milestone
    _toy_steps(monkeypatch, milestones=(Milestone("toy:first_block", when="toy.always", checks="unit_plan"),),
               milestones_off=())
    await _first_in_force(world)
    world.clock.day(1)
    await world.write("review", item("set", attribute="setting", value="toy:park"), run=world.run("t-2", days=1))
    await world.write("plan", programme_item(), run=world.run("t-3", days=1))
    await world.write("unit_plan", item("plan", for_="u1", **UNIT), run=world.run("t-4", days=1))
    await world.write("plan", bind("plan-2"), run=world.run("t-5", days=1))
    assert await in_force(world) == "plan-1"


async def test_r1_a_routine_revision_of_the_plan_in_force_is_not_held_by_another_frames_first_check(world):
    await _first_in_force(world)
    world.clock.day(1)
    await world.write("plan", programme_item(FRAME_B), run=world.run("t-2", days=1))
    await world.write("plan", programme_item(FRAME_A, derived_from="plan-1", in_force=True),
                      run=world.run("t-3", days=1))
    assert await in_force(world) == "plan-3"


async def test_r2_a_setting_written_with_its_value_unchanged_is_no_milestone(world, monkeypatch):
    _toy_steps(monkeypatch, milestones=(), milestones_off=())
    await world.write("goals", item("set", attribute="setting", value="toy:home"))
    await _first_in_force(world)
    world.clock.day(1)
    await world.write("review", item("set", attribute="setting", value="toy:home"), run=world.run("t-2", days=1))
    await world.write("plan", programme_item(), run=world.run("t-3", days=1))
    assert len(_checks(world)) == 2


async def test_r2_a_setting_change_before_the_first_plan_binds_is_a_milestone(world, monkeypatch):
    _toy_steps(monkeypatch, milestones=(), milestones_off=())
    await world.write("plan", programme_item())
    await findings_in(world)
    world.clock.day(1)
    await world.write("review", item("set", attribute="setting", value="toy:park"), run=world.run("t-2", days=1))
    await world.write("plan", programme_item(derived_from="plan-1", in_force=True), run=world.run("t-3", days=1))
    assert await in_force(world) is None and _checks(world)[-1]["fields"]["milestone"] == "setting_change"


async def test_r3_a_types_milestone_that_begins_to_hold_during_an_open_check_gets_its_own(world, monkeypatch):
    from src.domain.coaching.api import Milestone
    from tests.unit.coaching.write_world import REGISTRY
    _toy_steps(monkeypatch, milestones=(Milestone("toy:moved", when="toy.moved", checks="programme_plan"),))
    holds = {"now": False}
    monkeypatch.setitem(REGISTRY.entry(toy.PACKAGE).descriptor.predicates, "toy.moved", lambda facts: holds["now"])
    await world.write("plan", programme_item())
    await findings_in(world)
    holds["now"] = True
    await world.write("plan", programme_item(derived_from="plan-1"), run=world.run("t-2"))
    assert _checks(world)[-1]["fields"]["milestone"] == "toy:moved"


async def _accepted(world):
    await world.write("plan", programme_item())
    await findings_in(world, "find-1")
    await world.write("plan_check", item("set", attribute="finding", key="find-1", value="accepted"))


async def test_r4_the_same_plan_sent_again_with_the_missing_cite_is_a_new_write(world):
    await _accepted(world)
    run = world.run("t-2")
    await world.write("plan", programme_item(derived_from="plan-1", in_force=True), run=run)
    await world.write("plan", programme_item(derived_from="plan-1", in_force=True, cites=["find-1"]), run=run)
    assert await in_force(world) == "plan-3"


async def test_r5_an_accepted_finding_cited_by_attribute_and_key_counts_as_cited(world):
    await _accepted(world)
    await world.write("plan", programme_item(derived_from="plan-1", in_force=True, cites=["finding:find-1"]),
                      run=world.run("t-2"))
    assert await in_force(world) == "plan-2"


async def test_r6_codes_end_of_the_mark_is_no_first_value_of_the_coachs_step(world):
    await world.write("plan", programme_item())
    await world.write("unit_plan", item("plan", for_="u1", **UNIT))
    await findings_in(world)
    answer = await world.write("review", bind("plan-1"), item("plan", for_="u2", **UNIT), run=world.run("t-2"))
    assert not answer.failed, answer.text


async def test_r7_a_check_that_changed_in_between_is_read_again_by_code(world, monkeypatch):
    from tests.support.coaching_store_kit import value
    await world.write("plan", programme_item())
    read, landed = world.writes._reads.read, []

    async def the_findings_land_after_the_first_read(*args, **kwargs):
        pre = await read(*args, **kwargs)
        if not landed:
            landed.append(True)
            await findings_in(world)
        return pre

    monkeypatch.setattr(world.writes._reads, "read", the_findings_land_after_the_first_read)
    await world.write("plan", bind("plan-1"), run=world.run("t-2"))
    assert await in_force(world) == "plan-1"
