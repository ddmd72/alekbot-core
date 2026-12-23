"""Letting an open point go (COACHING_PLATFORM_RFC §5.3.1, §5.3.4): the word of the vocabulary it is written by, what refuses
it and why, and a plan that changes under the write. The toy that declares open points, over the store kit. Every value is
invented."""
import pytest

from src.infrastructure.coaching.coaching_tool import build_coaching_declaration
from tests.fixtures.coaching_types import toy
from tests.unit.coaching.points_world import PointsWorld, line, told
from tests.unit.coaching.write_world import item

STAND, HOP, REST = line("toy stand", "left"), line("toy hop", "right"), line("toy rest", "calm")


@pytest.fixture
async def world(kit_db):
    made = PointsWorld(kit_db, toy.pointed_descriptor({"calm": ("under",)}))
    await made.root()
    await made.planned(line("toy lift", "under", "up"), STAND, HOP, REST)
    await made.planned(STAND, HOP, REST)
    return made


async def test_it_is_an_entry_with_the_things_id_and_the_reason(world):
    assert told((await world.points()).here) == (("under", "never taught", 0), ("up", "never taught", 0))
    assert "letgo-1" in await world.let_go("up", why="the drill is not needed any more")
    found = await world.points()
    assert [p.thing for p in found.here] == ["under"]
    [entry] = found.let_go
    assert (entry.key, entry.status, dict(entry.fields), entry.envelope.why) == (
        "letgo-1", "open", {"thing": "up"}, "the drill is not needed any more")


@pytest.mark.parametrize("thing, why", [
    ("right", "right is still planned: line u1:l2 of the unit plan in force names it"),
    ("left", "left is still planned: line u1:l1 of the unit plan in force names it"),
    ("under", "under is still needed: what line u1:l3 of the unit plan in force works on uses it"),
    ("sideways", "no unit plan names 'sideways', so there is nothing to let go"),
    (" ", "fields"),
])
async def test_what_a_line_ahead_names_or_needs_is_not_let_go_and_the_answer_says_why(world, thing, why):
    answer = await world.let_go(thing)
    assert "not written" in answer and why in answer
    found = await world.points()
    assert found.let_go == () and len(found.here) == 2


async def test_an_entry_is_not_turned_into_a_thing_that_may_not_be_let_go(world):
    await world.let_go("up")
    answer = await world.write("unit_plan", item("set", attribute="let_go", key="letgo-1", fields={"thing": "right"}))
    assert answer.failed and "right is still planned" in answer.text


async def test_what_the_course_went_past_may_be_let_go_and_what_the_line_it_goes_back_to_names_may_not(world):
    await world.evening("left", next_line="u1:l3", ran="yes")
    assert world.next_line() == "u1:l3" and "letgo-1" in await world.let_go("left")
    await world.evening("calm", next_line="u1:l2", ran="yes")
    assert "right is still planned" in await world.let_go("right")


async def test_the_line_an_open_practice_runs_is_ahead_in_an_older_version_too(world):
    await world.opens("left")
    await world.planned(HOP, REST)
    assert "left is still planned: line u1:l1" in await world.let_go("left")
    await world.shuts()
    assert "letgo-1" in await world.let_go("left")


async def test_a_thing_only_a_saved_version_names_is_not_let_go(world):
    await world.planned(line("toy leap", "leap"), in_force=False)
    assert "no unit plan names 'leap'" in await world.let_go("leap")


async def test_once_the_unit_is_concluded_nothing_of_it_is_ahead(world):
    await world.ended()
    assert "letgo-1" in await world.let_go("right") and "letgo-2" in await world.let_go("under")


async def test_a_plan_that_changes_under_the_write_is_read_again(world, monkeypatch):
    read, plans = world.writes._reads.read, iter([(line("toy lift", "up"), STAND)])

    async def overtaken(run, write, *rest):
        got = await read(run, write, *rest)
        for outline in plans if write.args.get("attribute") == "let_go" else ():
            await world.planned(*outline)
        return got

    monkeypatch.setattr(world.writes._reads, "read", overtaken)
    answer = await world.let_go("up")
    assert "up is still planned: line u1:l1" in answer and (await world.points()).let_go == ()


async def test_a_next_line_that_moves_back_under_the_write_is_read_again(world, monkeypatch):
    await world.evening("left", next_line="u1:l3", ran="yes")
    read, moves = world.writes._reads.read, iter(["u1:l1"])

    async def overtaken(run, write, *rest):
        got = await read(run, write, *rest)
        for back in moves if write.args.get("attribute") == "let_go" else ():
            await world.evening("calm", next_line=back, ran="yes")
        return got

    monkeypatch.setattr(world.writes._reads, "read", overtaken)
    answer = await world.let_go("left")
    assert "left is still planned: line u1:l1" in answer and (await world.points()).let_go == ()


def test_the_word_is_of_the_types_that_declare_open_points_alone():
    def fields(descriptor):
        return build_coaching_declaration(descriptor)["parameters"]["properties"]["records"]["items"]["properties"]["fields"]

    declared, without = fields(toy.pointed_descriptor()), fields(toy.planned_descriptor())
    assert set(declared["properties"]) - set(without["properties"]) == {"thing"}
    assert "let_go" not in [a.key for a in toy.planned_descriptor().attributes]


async def test_a_type_without_them_knows_no_such_word(kit_db):
    world = PointsWorld(kit_db, toy.planned_descriptor())
    await world.root()
    await world.planned(STAND)
    assert "no attribute 'let_go'" in await world.let_go("left")
