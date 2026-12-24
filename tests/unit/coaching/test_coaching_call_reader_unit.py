"""The unit so far as a voice call reads it (`src/services/coaching/call_reader.py`, `UnitSoFar`; COACHING_PLATFORM_RFC
§5.6.2), on the toy type over the store kit. Every value is invented."""
from dataclasses import replace
from datetime import timedelta

from src.domain.coaching.names import TRIAL_LINE
from src.services.coaching.call_reader import UnitSoFar
from tests.support.coaching_store_kit import sitting
from tests.unit.coaching.test_coaching_call_reader import _at, _now, _planned
from tests.unit.coaching.test_coaching_call_reader import world as world  # noqa: F401 - the fixture
from tests.unit.coaching.write_world import DAY, item

PLANNED = [{"what": "Toy one", "drill": "stand"}, {"what": "Toy two", "drill": "run"}]


async def _sat(world, line, days=0, seq=1):  # noqa: F811
    opened = await world.kit.open(replace(sitting(seq, on=DAY + timedelta(days=days)), line=line))
    await world.kit.close(opened)
    return opened


async def test_the_lines_of_the_plan_in_force_stand_with_the_day_it_was_made(world):  # noqa: F811
    assert (await _now(world)).unit == UnitSoFar()
    await _planned(world, PLANNED)
    unit = (await _now(world)).unit
    assert [(line.at, line.fields["what"]) for line in unit.lines] == [(_at("u1:l1"), "Toy one"), (_at("u1:l2"), "Toy two")]
    assert (unit.on, unit.ran) == (DAY, ())


async def test_a_sitting_has_the_id_its_line_has_in_the_plan_in_force_and_none_when_that_plan_dropped_it(world):  # noqa: F811
    await _planned(world, PLANNED)
    await _sat(world, _at("u1:l1"))
    await _sat(world, _at("u1:l2"), seq=2)
    await _planned(world, [{"what": "Toy new", "drill": "sit"}, PLANNED[0]], days=1)
    unit = (await _now(world)).unit
    assert [(named, s.line.line) for named, s in unit.ran] == [("u1:l2", "u1:l1"), ("", "u1:l2")]


async def test_a_sitting_of_another_unit_or_of_no_line_is_none_of_the_units(world):  # noqa: F811
    await _planned(world, PLANNED)
    await _sat(world, TRIAL_LINE)
    await _sat(world, replace(_at("u1:l1"), unit="u9"), seq=2)
    await _sat(world, replace(_at("u1:l1"), attempt=2), seq=3)
    assert (await _now(world)).unit.ran == ()


async def test_a_course_on_a_break_has_no_unit_so_far(world):  # noqa: F811
    await _planned(world, PLANNED)
    answer = await world.write("intake", item("add", attribute="pauses", fields={
        "start": str(DAY), "break_kind": "ordinary", "practice": "none", "contact": "unsaid"}))
    assert not answer.failed, answer.text
    assert (await _now(world)).unit == UnitSoFar()
