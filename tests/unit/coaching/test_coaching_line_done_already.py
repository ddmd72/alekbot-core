"""Where the pointer goes when a line after the one just done was done before it (COACHING_PLATFORM_RFC §5.3.2,
`domain/coaching/sittings.advance`), with the toy type over the store kit. Every value is invented."""
import pytest

from tests.unit.coaching.test_coaching_sitting_service import YES, CoverWorld
from tests.unit.coaching.write_world import item


@pytest.fixture
async def cover(kit_db):
    world = CoverWorld(kit_db)
    answer = await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", in_force=True, outline=[
        {"drill": "stand"}, {"drill": "hop"}, {"drill": "turn"}]), run=world.run(turn="t-plan"))
    assert not answer.failed, answer.text
    return world


async def _held(world, line, days, fields=YES):
    """The line gone through on a day of its own."""
    opened = await world.open(days=days, line=line)
    assert not isinstance(opened, str), opened
    for side in ("left", "right"):
        await world.side(side, days=days, turn=f"t-{days}")
    done = await world.close(fields, days=days)
    assert done.record.outcome.value == "done"
    return done


async def test_a_line_held_out_of_turn_is_passed_once_the_one_before_it_is_done(cover):
    await _held(cover, cover.line("u1:l2"), 0)
    assert cover.next_line() == "u1:l1"
    await _held(cover, cover.line("u1:l1"), 1)
    assert cover.next_line() == "u1:l3"


async def test_no_line_is_left_when_all_after_it_are_done(cover):
    await _held(cover, cover.line("u1:l2"), 0)
    await _held(cover, cover.line("u1:l3"), 1)
    await _held(cover, cover.line("u1:l1"), 2)
    assert cover.next_line() is None


async def test_a_line_gone_back_to_on_purpose_is_followed_by_the_next_as_the_first_time(cover):
    await _held(cover, cover.line("u1:l1"), 0)
    await _held(cover, cover.line("u1:l2"), 1, {**YES, "next_line": "u1:l1"})
    assert cover.next_line() == "u1:l1"
    await _held(cover, cover.line("u1:l1"), 2)
    assert cover.next_line() == "u1:l2"


async def test_a_line_the_coach_names_is_taken_though_it_is_done(cover):
    await _held(cover, cover.line("u1:l2"), 0)
    await _held(cover, cover.line("u1:l1"), 1, {**YES, "next_line": "u1:l2"})
    assert cover.next_line() == "u1:l2"


async def test_a_line_only_begun_is_not_passed(cover):
    await cover.open(line=cover.line("u1:l2"))
    await cover.side("left")
    assert (await cover.close(YES)).record.outcome.value == "partial"
    await _held(cover, cover.line("u1:l1"), 1)
    assert cover.next_line() == "u1:l2"
