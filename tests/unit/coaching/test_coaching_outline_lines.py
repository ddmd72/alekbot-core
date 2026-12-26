"""An outline whose entries point at the lines of an earlier version (`domain/coaching/outline.py`, COACHING_PLATFORM_RFC
§5.3.1), through the write tool over the store kit with the toy type: what is stored, what is refused and with which words,
the plan check's gate, a turn run again, and a sitting that stays open while its plan is changed. Every value is invented."""
from dataclasses import replace

import pytest

from src.domain.coaching.api import Milestone
from src.domain.coaching.names import Outcome
from src.domain.coaching.outline import points
from tests.support.coaching_store_kit import value as kit_value
from tests.unit.coaching.test_coaching_sitting_service import YES, CoverWorld
from tests.unit.coaching.test_coaching_write_service import FRAME_A, _toy_steps
from tests.unit.coaching.write_world import World, findings_in, item

ONE, TWO, THREE = ({"what": f"toy line {n}", "drill": f"toy drill {n}", "own": f"toy note {n}"} for n in ("one", "two", "three"))


@pytest.fixture
async def world(kit_db):
    made = World(kit_db)
    await made.root()
    return made


def _plan(outline, why="toy reason", **args):
    return item("plan", why, **{"kind": "unit_plan", "for_": "u1", "outline": outline, "in_force": True, **args})


async def _first(world, **args):
    saved = await world.write("unit_plan", _plan([ONE, TWO, THREE], text="toy prose", **args), run=world.run("t-first"))
    assert not saved.failed, saved.text


async def _change(world, outline, turn="t-2", attempt=1, days=0, **args):
    return await world.write("unit_plan", _plan(outline, **{"derived_from": "plan-1", **args}),
                             run=world.run(turn, attempt=attempt, days=days))


def _stored(world, plan):
    return world.raw("coaching_plans")[plan]


# ----------------------------------------------------------------------------- what is stored


async def test_an_entry_keeps_a_line_changes_it_or_is_a_new_one_and_the_version_is_stored_whole(world):
    await _first(world)
    new = {"what": "toy line four", "drill": "toy drill four"}
    saved = await _change(world, [{"line": 3}, new, {"line": 1, "drill": "toy drill anew", "own": None}])
    assert not saved.failed, saved.text
    plan = _stored(world, "plan-2")
    assert plan["outline"] == [THREE, new, {"what": "toy line one", "drill": "toy drill anew"}]
    assert (plan["text"], plan["derived_from"], plan["version"]) == ("toy prose", "plan-1", 2)
    assert dict((await world.current("unit_plan")).fields) == {"plan": "plan-2", "version": 2}
    assert world.raw("coaching_current")["_pointer"]["line"] == "u1:l1"


@pytest.mark.parametrize("named", [2, 2.0, "2", " 2 ", "u1:l2"])
async def test_a_line_is_named_by_its_number_or_its_id(world, named):
    await _first(world)
    assert not (await _change(world, [{"line": named}])).failed
    assert _stored(world, "plan-2")["outline"] == [TWO]


async def test_prose_sent_replaces_the_bases_and_cites_are_added_to_them(world):
    await world.write("goals", item("add", attribute="goals", fields={"what": "toy goal"}), run=world.run("t-0"))
    await _first(world, cites=["goals:goal-1"])
    assert not (await _change(world, [{"line": 1}], text="toy prose anew", cites=["note-7", "goals:goal-1"])).failed
    plan = _stored(world, "plan-2")
    assert plan["text"] == "toy prose anew" and plan["cites"] == ["goals:goal-1=val-1", "note-7"]


async def test_a_version_of_new_lines_alone_keeps_the_prose_and_the_cites_of_the_one_it_revises(world):
    await _first(world, cites=["note-7"])
    assert not (await _change(world, [ONE, {"what": "toy new a"}, {"what": "toy new b"}])).failed
    plan = _stored(world, "plan-2")
    assert (plan["text"], plan["cites"], len(plan["outline"])) == ("toy prose", ["note-7"], 3)
    other = await world.write("unit_plan", _plan([ONE], for_="u2", derived_from="plan-1"), run=world.run("t-3"))
    assert not other.failed and not _stored(world, "plan-3")["text"] and not _stored(world, "plan-3").get("cites")


async def test_the_cite_of_an_entry_ended_since_is_not_taken_over(world):
    added = [item("add", attribute="goals", fields={"what": f"toy goal {n}"}) for n in (1, 2)]
    await world.write("goals", *added, run=world.run("t-0"))
    await _first(world, cites=["goals:goal-1", "goals:goal-2"])
    await world.write("goals", item("set", attribute="goals", key="goal-1", fields={"status": "ended"}), run=world.run("t-e", days=1))
    assert not (await _change(world, [{"line": 1}], days=1)).failed
    assert _stored(world, "plan-2")["cites"] == ["goals:goal-2=val-2"]


async def test_numbers_a_first_plan_gives_its_own_lines_point_at_nothing(world):
    saved = await world.write("unit_plan", _plan([{"line": 1, **ONE}, {"line": 2, **TWO}]), run=world.run("t-1"))
    assert not saved.failed and "; in force" in saved.text, saved.text
    assert _stored(world, "plan-1")["outline"] == [ONE, TWO]
    again = await world.write("unit_plan", _plan([{"line": 1, **ONE}]), run=world.run("t-2"))
    assert again.failed and "send derived_from plan-1" in again.text        # now they may mean that version's


async def test_a_unit_under_another_number_with_no_lineage_named_is_said_and_no_other(world):
    sent = {"kind": "programme_plan", "for_": FRAME_A, "in_force": False}
    units = [{"drill": "toy a"}, {"drill": "toy b"}, {"drill": "toy c", "lineage": "u9"}, {"drill": "toy d"}]
    await world.write("plan", _plan(units, **sent), run=world.run("t-1"))
    moved = [{"line": 1}, {"drill": "toy new"}, {"line": 2}, {"line": 3}, {"line": 4, "lineage": "u4"}]
    saved = await world.write("plan", _plan(moved, derived_from="plan-1", **sent), run=world.run("t-2"))
    assert not saved.failed and "had the number before: u3 was u2: lineage u2. Save a revision derived from plan-2 whose" in saved.text
    assert "lineage" not in _stored(world, "plan-2")["outline"][2]
    mend = [{"line": 1}, {"line": 2}, {"line": 3, "lineage": "u2"}, {"line": 4}, {"line": 5}]
    done = await world.write("plan", _plan(mend, derived_from="plan-2", **sent), run=world.run("t-3"))
    assert not done.failed and "no lineage named" not in done.text


async def test_a_programme_plans_units_are_pointed_at_the_same_way(world):
    units = [{"drill": "toy block one"}, {"drill": "toy block two"}]
    sent = {"kind": "programme_plan", "for_": FRAME_A, "in_force": False}
    await world.write("plan", _plan(units, **sent), run=world.run("t-1"))
    saved = await world.write("plan", _plan([{"line": "u2"}, {"line": 1}], derived_from="plan-1", **sent), run=world.run("t-2"))
    assert not saved.failed and _stored(world, "plan-2")["outline"] == [units[1], units[0]]


async def test_what_does_not_hold_beside_a_line_leaves_the_bases_field_and_is_named(world):
    await _first(world)
    saved = await _change(world, [{"line": 2, "drill": {"no": "text"}}, "toy words"])
    assert not saved.failed and _stored(world, "plan-2")["outline"] == [TWO]
    assert "line 1: field 'drill' takes text" in saved.text and "line 2: it is no object" in saved.text
    assert "save a revision derived from plan-2, with in_force true, whose outline names each of its lines by its number" in saved.text
    assert "a line left out whole is sent anew in its place, without line" in saved.text
    one = await _change(world, [{"line": 1, "drill": {"no": "text"}}], turn="t-3", derived_from="plan-2")
    assert "field 'drill' takes text" in one.text and "left out whole" not in one.text


def test_only_a_line_that_names_something_points():
    assert points([{"line": 1}]) and points([{"drill": "toy"}, {"line": 0}])
    assert not points([{"line": None, "drill": "toy"}, {"line": ""}, "line"]) and not points({"line": 1}) and not points(None)


# ----------------------------------------------------------------------------- what is refused


@pytest.mark.parametrize("args, says", [
    ({"derived_from": None}, ["derived_from is not given", "the newest version of this plan is plan-1: send derived_from plan-1"]),
    ({"derived_from": "plan-9"}, ['derived_from names "plan-9", under which no plan is saved', "send derived_from plan-1"]),
    ({"derived_from": "$gone"}, ['derived_from names "$gone"', "send derived_from plan-1"]),
    ({"for_": "u2"}, ["plan-1 is a unit_plan for u1 and this is a unit_plan for u2", "send every line whole, without line"]),
    ({"kind": "programme_plan", "for_": FRAME_A}, [f"and this is a programme_plan for {FRAME_A}", "send every line whole"]),
    ({"outline": [{"line": 1}, {"line": 4}, {"line": "u2:l1"}]},
     ['plan-1 has the lines 1 to 3, and the outline names line "4" (entry 2), line "u2:l1" (entry 3)',
      "send the number a line has in plan-1, or, for a new line, the line whole, without line"]),
], ids=["no-base", "unknown-base", "unknown-label", "another-unit", "another-kind", "unknown-lines"])
async def test_a_pointing_entry_that_finds_no_line_is_refused_and_told_what_to_send(world, args, says):
    await _first(world)
    refused = await _change(world, **{"outline": [{"line": 1}], **args})
    assert refused.failed and all(s in refused.text for s in says), refused.text
    assert list(world.raw("coaching_plans")) == ["plan-1"]


async def test_a_second_change_from_one_base_is_refused_and_names_the_newest(world):
    await _first(world)
    assert not (await _change(world, [{"line": 1, "drill": "toy a"}, {"line": 2}])).failed
    assert not (await _change(world, [{"line": 1}, {"line": 2, "drill": "toy b"}], turn="t-3", derived_from="plan-2")).failed
    lost = await _change(world, [{"line": 1}, {"line": 2, "drill": "toy c"}], turn="t-4")
    assert lost.failed and "plan-3 is a newer version made from plan-1" in lost.text
    assert "send the change again with derived_from plan-3, and the numbers the lines have there" in lost.text
    assert _stored(world, "plan-3")["outline"] == [{**ONE, "drill": "toy a"}, {**TWO, "drill": "toy b"}]
    assert len(world.raw("coaching_plans")) == 3


async def test_a_whole_outline_and_a_version_made_from_none_are_held_to_no_base(world):
    await _first(world)
    assert not (await _change(world, [ONE], turn="t-2", derived_from=None)).failed
    assert not (await _change(world, [{"line": 2}], turn="t-3")).failed         # plan-2 was not made from plan-1
    assert not (await _change(world, [TWO], turn="t-4")).failed                 # a whole outline loses nothing unseen


# ----------------------------------------------------------------------------- the same day, the same turn


async def test_a_plan_asks_for_no_correction_and_supersedes_the_days_earlier_one_for_the_same_unit(world):
    await _first(world)
    assert not (await _change(world, [{"line": 1}])).failed
    assert (await world.current("unit_plan")).supersedes == "val-1"
    other = await world.write("unit_plan", _plan([ONE], for_="u2"), run=world.run("t-3"))
    assert not other.failed and (await world.current("unit_plan")).supersedes is None
    back = await _change(world, [{"line": 1}], turn="t-4", days=1, derived_from="plan-2")
    assert not back.failed and (await world.current("unit_plan")).supersedes is None      # another day


async def test_every_other_value_still_asks_for_a_correction(world):
    await world.write("plan", item("set", attribute="bound_for", value="unit_plan"), run=world.run("t-1"))
    again = await world.write("plan", item("set", attribute="bound_for", value="sitting"), run=world.run("t-2"))
    assert again.failed and "the word correction" in again.text


async def test_a_change_of_a_plan_the_turns_earlier_attempt_wrote_is_no_repeat_of_it(world):
    sent = _plan([ONE, TWO])
    await world.write("unit_plan", sent, run=world.run("t-1", attempt=1))
    repeat = await world.write("unit_plan", {**sent, "text": "toy other words"}, run=world.run("t-1", attempt=2))
    assert "already written in this turn as plan-1" in repeat.text
    change = [{"line": 1}, {"line": 2, "drill": "toy anew"}]
    assert "written as plan-2" in (await _change(world, change, turn="t-1", attempt=2)).text
    third = await _change(world, [{"line": 1}, {"line": 2, "drill": "toy other words"}], turn="t-1", attempt=3)
    assert not third.failed and "already written in this turn as plan-2" in third.text
    assert len(world.raw("coaching_plans")) == 2


@pytest.mark.parametrize("saved_before, outline, args", [
    (False, [{"line": 1, **ONE}, {"line": 2, **TWO}], {"derived_from": None}),
    (False, [ONE, TWO], {"derived_from": None}),
    (True, [{"line": 1}, {"line": 2, "drill": "toy anew"}], {}),
    (True, [TWO, ONE], {}),
    (True, [{"line": 1}, {"line": 2}], {}),
], ids=["first-plan-own-numbers", "first-plan-whole", "one-line-changed", "whole-outline", "pointing-alone"])
async def test_a_plan_sent_again_by_a_turn_run_again_is_answered_with_its_first_attempts(world, saved_before, outline, args):
    if saved_before:
        await _first(world)
    first = await _change(world, outline, attempt=1, **args)
    assert not first.failed, first.text
    pid, stored = first.written[0], len(world.raw("coaching_plans"))
    again = await _change(world, outline, attempt=2, **args)
    assert not again.failed and f"already written in this turn as {pid}" in again.text and again.written == (), again.text
    assert len(world.raw("coaching_plans")) == stored == 1 + saved_before


async def test_a_reworded_change_with_no_base_named_is_refused_to_a_turn_run_again_not_counted_as_done(world):
    first = await _change(world, [ONE, TWO], attempt=1, derived_from=None)
    assert not first.failed, first.text
    again = await _change(world, [{"line": 1}, {"line": 2, "drill": "toy anew"}], attempt=2, derived_from=None)
    assert again.failed and "send derived_from plan-1" in again.text, again.text
    assert list(world.raw("coaching_plans")) == ["plan-1"]


async def test_the_same_change_twice_in_a_turn_is_written_once_and_another_one_is_told_of_the_newer(world):
    await _first(world)
    change = [{"line": 1, "drill": "toy anew"}]
    await _change(world, change)
    assert "already written in this turn as plan-2" in (await _change(world, change)).text
    other = await _change(world, [{"line": 1, "drill": "toy other"}])
    assert other.failed and "plan-2 is a newer version made from plan-1" in other.text


async def test_a_change_may_follow_its_plan_in_the_same_call_by_its_label(world):
    saved = await world.write("unit_plan", _plan([ONE, TWO], as_="p"), _plan([{"line": 2}], derived_from="$p"))
    assert not saved.failed and _stored(world, "plan-2")["outline"] == [TWO]


# ----------------------------------------------------------------------------- the plan check


async def _checked(world, monkeypatch, status):
    """plan-1, a unit plan saved at a milestone, with one finding answered `status`."""
    _toy_steps(monkeypatch, milestones=(Milestone("toy:first_block", when="toy.always", checks="unit_plan"),))
    await _first(world)
    assert await world.current("unit_plan") is None
    await findings_in(world, "find-1", milestone="toy:first_block")
    answered = await world.write("plan_check", item("set", attribute="finding", key="find-1", value=status), run=world.run("t-a"))
    assert not answered.failed, answered.text


async def test_entries_that_only_point_bring_a_checked_version_into_force(world, monkeypatch):
    await _checked(world, monkeypatch, "rejected")
    saved = await _change(world, [{"line": 1}, {"line": 2}, {"line": 3}])
    assert "; in force" in saved.text and "kept out of force" not in saved.text
    assert _stored(world, "plan-2")["outline"] == [ONE, TWO, THREE]


async def test_a_version_kept_out_for_a_finding_it_does_not_cite_is_put_right_from_itself(world, monkeypatch):
    await _checked(world, monkeypatch, "accepted")
    kept = await _change(world, [{"line": 1, "drill": "toy mended"}, {"line": 2}])
    assert "kept out of force: accepted findings not cited by this version: find-1" in kept.text
    assert "naming by number the lines that stay" in kept.text
    refused = await _change(world, [{"line": 1}, {"line": 2}], turn="t-3", cites=["find-1"])
    assert refused.failed and "derived_from plan-2" in refused.text
    saved = await _change(world, [{"line": 1}, {"line": 2}], turn="t-4", derived_from="plan-2", cites=["find-1"])
    assert "; in force" in saved.text and "kept out of force" not in saved.text, saved.text
    assert _stored(world, "plan-3")["outline"] == [{**ONE, "drill": "toy mended"}, TWO]
    later = await _change(world, [{"line": 2}], turn="t-5", derived_from="plan-3")
    assert "saved at the milestone toy:first_block" in later.text       # plan-3 closed the check: the milestone asks anew


async def test_the_newest_version_made_from_a_checked_map_is_set_in_force_once_nothing_was_accepted(world):
    outline = [{"what": "Toy unit one"}, {"what": "Toy unit two"}]
    await world.write("plan", item("plan", kind="programme_plan", for_=FRAME_A, outline=outline), run=world.run("t-1"))
    await world.write("plan", item("plan", kind="programme_plan", for_=FRAME_A, outline=[{"line": 2}], derived_from="plan-1"),
                      run=world.run("t-2"))
    await findings_in(world, "find-1", milestone="first_plan")
    saved = await world.write("plan_check", item("set", attribute="finding", key="find-1", value="rejected"),
                              item("set", attribute="programme_plan", value="plan-2"), run=world.run("t-3"))
    assert not saved.failed and "kept" not in saved.text, saved.text
    assert (await world.current("programme_plan")).fields["plan"] == "plan-2"


async def test_a_version_made_from_an_unanswered_check_through_another_stays_out_of_force(world, monkeypatch):
    _toy_steps(monkeypatch, milestones=(Milestone("toy:first_block", when="toy.always", checks="unit_plan"),))
    await _first(world)
    await _change(world, [{"line": 1}])
    await findings_in(world, "find-1", milestone="toy:first_block")
    held = await _change(world, [{"line": 1}], turn="t-3", derived_from="plan-2")
    assert "kept out of force: findings not answered yet: find-1" in held.text and await world.current("unit_plan") is None


async def test_a_line_of_a_plan_running_unchecked_is_changed_in_a_version_that_runs_unchecked_too(world, monkeypatch):
    _toy_steps(monkeypatch, milestones=(Milestone("toy:first_block", when="toy.always", checks="unit_plan"),))
    await _first(world)
    failed = kit_value("val-f", "plan_check", {"status": "failed", "plan": "plan-1", "version": 1, "failures": 1,
                                              "milestone": "toy:first_block"}, by="plan_check")
    now = world.clock()
    await world.kit.append(replace(failed, envelope=replace(failed.envelope, on=now.date(), at=now)))
    assert "marked unchecked" in (await _change(world, [{"line": 1}, {"line": 2}])).text
    later = await _change(world, [{"line": 1, "drill": "toy anew"}, {"line": 2}], turn="t-3", derived_from="plan-2")
    assert "; in force marked unchecked" in later.text, later.text
    assert (await world.current("unit_plan")).fields == {"plan": "plan-3", "version": 3, "unchecked": True}


# ----------------------------------------------------------------------------- a sitting open on the older version


SIDES = [{"what": f"toy line {n}", "drill": f"toy drill {n}", "sides": ["left", "right"]} for n in ("one", "two", "three")]


@pytest.fixture
async def cover(kit_db):
    world = CoverWorld(kit_db)
    saved = await world.write("unit_plan", _plan(SIDES), run=world.run("t-plan"))
    assert not saved.failed, saved.text
    return world


async def _done(cover):
    for side in ("left", "right"):
        await cover.side(side)
    closed = await cover.close(YES)
    assert closed.record.outcome is Outcome.DONE
    return closed


async def test_the_close_of_a_line_whose_plan_was_changed_meanwhile_moves_the_course_on(cover):
    await cover.open()
    changed = await _change(cover, [{"line": 1}, {"line": 2, "drill": "toy anew"}, {"line": 3}])
    assert not changed.failed and cover.next_line() == "u1:l1"
    await _done(cover)
    assert cover.next_line() == "u1:l2"
    pointer = cover.raw("coaching_current")["_pointer"]
    assert (pointer["plan"], pointer["version"]) == ("plan-2", 2)
    assert (await cover.open(days=1, line=cover.line("u1:l2", plan="plan-2", version=2))).opened


async def test_the_open_line_changed_itself_is_still_the_same_line_by_its_words(cover):
    await cover.open()
    await _change(cover, [{"line": 1, "drill": "toy anew"}, {"line": 3}])
    await _done(cover)
    assert cover.next_line() == "u1:l2"


@pytest.mark.parametrize("outline", [[{"line": 2}, {"line": 3}], [{"line": 1, "what": "toy other line"}, {"line": 2}],
                                     [{"line": 1}, {"line": 1}]], ids=["left-out", "worded-anew", "listed-twice"])
async def test_an_open_line_the_new_version_has_not_moves_nothing(cover, outline):
    await cover.open()
    await _change(cover, outline)
    await _done(cover)
    assert cover.next_line() == "u1:l1"


async def test_a_line_broken_off_stays_the_next_one_of_the_new_version(cover):
    await cover.open()
    await _change(cover, [{"line": 1}, {"line": 2}])
    await cover.side("left")
    assert (await cover.close(YES)).record.outcome is Outcome.PARTIAL
    assert cover.next_line() == "u1:l1"


NAMED = {**YES, "next_line": "u1:l3"}


@pytest.mark.parametrize("sides, stands", [(("left", "right"), "u1:l2"), (("left",), "u1:l2")], ids=["done", "partial"])
async def test_the_line_a_close_names_is_found_in_the_version_in_force(cover, sides, stands):
    await cover.open()
    await _change(cover, [{"line": 1}, {"line": 3}, {"line": 2}])        # the third line is the second now
    for side in sides:
        await cover.side(side)
    closed = await cover.close(NAMED)
    assert closed.record.outcome is (Outcome.DONE if len(sides) == 2 else Outcome.PARTIAL)
    assert cover.next_line() == stands


async def test_a_named_line_is_gone_to_from_wherever_the_new_version_stands(cover):
    await cover.open()
    await _change(cover, [{"line": 2}, {"line": 3}])                     # the open line is not in it
    await cover.side("left")
    await cover.close(NAMED)
    assert cover.next_line() == "u1:l2"


async def test_a_named_line_the_new_version_has_not_leaves_the_close_to_its_outcome(cover):
    await cover.open()
    await _change(cover, [{"line": 1}, {"line": 2}])
    await _done_named(cover)
    assert cover.next_line() == "u1:l2"


async def _done_named(cover):
    for side in ("left", "right"):
        await cover.side(side)
    assert (await cover.close(NAMED)).record.outcome is Outcome.DONE


async def test_a_line_of_another_unit_with_the_same_words_is_not_moved(cover):
    await cover.open()
    await cover.write("unit_plan", _plan(SIDES, for_="u2"), run=cover.run("t-u2"))
    assert cover.next_line() == "u2:l1"
    await _done_named(cover)
    assert cover.next_line() == "u2:l1"
