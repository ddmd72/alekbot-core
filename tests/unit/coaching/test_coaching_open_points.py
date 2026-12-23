"""Open points over a programme's sittings (COACHING_PLATFORM_RFC §5.3.4): which things of its plans are open and why, how
often each was carried, and what settles one. The toy that declares them, over the store kit. Every value is invented."""
import pytest

from tests.fixtures.coaching_types import toy
from tests.unit.coaching.points_world import PointsWorld, line, told
from tests.unit.coaching.write_world import item

STAND, HOP, REST = line("toy stand", "left", "right"), line("toy hop", "hop"), line("toy rest", "calm")
MOVE_ON = {"next_line": "u1:l2"}


@pytest.fixture
async def world(kit_db):
    made = PointsWorld(kit_db)
    await made.root()
    await made.planned(STAND, HOP)
    return made


async def here(world, days=0):
    return told((await world.points(days)).here)


# ----------------------------------------------------------------------------- what is a point


async def test_a_thing_of_the_line_at_hand_or_of_one_after_it_is_no_point(world):
    await world.evening("left", "right", missed=["right"])
    found = await world.points()
    assert (found.running, found.here, found.earlier, found.let_go) == (("u1", 1), (), (), ())


async def test_what_a_line_left_when_the_course_went_on_is_marked_by_what_became_of_it(world):
    await world.planned(line("toy stand", "left", "right", "both"), HOP)
    await world.evening("left", "right", "both", begun=["left", "right"], missed=["right"], ran="yes", **MOVE_ON)
    assert world.next_line() == "u1:l2"                     # not done, and the coach went on to the next one
    assert [thing for thing, *_ in await here(world)] == ["left", "right", "both"]
    await world.planned(HOP, days=1)
    assert await here(world, 1) == (("left", "never tried", 1), ("right", "tried without success", 1),
                                    ("both", "never taught", 1))
    [left, *_] = (await world.points(1)).here
    assert (left.line, left.version, left.in_force, left.words) == ("u1:l1", 2, False, "toy stand")


async def test_never_taught_never_tried_tried_without_success_and_then_a_success(world):
    await world.planned(line("toy rest", "calm"), STAND)
    await world.planned(HOP)                                # nothing was ever done of `right`
    assert ("right", "never taught", 0) in await here(world)
    await world.evening("right", begun=["right"], days=1)
    assert ("right", "never tried", 1) in await here(world, 1)
    await world.evening("right", missed=["right"], days=2)
    assert ("right", "tried without success", 2) in await here(world, 2)
    await world.evening("right", hit=["right"], days=3)
    assert "right" not in [thing for thing, *_ in await here(world, 3)]
    await world.evening("right", missed=["right"], days=4)  # the latest answer decides, and the count starts anew
    assert ("right", "tried without success", 1) in await here(world, 4)


async def test_an_answer_counts_whichever_line_was_run_and_one_in_no_sitting_does_not(world):
    await world.planned(HOP, REST)
    await world.shows("right")
    assert ("right", "never taught", 0) in await here(world)
    await world.evening("hop", hit=["left"], days=1)
    assert [thing for thing, *_ in await here(world, 1)] == ["right"]


async def test_a_success_before_the_plan_named_it_settles_it(world):
    await world.planned(HOP, REST)
    await world.evening("hop", hit=["right"])
    await world.planned(HOP, line("toy turn", "right"), days=1)
    await world.planned(HOP, days=2)
    assert "right" not in [thing for thing, *_ in await here(world, 2)]


async def test_a_practice_with_no_plan_leaves_untold_what_was_taught(world):
    opened = await world.begin(None, line=world.at(), origin="toy:phone", turn=world.turn())
    assert opened.record.plan is None
    await world.shuts()
    await world.planned(HOP, days=1)
    assert await here(world, 1) == (("left", "never tried", 1), ("right", "never tried", 1))


async def test_a_part_whose_state_was_never_said_leaves_it_untold_too(world):
    await world.evening("left", silent=True)                # `right` is of the line, and the plan had no part for it
    await world.planned(HOP, days=1)
    assert await here(world, 1) == (("left", "never tried", 1), ("right", "never taught", 1))


async def test_a_thing_the_type_asks_of_every_line_that_names_nothing_is_what_such_a_line_works_on(world):
    await world.planned({"what": "toy free drill"}, HOP)    # by the rule of a line it is run on both sides
    assert await here(world) == ()


# ----------------------------------------------------------------------------- how often it was carried


async def test_the_count_is_of_the_sittings_that_took_it_on(world):
    for day in range(3):
        await world.evening("left", days=day)               # its line names `right` too, though the plan does not
    await world.planned(HOP, days=3)
    await world.evening("hop", days=3)                      # another line, another plan
    assert await here(world, 3) == (("left", "never taught", 3), ("right", "never taught", 3))
    await world.evening("hop", "right", days=4)             # taken on by a part of the plan
    assert await here(world, 4) == (("left", "never taught", 3), ("right", "never taught", 4))


async def test_an_open_practice_carries_nothing_yet(world):
    await world.planned(HOP)
    await world.opens("hop", "right", days=1)
    assert ("right", "never taught", 0) in await here(world, 1)


async def test_a_point_is_carried_into_the_next_unit_and_on_by_its_sittings(world):
    await world.evening("left", "right", hit=["left"], begun=["right"])
    await world.ended()
    found = await world.points()
    assert found.running is None and found.here == ()
    assert told(found.earlier) == (("right", "never tried", 1), ("hop", "never taught", 0))
    await world.planned(line("toy turn", "calm"), unit="u2", days=1)
    await world.evening("calm", "right", days=1, missed=["right"])
    found = await world.points(1)
    assert found.running == ("u2", 1) and found.here == ()
    assert told(found.earlier) == (("right", "tried without success", 2), ("hop", "never taught", 0))
    assert {(p.unit, p.attempt, p.line) for p in found.earlier} == {("u1", 1, "u1:l1"), ("u1", 1, "u1:l2")}


async def test_a_thing_the_next_unit_names_is_of_that_unit(world):
    await world.evening("left", "right", hit=["left"])
    await world.ended()
    await world.planned(line("toy turn", "right"), REST, unit="u2", days=1)
    assert told((await world.points(1)).earlier) == (("hop", "never taught", 0),)
    await world.planned(REST, unit="u2", days=2)
    found = await world.points(2)
    assert told(found.here) == (("right", "never taught", 1),) and found.here[0].line == "u2:l1"


async def test_a_new_attempt_at_the_unit_leaves_the_points_of_the_one_before_apart(world):
    await world.evening("left", "right", hit=["left"])
    await world.ended("not_met", part="toy part")
    await world.planned(HOP, days=1)
    found = await world.points(1)
    assert found.running == ("u1", 2) and found.here == ()
    assert [(p.thing, p.attempt) for p in found.earlier] == [("right", 1)]


# ----------------------------------------------------------------------------- a revision


async def test_a_revision_that_renames_or_moves_a_line_opens_nothing_and_one_that_drops_it_does(world):
    await world.planned(HOP, line("toy stand, slower", "left", "right"), days=1)
    assert await here(world, 1) == ()
    await world.planned(HOP, line("toy stand, slower", "left"), days=2)
    assert await here(world, 2) == (("right", "never taught", 0),)
    [point] = (await world.points(2)).here
    assert (point.line, point.version, point.words) == ("u1:l2", 2, "toy stand, slower")


async def test_a_version_only_saved_names_nothing_yet(world):
    await world.planned(line("toy leap", "leap"), days=1, in_force=False)
    await world.planned(line("toy leap", "leap"), unit="u2", days=1, in_force=False)
    found = await world.points(1)
    assert found.here == () and found.earlier == ()


# ----------------------------------------------------------------------------- the lapse


async def test_an_answer_from_before_a_long_gap_no_longer_counts(world):
    await world.evening("left", "right", hit=["left"], missed=["right"])
    await world.planned(HOP, days=1)
    assert await here(world, 28) == (("right", "tried without success", 1),)
    assert await here(world, 29) == (("left", "never tried", 0), ("right", "never tried", 0))
    assert all(p.lapsed for p in (await world.points(29)).here)
    await world.evening("hop", "right", days=30, missed=["right"])
    assert await here(world, 30) == (("left", "never tried", 0), ("right", "tried without success", 1))


# ----------------------------------------------------------------------------- the other ways of settling


async def _label(world, side, days, **fields):
    await world.put("sitting", item("set", attribute="toy:skill_label", key=side, fields={"label": "shaky", **fields}), days=days)


async def test_a_day_set_for_its_check_settles_what_was_taught_alone(world):
    await world.evening("left", "right", missed=["right"])
    await world.planned(HOP, days=1)
    await _label(world, "left", 1, again="2027-03-20")      # never taught: nothing to check
    await _label(world, "right", 1)
    assert await here(world, 1) == (("left", "never taught", 1), ("right", "tried without success", 1))
    await _label(world, "right", 2, again="2027-03-20")
    assert await here(world, 2) == (("left", "never taught", 1),)
    await _label(world, "right", 3, rested=True)
    assert ("right", "tried without success", 1) in await here(world, 3)


async def test_a_thing_let_go_is_no_point_until_a_new_plan_names_it_or_a_practice_takes_it_on(world):
    await world.evening("left", "right", begun=["left", "right"])
    await world.planned(HOP, days=1)
    assert "not written" not in await world.let_go("left", 1) + await world.let_go("right", 1)
    found = await world.points(1)
    assert found.here == () and [(v.key, v.fields["thing"], v.envelope.why) for v in found.let_go] == [
        ("letgo-1", "left", "toy reason to leave it"), ("letgo-2", "right", "toy reason to leave it")]
    await world.planned(HOP, REST, days=2)
    assert await here(world, 2) == ()
    await world.planned(HOP, line("toy turn", "left"), REST, days=3)
    await world.planned(HOP, REST, days=4)
    assert await here(world, 4) == (("left", "never tried", 0),)
    await world.evening("hop", "right", days=5)
    assert await here(world, 5) == (("right", "never tried", 1), ("left", "never tried", 0))


async def test_a_version_that_repeats_an_old_line_does_not_bring_back_what_was_let_go(world):
    await world.evening("left", "right", hit=["left"], missed=["right"])
    await world.planned(line("toy stand", "left"), line("toy turn", "right"), days=1)
    await world.evening("left", hit=["left"], days=1, ran="yes")
    await world.evening("right", days=2, missed=["right"])
    await world.put("sitting", item("set", attribute="unit_result", fields={"result": "met"}), days=2)
    assert "not written" not in await world.let_go("right", 2)
    assert (await world.points(2)).let_go[0].fields["thing"] == "right"


async def test_a_let_go_taken_back_opens_the_point_again(world):
    await world.planned(HOP)
    await world.let_go("right")
    await world.put("unit_plan", item("set", attribute="let_go", key="letgo-1", fields={"status": "ended"}))
    assert ("right", "never taught", 0) in await here(world)


async def test_a_later_version_that_keeps_the_old_line_does_not_bring_back_what_was_let_go(world):
    old = line("toy stand", "left"), line("toy turn", "right"), REST
    await world.planned(*old, days=1)
    await world.evening("left", hit=["left"], days=1, ran="yes")
    await world.evening("right", missed=["right"], days=2, ran="yes", next_line="u1:l3")
    assert "not written" not in await world.let_go("right", 2)
    await world.planned(*old, line("toy leap", "leap"), days=3)             # it starts at its first line
    await world.evening("left", hit=["left"], days=3, ran="yes", next_line="u1:l3")
    assert world.next_line() == "u1:l3" and [v.fields["thing"] for v in (await world.points(3)).let_go] == ["right"]
    assert "right" not in [thing for thing, *_ in await here(world, 3)]


# ----------------------------------------------------------------------------- how far back it reads


async def test_what_an_earlier_unit_left_is_read_with_its_sittings_and_the_running_unit_keeps_its_own(world):
    await world.evening("left", "right", missed=["right"], begun=["right"])
    await world.ended()
    await world.planned(line("toy turn", "calm"), unit="u2", days=10)
    await world.evening("calm", days=20)
    assert ("right", "tried without success", 1) in told((await world.points(30)).earlier)
    standing = (await world.seen(30)).facts.standing
    assert {s.line.unit for s in standing.sittings} == {"u2"} and {p.for_ for p in standing.versions} == {"u2"}


async def test_a_unit_that_ended_before_the_look_back_shows_nothing(world):
    await world.ended(days=1)
    await world.planned(REST, unit="u2", days=2)
    assert [p.thing for p in (await world.points(140)).earlier] == ["left", "right", "hop"]
    assert (await world.points(150)).earlier == ()


async def test_the_line_an_open_practice_runs_is_ahead_though_the_plan_has_dropped_it(world):
    await world.opens("left")
    await world.planned(HOP)
    assert await here(world) == ()
    await world.shuts()
    assert [thing for thing, *_ in await here(world)] == ["left", "right"]


# ----------------------------------------------------------------------------- what rests on what


async def test_what_a_line_ahead_needs_comes_first_of_an_earlier_unit_too(kit_db):
    world = PointsWorld(kit_db, toy.pointed_descriptor({"calm": ("right",), "leap": ("hop",)}))
    await world.root()
    await world.planned(line("toy stand", "left", "right"), line("toy turn", "turn"), REST)
    await world.planned(line("toy turn", "turn"), REST)
    [right, left] = (await world.points()).here
    assert (right.thing, right.needed_by, left.thing, left.needed_by) == ("right", ("u1:l2",), "left", ())
    await world.ended()
    await world.planned(line("toy leap", "leap"), REST, unit="u2", days=1)
    found = await world.points(1)
    assert [(p.thing, p.needed_by) for p in found.earlier] == [("right", ("u2:l2",)), ("left", ()), ("turn", ())]


async def test_a_type_without_it_keeps_the_order_of_the_plan(world):
    await world.planned(line("toy stand", "left", "right"), line("toy turn", "turn"), REST)
    await world.planned(REST)
    found = (await world.points()).here
    assert [p.thing for p in found] == ["hop", "left", "right", "turn"] and not any(p.needed_by for p in found)


# ----------------------------------------------------------------------------- the types without them


@pytest.mark.parametrize("descriptor", [toy.descriptor(), toy.planned_descriptor()], ids=["names-nothing", "declares-none"])
async def test_a_type_that_declares_none_has_none(kit_db, descriptor):
    world = PointsWorld(kit_db, descriptor)
    await world.root()
    await world.planned(STAND, HOP)
    await world.planned(HOP)
    read = await world.seen()
    assert read.facts.standing.points is None and await world.points() is None
    assert await world.strand() == "" and "let_go" not in read.facts.values
