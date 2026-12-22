"""The plans and I7 rules a review round required (COACHING_PLATFORM_RFC §5.3.6, §5.3.1, §9; R1-R7 and R10-R15 of P14)."""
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


# ----------------------------------------------------------------------------- the second round (R10-R15 of P14)


def _always(monkeypatch, checks="unit_plan"):
    from src.domain.coaching.api import Milestone
    _toy_steps(monkeypatch, milestones=(Milestone("toy:first_block", when="toy.always", checks=checks),),
               milestones_off=())


async def _moved_setting(world, turn="t-m", days=1):
    moved = await world.write("review", item("set", attribute="setting", value="toy:park"),
                              run=world.run(turn, days=days))
    assert not moved.failed, moved.text


def reject(finding):
    return item("set", attribute="finding", key=finding, value="rejected")


async def test_r10_the_findings_of_an_open_check_are_answered_after_another_frames_check_arrives(world):
    """§5.3.6 item 4: a version waits for the answers to its own findings, so those stay answerable while its check is
    open, whichever check wrote the latest record."""
    await world.write("plan", programme_item(FRAME_A))
    await findings_in(world, "find-1", plan="plan-1")
    await world.write("plan", programme_item(FRAME_B), run=world.run("t-2"))
    await findings_in(world, "find-2", plan="plan-2")
    answered = await world.write("plan_check", reject("find-1"), run=world.run("t-3"))
    assert not answered.failed, answered.text
    await world.write("plan", bind("plan-1"), run=world.run("t-4"))
    assert await in_force(world) == "plan-1"


async def test_r10_the_findings_of_a_programme_plan_are_answered_after_a_unit_plans_check_is_queued(world, monkeypatch):
    _always(monkeypatch)
    await _first_in_force(world)
    world.clock.day(1)
    await _moved_setting(world)
    await world.write("plan", programme_item(), run=world.run("t-2", days=1))
    await findings_in(world, "find-1", plan="plan-2", version=2, milestone="setting_change")
    await world.write("unit_plan", item("plan", for_="u1", **UNIT), run=world.run("t-3", days=1))
    assert _checks(world)[-1]["fields"]["plan"] == "plan-3"
    answered = await world.write("plan_check", reject("find-1"), run=world.run("t-4", days=1))
    assert not answered.failed, answered.text


async def _old_plan_set_again(world):
    """plan-2 waits for its check at the setting's change; the coach sets the checked plan-1 in force again."""
    await _first_in_force(world)
    world.clock.day(1)
    await _moved_setting(world)
    await world.write("plan", programme_item(), run=world.run("t-2", days=1))
    again = await world.write("plan", bind("plan-1"), run=world.run("t-3", days=1))
    assert not again.failed and await in_force(world) == "plan-1"
    world.clock.day(1)


@pytest.mark.parametrize("derived", ["plan-2", None])
async def test_r11_a_checked_plan_set_again_does_not_pass_the_check_of_another_version(world, monkeypatch, derived):
    """A check is passed by the version it checked or one derived from it, not by whatever came into force later."""
    _toy_steps(monkeypatch, milestones=(), milestones_off=())
    await _old_plan_set_again(world)
    extra = {"derived_from": derived} if derived else {}
    await world.write("plan", programme_item(in_force=True, **extra), run=world.run("t-4", days=2))
    assert await in_force(world) == "plan-1"


async def test_r11_a_checked_plan_set_again_after_a_setting_change_leaves_the_next_version_a_milestone(
        world, monkeypatch):
    """§5.3.6 item 2: the first version saved after the trigger is queued; setting an old one again saves none."""
    _toy_steps(monkeypatch, milestones=(), milestones_off=())
    await _first_in_force(world)
    world.clock.day(1)
    await _moved_setting(world)
    await world.write("plan", bind("plan-1"), run=world.run("t-2", days=1))
    world.clock.day(1)
    await world.write("plan", programme_item(derived_from="plan-1", in_force=True), run=world.run("t-3", days=2))
    assert _checks(world)[-1]["fields"]["milestone"] == "setting_change" and await in_force(world) == "plan-1"


async def test_r11_the_summary_keeps_an_open_checks_findings_when_another_frames_plan_binds(world):
    from tests.unit.coaching.test_coaching_summary import _input
    await world.write("plan", programme_item(FRAME_B))
    await findings_in(world, plan="plan-1")
    await world.write("plan", programme_item(FRAME_A), run=world.run("t-2"))
    await world.write("plan", bind("plan-1"), run=world.run("t-3"))
    await findings_in(world, "find-1", plan="plan-2")
    inp = await _input(world)
    assert [f.envelope.id for f in inp.check.findings] == ["find-1"]
    assert "finding/" not in inp.facts.anchors                      # an open finding: plan_check has no exit yet


async def test_r12_a_version_derived_from_another_frames_checked_plan_waits_for_its_own_frames_check(world):
    await world.write("plan", programme_item(FRAME_A))
    await findings_in(world)
    await world.write("plan", programme_item(FRAME_B), run=world.run("t-2"))
    await world.write("plan", programme_item(FRAME_B, derived_from="plan-1", in_force=True), run=world.run("t-3"))
    assert await in_force(world) is None


async def test_r12_a_version_derived_from_an_older_milestones_version_waits_for_the_newest_open_check(
        world, monkeypatch):
    """One pass per milestone: a version derived from one checked before the setting changed has not passed the check
    of that change."""
    _toy_steps(monkeypatch, milestones=(), milestones_off=())
    await world.write("plan", programme_item())
    await findings_in(world)
    world.clock.day(1)
    await _moved_setting(world)
    await world.write("plan", programme_item(), run=world.run("t-2", days=1))
    await world.write("plan", programme_item(derived_from="plan-1", in_force=True), run=world.run("t-3", days=1))
    assert await in_force(world) is None


async def test_r12_a_unit_plan_that_names_the_programme_plan_as_its_source_runs_under_check(world):
    await world.write("plan", programme_item())
    await world.write("unit_plan", item("plan", for_="u1", derived_from="plan-1", **UNIT))
    marked = await world.current("unit_plan")
    assert marked is not None and marked.fields["under_check"] == 1


async def _unit_twice(world, days=1):
    await world.write("unit_plan", item("plan", for_="u1", **UNIT), run=world.run("t-u1", days=days))
    marked = await world.current("unit_plan")
    world.clock.day(1)
    await world.write("unit_plan", item("plan", for_="u2", **UNIT), run=world.run("t-u2", days=days + 1))
    return marked.fields.get("under_check"), (await world.current("unit")).fields["id"]


async def test_r13_the_first_unit_of_a_second_frame_runs_under_that_frames_first_check(world):
    """§5.3.6 item 5 is about a frame's first plan: the former frame's plan in force does not lift it."""
    await _first_in_force(world)
    world.clock.day(1)
    await world.write("goals", item("set", attribute="frame", value=FRAME_B), run=world.run("t-2", days=1))
    await world.write("plan", programme_item(FRAME_B), run=world.run("t-3", days=1))
    assert await _unit_twice(world) == (1, "u1")


async def test_r13_a_plan_line_of_a_second_frame_is_read_against_that_frames_newest_plan(world):
    await _first_in_force(world)
    world.clock.day(1)
    await world.write("goals", item("set", attribute="frame", value=FRAME_B), run=world.run("t-2", days=1))
    await world.write("plan", programme_item(FRAME_B), run=world.run("t-3", days=1))
    await world.write("plan", item("note", topic="lines", text="toy note on the line", about=["u1"]),
                      run=world.run("t-4", days=1))
    assert world.raw("coaching_notes")["note-1"]["about"] == ["u1@v1=plan-2"]


async def test_r13_a_setting_change_before_the_first_plan_binds_keeps_the_first_unit_under_check(world, monkeypatch):
    _toy_steps(monkeypatch, milestones=(), milestones_off=())
    await world.write("plan", programme_item())
    world.clock.day(1)
    await _moved_setting(world)
    await world.write("plan", programme_item(), run=world.run("t-2", days=1))
    assert _checks(world)[-1]["fields"]["milestone"] == "setting_change"
    assert await _unit_twice(world) == (2, "u1")


async def test_r14_a_types_milestone_that_holds_again_after_its_check_was_passed_is_checked_again(world, monkeypatch):
    """A predicate states a cause since the plan in force (concept: "level certified moved"); a second cause months
    later is a new milestone."""
    from src.domain.coaching.api import Milestone
    from tests.unit.coaching.write_world import REGISTRY
    _toy_steps(monkeypatch, milestones=(Milestone("toy:moved", when="toy.moved", checks="programme_plan"),))
    holds = {"now": False}
    monkeypatch.setitem(REGISTRY.entry(toy.PACKAGE).descriptor.predicates, "toy.moved", lambda facts: holds["now"])
    await _first_in_force(world)
    holds["now"] = True
    await world.write("plan", programme_item(), run=world.run("t-2"))
    await findings_in(world, plan="plan-2", version=2, milestone="toy:moved")
    world.clock.day(1)
    await world.write("plan", bind("plan-2"), run=world.run("t-3", days=1))
    assert await in_force(world) == "plan-2"
    holds["now"] = False
    world.clock.day(1)
    await world.write("plan", programme_item(derived_from="plan-2", in_force=True), run=world.run("t-4", days=2))
    assert await in_force(world) == "plan-3"
    holds["now"] = True
    world.clock.day(1)
    await world.write("plan", programme_item(derived_from="plan-3", in_force=True), run=world.run("t-5", days=3))
    assert _checks(world)[-1]["fields"]["plan"] == "plan-4" and await in_force(world) == "plan-3"
