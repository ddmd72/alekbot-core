"""The plans and I7 rules a review round required (COACHING_PLATFORM_RFC §5.3.6, §5.3.1, §9; R1-R7 and R10-R19 of P14)."""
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


# ----------------------------------------------------------------------------- the third round (R16-R18 of P14)


async def _abandoned_then_checked(world, first=FRAME_A, second=FRAME_A):
    """plan-1's findings are never answered; the setting changes, and plan-2 passes its own check."""
    await world.write("plan", programme_item(first))
    await findings_in(world, "find-1", plan="plan-1")
    world.clock.day(1)
    await _moved_setting(world)
    await world.write("plan", programme_item(second), run=world.run("t-2", days=1))
    checked = _checks(world)[-1]["fields"]
    assert checked["plan"] == "plan-2"
    await findings_in(world, plan="plan-2", version=checked["version"], milestone=checked["milestone"])
    await world.write("plan", bind("plan-2"), run=world.run("t-3", days=1))
    assert await in_force(world) == "plan-2"
    world.clock.day(1)


@pytest.mark.parametrize("derived", ["plan-2", None])
async def test_r16_an_abandoned_versions_check_does_not_hold_a_revision_of_the_plan_checked_after_it(
        world, monkeypatch, derived):
    """Concept 4.5: a revision outside the milestones comes into force on the coach's write. plan-1 was given up for
    plan-2, which passed a later check; only plan-1 itself, or a version derived from it, still waits for its answers."""
    _toy_steps(monkeypatch, milestones=(), milestones_off=())
    await _abandoned_then_checked(world)
    extra = {"derived_from": derived} if derived else {}
    revised = await world.write("plan", programme_item(in_force=True, **extra), run=world.run("t-4", days=2))
    assert await in_force(world) == "plan-3", revised.text
    world.clock.day(1)
    await world.write("plan", programme_item(derived_from="plan-1", in_force=True), run=world.run("t-5", days=3))
    assert await in_force(world) == "plan-3"


async def test_r16_a_setting_check_left_open_in_one_frame_does_not_hold_the_next_frames_revisions(world, monkeypatch):
    _toy_steps(monkeypatch, milestones=(), milestones_off=())
    await _first_in_force(world)
    world.clock.day(1)
    await _moved_setting(world)
    await world.write("plan", programme_item(FRAME_A), run=world.run("t-2", days=1))              # plan-2, never answered
    await world.write("plan", programme_item(FRAME_B), run=world.run("t-3", days=1))
    await findings_in(world, plan="plan-3")
    await world.write("plan", bind("plan-3"), run=world.run("t-4", days=1))
    assert await in_force(world) == "plan-3"
    world.clock.day(1)
    revised = await world.write("plan", programme_item(FRAME_B, derived_from="plan-3", in_force=True),
                                run=world.run("t-5", days=2))
    assert await in_force(world) == "plan-4", revised.text


async def test_r16_a_frames_first_check_still_holds_after_another_frames_plan_passed_a_later_one(world, monkeypatch):
    """The other side of the rule: a setting change checked on another frame's plan says nothing about this frame's
    first plan."""
    _toy_steps(monkeypatch, milestones=(), milestones_off=())
    await world.write("plan", programme_item(FRAME_A))                                            # never answered
    await world.write("plan", programme_item(FRAME_B), run=world.run("t-2"))
    await findings_in(world, plan="plan-2")
    await world.write("plan", bind("plan-2"), run=world.run("t-3"))
    world.clock.day(1)
    await _moved_setting(world)
    await world.write("plan", programme_item(FRAME_B), run=world.run("t-4", days=1))
    await findings_in(world, plan="plan-3", version=2, milestone="setting_change")
    await world.write("plan", bind("plan-3"), run=world.run("t-5", days=1))
    assert await in_force(world) == "plan-3"
    world.clock.day(1)
    await world.write("plan", programme_item(FRAME_A, in_force=True), run=world.run("t-6", days=2))
    assert await in_force(world) == "plan-3"


async def test_r16_a_types_milestone_fires_again_though_an_abandoned_version_held_it(world, monkeypatch):
    from src.domain.coaching.api import Milestone
    from tests.unit.coaching.write_world import REGISTRY
    _toy_steps(monkeypatch, milestones=(Milestone("toy:moved", when="toy.moved", checks="programme_plan"),),
               milestones_off=())
    holds = {"now": True}
    monkeypatch.setitem(REGISTRY.entry(toy.PACKAGE).descriptor.predicates, "toy.moved", lambda facts: holds["now"])
    await _abandoned_then_checked(world)
    assert list(_checks(world)[0]["fields"]["held"]) == ["toy:moved"]
    queued = len(_checks(world))
    await world.write("plan", programme_item(derived_from="plan-2", in_force=True), run=world.run("t-4", days=2))
    assert len(_checks(world)) == queued + 1 and _checks(world)[-1]["fields"]["milestone"] == "toy:moved"
    assert await in_force(world) == "plan-2"


async def test_r17_the_summary_never_reads_a_log_from_its_start_for_the_plan_check(world, monkeypatch):
    """RFC 5.2.5: "No run re-reads the growing log"; `history` is "never on a run's path". The summary is built on
    every turn, so it settles the check from the projection and the findings since the check's own day."""
    from tests.unit.coaching.test_coaching_summary import _input
    await _first_in_force(world)
    world.clock.day(1)
    await world.write("plan", programme_item(derived_from="plan-1", in_force=True), run=world.run("t-2", days=1))
    assert await in_force(world) == "plan-2"
    calls = []
    for name in ("history", "plan_versions"):
        real = getattr(world.store, name)

        async def spy(*args, _name=name, _real=real, **kwargs):
            calls.append(_name)
            return await _real(*args, **kwargs)

        monkeypatch.setattr(world.store, name, spy)
    inp = await _input(world)
    assert calls == []
    assert inp.check is not None and "plan_check" in inp.facts.anchors["finding/"].by_step       # still answered


async def test_r18_findings_are_read_from_the_oldest_open_checks_own_day(world, monkeypatch):
    """A finding is written after its check opened: the days before hold only findings of checks already passed."""
    _toy_steps(monkeypatch, milestones=(), milestones_off=())
    await _first_in_force(world)
    world.clock.day(5)
    await _moved_setting(world, days=5)
    await world.write("plan", programme_item(), run=world.run("t-2", days=5))
    await findings_in(world, "find-1", plan="plan-2", version=2, milestone="setting_change")
    since, records_on = [], world.store.records_on

    async def spy(user_id, slug, kind, day):
        since.append(day)
        return await records_on(user_id, slug, kind, day)

    monkeypatch.setattr(world.store, "records_on", spy)
    answered = await world.write("plan_check", reject("find-1"), run=world.run("t-3", days=5))
    opened = next(v for v in _checks(world) if v["fields"]["plan"] == "plan-2")["on"]
    assert not answered.failed and [d.isoformat() for d in since] == [opened]


async def test_a_failed_checker_keeps_the_version_out_of_force_and_the_unit_under_check(world):
    """RFC 9 and concept 3.5: "the plan stays out of force (I7)"; sittings go on under the frame's first check."""
    from tests.support.coaching_store_kit import value
    await world.write("plan", programme_item())
    stamp = value("val-f", "plan_check", {"status": "failed", "plan": "plan-1", "version": 1, "milestone": "first_plan",
                                          "failures": 1}, by="plan_check")
    now = world.clock()
    await world.kit.append(replace(stamp, envelope=replace(stamp.envelope, on=now.date(), at=now)))
    await world.write("plan", bind("plan-1"), run=world.run("t-2"))
    assert await in_force(world) is None
    await world.write("unit_plan", item("plan", for_="u1", **UNIT), run=world.run("t-3"))
    assert (await world.current("unit_plan")).fields["under_check"] == 1


async def test_a_passed_check_asks_nothing_more_of_a_later_version_derived_from_its_plan(world):
    """One pass per milestone: the accepted finding was taken in by the version that passed."""
    await _accepted(world)
    await world.write("plan", programme_item(derived_from="plan-1", in_force=True, cites=["find-1"]),
                      run=world.run("t-2"))
    assert await in_force(world) == "plan-2"
    world.clock.day(1)
    await world.write("plan", programme_item(derived_from="plan-1", in_force=True), run=world.run("t-3", days=1))
    assert await in_force(world) == "plan-3"


async def test_a_plan_that_came_into_force_after_the_read_is_read_again(world, monkeypatch):
    """RFC 9: the loser re-reads, for a plan in force as for the check."""
    await world.write("plan", programme_item())
    await findings_in(world)
    read, reads = world.writes._reads.read, []

    async def another_run_binds_after_the_first_read(*args, **kwargs):
        pre = await read(*args, **kwargs)
        reads.append(True)
        if len(reads) == 1:
            await world.write("plan", bind("plan-1"), run=world.run("t-2"))
        return pre

    monkeypatch.setattr(world.writes._reads, "read", another_run_binds_after_the_first_read)
    answer = await world.write("review", programme_item(derived_from="plan-1"), run=world.run("t-3"))
    assert not answer.failed and len(reads) == 3                # the item, the other run's bind, the item again


# ----------------------------------------------------------------------------- the fourth round (R19 of P14)


async def _given_up_with_a_second_version(world, monkeypatch, **extra):
    """plan-1's findings are never answered; plan-2 is saved while its check holds the frame; the setting changes, and
    plan-3 passes its own check, which releases plan-1's for versions written after it."""
    _toy_steps(monkeypatch, milestones=(), milestones_off=())
    await world.write("plan", programme_item())
    await findings_in(world, "find-1")
    await world.write("plan", programme_item(text="toy second version", **extra), run=world.run("t-2"))
    world.clock.day(1)
    await _moved_setting(world)
    await world.write("plan", programme_item(), run=world.run("t-3", days=1))
    await findings_in(world, plan="plan-3", version=3, milestone="setting_change")
    await world.write("plan", bind("plan-3"), run=world.run("t-4", days=1))
    assert await in_force(world) == "plan-3"
    world.clock.day(1)


async def test_r19_a_version_that_descends_from_an_abandoned_one_through_another_stays_gated_by_its_check(
        world, monkeypatch):
    """The parent rule at any depth: plan-4 comes from plan-2, which comes from plan-1 with its findings unanswered."""
    await _given_up_with_a_second_version(world, monkeypatch, derived_from="plan-1")
    await world.write("plan", programme_item(derived_from="plan-2", in_force=True), run=world.run("t-5", days=2))
    assert await in_force(world) == "plan-3"


async def test_r19_a_version_saved_before_the_releasing_check_stays_held(world, monkeypatch):
    """A later check that passed says nothing about a version written before it and held until then."""
    await _given_up_with_a_second_version(world, monkeypatch)
    await world.write("plan", bind("plan-2"), run=world.run("t-5", days=2))
    assert await in_force(world) == "plan-3"


async def test_a_version_not_seen_by_a_check_that_passed_comes_into_force_on_the_coachs_write(world):
    """Concept 4.5 and §5.3.6 item 2: one pass per milestone. plan-2, saved beside plan-1 while the first plan's check
    was open, is no milestone version: the check holds it until plan-1 passes, and no longer."""
    await world.write("plan", programme_item())
    await world.write("plan", programme_item(text="toy second version", in_force=True), run=world.run("t-2"))
    assert await in_force(world) is None
    await findings_in(world)
    await world.write("plan", bind("plan-1"), run=world.run("t-3"))
    world.clock.day(1)
    await world.write("plan", bind("plan-2"), run=world.run("t-4", days=1))
    assert await in_force(world) == "plan-2"


async def test_a_first_unit_of_a_frame_whose_open_check_was_released_carries_no_mark(world, monkeypatch):
    """`frame_check` reads the release as of the unit plan's own instant: frame A's first check was given up for
    plan-2, which passed a later one, so A's next unit runs under no check though B's plan is the one in force."""
    _toy_steps(monkeypatch, milestones=(), milestones_off=())
    await _abandoned_then_checked(world)
    await world.write("plan", programme_item(FRAME_B), run=world.run("t-4", days=2))
    await findings_in(world, plan="plan-3")
    await world.write("plan", bind("plan-3"), run=world.run("t-5", days=2))
    assert await in_force(world) == "plan-3"
    await world.write("goals", item("set", attribute="frame", value=FRAME_A), run=world.run("t-6", days=2))
    await world.write("unit_plan", item("plan", for_="u1", **UNIT), run=world.run("t-7", days=2))
    assert "under_check" not in (await world.current("unit_plan")).fields


async def test_another_frames_first_check_releases_no_setting_check_of_this_frame(world, monkeypatch):
    """The next frame's first plan covers only that frame: a new version here still waits for the setting's check."""
    _toy_steps(monkeypatch, milestones=(), milestones_off=())
    await _first_in_force(world)
    world.clock.day(1)
    await _moved_setting(world)
    await world.write("plan", programme_item(FRAME_A), run=world.run("t-2", days=1))              # plan-2, never answered
    await world.write("plan", programme_item(FRAME_B), run=world.run("t-3", days=1))
    await findings_in(world, plan="plan-3")
    await world.write("plan", bind("plan-3"), run=world.run("t-4", days=1))
    world.clock.day(1)
    await world.write("plan", programme_item(FRAME_A, in_force=True), run=world.run("t-5", days=2))
    assert await in_force(world) == "plan-3"


async def test_an_older_open_checks_findings_are_read_beside_a_newer_ones(world):
    """A finding left unread would count as answered: the older check's version would pass it."""
    await world.write("plan", programme_item(FRAME_A))
    await findings_in(world, "find-1", plan="plan-1")
    world.clock.day(3)
    await world.write("plan", programme_item(FRAME_B), run=world.run("t-2", days=3))
    held = await world.write("plan", bind("plan-1"), run=world.run("t-3", days=3))
    assert "find-1" in held.text and await in_force(world) is None
