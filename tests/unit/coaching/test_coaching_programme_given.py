"""What the programme plan gave a unit, held against what became of it, and how long the whole plan is (COACHING_PLATFORM_RFC
§5.3.4): the toy that declares open points, over the store kit with the real writes, reader and pages. Every value is
invented."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching.api import PlanFields
from src.domain.coaching.summary import RunKind, render_summary
from tests.fixtures.coaching_types import toy
from tests.unit.coaching.points_world import PointsWorld, line, told
from tests.unit.coaching.write_world import DAY, findings_in, item

FRAME, OTHER_FRAME = "toy:first_stand", "toy:long_stand"
STAND, HOP = line("toy stand", "left"), line("toy hop", "right")
MONDAY_AND_THURSDAY = item("set", attribute="availability", key="sittings", fields={"value": ["monday", "thursday"]})


def _sized_type():
    d = toy.pointed_descriptor()
    fields = replace(d.vocabulary.plan_fields, size_unit="practice") if d.vocabulary.plan_fields else PlanFields(size_unit="practice")
    return replace(d, vocabulary=replace(d.vocabulary, plan_fields=fields))


def _unit(what, *sides, size=None):
    return {**line(what, *sides), **({"size": size} if size is not None else {})}


async def _mapped(world, *units, days=0, **fields):
    return await world.put("plan", item("plan", kind="programme_plan", for_=FRAME, outline=list(units), **fields), days=days)


async def _checked(world, plan="plan-1", version=1, days=0):
    """A version of the programme plan past its check, with no finding, and in force."""
    await findings_in(world, plan=plan, version=version)
    await world.put("plan", item("set", attribute="programme_plan", value=plan), days=days)


@pytest.fixture
async def world(kit_db):
    made = PointsWorld(kit_db, _sized_type())
    await made.root()
    await made.put("goals", item("set", attribute="frame", value=FRAME))
    return made


async def test_what_the_programme_plan_gave_an_ended_unit_and_no_line_took_is_open(world):
    await _mapped(world, _unit("toy meeting", "left", "up"), _unit("toy way", "right"))
    await _checked(world)
    await world.planned(STAND)
    await world.evening("left", hit=("left",))
    assert (await world.points()).here == ()            # the unit runs: what its plan holds is the coach's fresh choice
    await world.ended(days=1)
    assert told((await world.points(1)).earlier) == (("up", "never taught", 0),)
    page = await world.page(1)
    assert "up" in page and "given to u1 by the programme plan, taken by no line" in page and "the unit: toy meeting" in page
    assert "unit u1: 1" in await world.strand(1)
    await world.planned(HOP, unit="u2", days=2)
    assert told((await world.points(2)).earlier) == (("up", "never taught", 0),)


async def test_it_is_settled_by_a_line_a_later_unit_or_the_coachs_word(world):
    await _mapped(world, _unit("toy meeting", "left", "up", "under", "calm"), _unit("toy way", "right"),
                  _unit("toy end", "calm"))
    await _checked(world)
    await world.planned(STAND)
    await world.evening("left", hit=("left",))
    await world.ended(days=1)
    assert [p.thing for p in (await world.points(1)).earlier] == ["up", "under"]       # calm has a place in the third unit
    await world.planned(line("toy climb", "up"), unit="u2", days=2)
    assert [p.thing for p in (await world.points(2)).earlier] == ["under"]
    assert "letgo-1" in await world.let_go("under", days=2)
    found = await world.points(2)
    assert found.earlier == () and [v.fields["thing"] for v in found.let_go] == ["under"]


async def test_a_new_programme_plan_settles_it_once_it_is_in_force(world):
    await _mapped(world, _unit("toy meeting", "left", "up", "under"), _unit("toy way", "right"))
    await _checked(world)
    await world.planned(STAND)
    await world.ended(days=1)
    await _mapped(world, _unit("toy meeting", "left"), _unit("toy way", "right", "up"), days=1, why="correction: toy order")
    assert [p.thing for p in (await world.points(1)).earlier] == ["left", "up", "under"]
    await _checked(world, "plan-3", version=2, days=1)
    assert [p.thing for p in (await world.points(1)).earlier] == ["left"]        # what the unit's own plan named stays


async def test_a_unit_is_found_by_its_lineage_when_a_new_version_numbers_the_units_anew(world):
    """The first unit ran; the new plan puts another one before it and one of its own under its old number."""
    await world.put("start", MONDAY_AND_THURSDAY)
    await _mapped(world, _unit("toy meeting", "left", "up", size=3), _unit("toy way", "right", size=4))
    await _checked(world)
    await world.planned(STAND)
    await world.evening("left", hit=("left",))
    await world.ended(days=1)
    await _mapped(world, {**_unit("toy new", "under", size=2), "lineage": "toy-new"},
                  {**_unit("toy meeting", "left", "calm", size=3), "lineage": "u1"},
                  {**_unit("toy way", "right", "up", size=4), "lineage": "u2"}, days=1, why="correction: toy order")
    await _checked(world, "plan-3", version=2, days=1)
    assert told((await world.points(1)).earlier) == (("calm", "never taught", 0),)      # neither "under" nor "up"
    assert "9 practices · 4 practices still ahead" in await world.says(1)


async def test_the_plan_of_a_new_frame_is_not_counted_from_a_unit_of_the_old_one(world):
    await _mapped(world, _unit("toy meeting", "left", size=3), _unit("toy way", "right", size=4))
    await _checked(world)
    await world.planned(STAND)
    await world.ended(days=1)
    await world.put("goals", item("set", attribute="frame", value=OTHER_FRAME), days=2)
    await world.put("plan", item("plan", kind="programme_plan", for_=OTHER_FRAME, outline=[
        _unit("toy start", "up", size=5), _unit("toy end", "under", size=6)]), days=2)
    said = await world.says(2)
    assert "2 units, 11 practices" in said and "still ahead" not in said
    assert "up" not in [p.thing for p in (await world.points(2)).earlier]


async def test_todays_agreed_day_counts_until_its_sitting_was_held(world):
    await world.put("start", MONDAY_AND_THURSDAY)                        # DAY is a Monday
    await _mapped(world, _unit("toy meeting", "left", size=2))
    await world.planned(STAND)
    assert f"2 practices still ahead, at 2 agreed days a week until about {DAY + timedelta(days=3)}" in await world.says()
    await world.evening("left", hit=("left",))
    assert f"1 practice still ahead, at 2 agreed days a week until about {DAY + timedelta(days=3)}" in await world.says()


async def test_the_chat_is_told_how_long_the_whole_programme_plan_is_at_the_agreed_days(world):
    await world.put("start", MONDAY_AND_THURSDAY)                        # DAY is a Monday
    await _mapped(world, _unit("toy meeting", "left", size=3), _unit("toy way", "right", size=4), _unit("toy end", size=1))
    await world.planned(STAND)
    said = await world.says()
    assert ("the whole programme plan, for your own weighing: 3 units, 8 practices · 8 practices still ahead, "
            "at 2 agreed days a week until about 2027-04-01") in said
    await world.evening("left", hit=("left",))
    assert "7 practices still ahead" in await world.says(1)
    await world.ended(days=1)
    assert "8 practices · 5 practices still ahead" in await world.says(1)
    day = render_summary(await world.seen(1), RunKind.DAY_MESSAGE).text
    assert "whole programme plan" not in day


async def test_the_end_moves_with_the_week_a_missed_day_and_a_pause(world):
    await world.put("start", MONDAY_AND_THURSDAY)
    await _mapped(world, _unit("toy meeting", "left", size=3))
    await world.planned(STAND)

    async def end(days):
        return (await world.says(days)).split("until about ")[1][:10]

    assert await end(0) == str(DAY + timedelta(days=7))
    assert await end(1) == str(DAY + timedelta(days=10))                    # Monday passed with no sitting
    await world.put("start", item("set", attribute="availability", key="sittings", why="correction: toy week",
                                  fields={"value": ["monday"]}), days=1)
    assert await end(1) == str(DAY + timedelta(days=21))
    await world.put("intake", item("add", attribute="pauses", fields={
        "break_kind": "ordinary", "practice": "none", "contact": "unsaid", "start": str(DAY + timedelta(days=6)),
        "resumes_on": str(DAY + timedelta(days=20))}), days=1)
    assert await end(1) == str(DAY + timedelta(days=35))


async def test_with_no_agreed_day_or_no_size_the_length_says_only_what_is_known(world):
    await _mapped(world, _unit("toy meeting", "left", size=3), _unit("toy way", "right"))
    await world.planned(STAND)
    said = await world.says()
    assert "2 units, 3 practices, 1 of the units with no size · 3 practices still ahead" in said and "until about" not in said
    await _mapped(world, _unit("toy meeting", "left"), why="correction: toy order")
    assert "whole programme plan" not in await world.says()
