"""What the answer to a map's write says of it: the points of the level it leaves out, and the new ones beside each unit's
lessons (COACHING_PLATFORM_RFC §5.6.4). Learning's own descriptor over the invented pack, through the real write tool and
the store kit. Every value is a marker."""
import pytest

from src.adapters.filesystem_project_template_loader import load_yaml_text
from src.domain.coaching_types.learning.course_pack import parse_packs
from src.domain.coaching_types.learning.map_count import MAP_COUNT
from src.domain.coaching_types.learning.pack import half_slug, parts_of
from tests.support.invented_pack import LADDER, ladder_files, under
from tests.unit.coaching.write_world import item
from tests.unit.coaching_types.learning.test_pack_copy import course  # noqa: F401  the course over the invented pack
from tests.unit.coaching_types.learning.test_pack_use import PACK, facts

MISSING = "points of the level with no unit"
WHOLE = "every point of the pack still ahead in this level has a unit or a label that settles it"


class _Course:
    def __init__(self, kit) -> None:
        self.kit = kit

    async def wrote(self, step, *records):
        answer = await self.kit.writes.write(self.kit.run, {"step": step, "records": list(records)})
        assert not answer.failed, answer.text
        return answer.text

    async def map(self, *units, frame="A1", **more):
        return await self.wrote("plan", item("plan", kind="programme_plan", for_=frame, outline=list(units), **more))


@pytest.fixture
async def begun(course):  # noqa: F811
    made = _Course(course)
    await made.wrote("start", item("set", attribute="learning:language", fields={"value": "es"}))
    return made


def _label(key, **fields):
    return item("set", attribute="learning:item_label", key=key, fields=fields, why="correction: toy label")


def _can_do(key, **fields):
    return item("set", attribute="learning:can_do", key=key, fields=fields, why="correction: toy label")


async def test_a_map_of_the_first_half_alone_is_told_what_the_second_half_holds(begun):
    said = await begun.map({"what": "toy unit", "size": 4, "items": ["G01", "H01"], "can_dos": ["CD002"]})
    assert "written" in said and MISSING in said
    assert "A1+ grammar (1): G02; A1+ can-dos of speaking (1): CD003. What" in said
    assert "A1 " not in said.split(MISSING)[1].split("What is left out")[0]
    assert "CD001" not in said                                      # a can-do of listening: a map takes none


async def test_the_count_asks_for_no_full_level_and_names_the_version_that_mends(begun):
    said = await begun.map({"what": "toy unit", "size": 4, "items": ["G01"]})
    assert "the level need not be filled" in said and "for a map under its check the one that answers the findings" in said


async def test_a_unit_or_a_label_settles_a_point_and_a_mended_map_is_counted_again(begun):
    first = {"what": "toy unit", "size": 4, "items": ["G01"], "can_dos": ["CD002"]}
    assert "A1 sounds (1): H01; A1+ grammar (1): G02; A1+ can-dos of speaking (1): CD003" in await begun.map(first)
    await begun.wrote("intake", _label("H01:listening", excused=True), _label("G02:speaking", value="known_paper"))
    said = await begun.map(first, derived_from="plan-1")
    assert "H01" not in said and "G02" in said                      # on paper only: it still needs a task
    await begun.wrote("intake", _can_do("CD003", value="alone"))
    said = await begun.map(first, {"what": "toy next", "size": 3, "items": ["G02"]}, derived_from="plan-2")
    assert WHOLE in said and MISSING not in said


async def test_the_new_points_stand_beside_the_lessons_of_the_unit_that_brings_them(begun):
    await begun.wrote("intake", _label("G01:reading", value="shaky"))
    said = await begun.map({"what": "toy one", "size": 4, "items": ["G01", "H01"]},
                           {"what": "toy two", "size": 3, "items": ["H01", "G02", "S01"]}, {"what": "toy three"})
    assert "u1 1 in 4 · u2 2 in 3 · u3 0 in no size given; 7 lessons in all" in said


async def test_a_point_held_in_part_is_not_new_and_still_needs_a_place(begun):
    await begun.wrote("intake", _label("G01:writing", value="in_part", check="toy corner"))
    said = await begun.map({"what": "toy one", "size": 4, "items": ["H01"]})
    assert "A1 grammar (1): G01" in said
    assert "u1 1 in 4" in await begun.map({"what": "toy one", "size": 4, "items": ["G01", "H01"]}, derived_from="plan-1")


@pytest.mark.parametrize("speaking, asked", [
    ("said_right", False), ("known_use", False), ("in_part", False), ("shaky", True), ("unknown", True)])
async def test_a_point_whole_on_paper_needs_a_place_when_speech_showed_it_does_not_hold(begun, speaking, asked):
    await begun.wrote("intake", _label("G01:writing", value="known_paper"), _label("G01:speaking", value=speaking))
    said = await begun.map({"what": "toy one", "size": 4, "items": ["H01"]})
    assert ("A1 grammar (1): G01" in said) is asked


async def test_a_point_said_right_is_not_new_and_still_needs_a_place_for_writing(begun):
    await begun.wrote("intake", _label("G01:speaking", value="said_right"))
    assert "A1 grammar (1): G01" in await begun.map({"what": "toy one", "size": 4, "items": ["H01"]})
    assert "u1 1 in 4" in await begun.map({"what": "toy one", "size": 4, "items": ["G01", "H01"]}, derived_from="plan-1")


async def test_a_unit_plan_is_not_counted(begun):
    said = await begun.wrote("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=[
        {"what": "toy line", "practice": "toy scene"}]))
    assert "counted by code" not in said


async def test_a_read_that_fails_costs_the_count_and_not_the_plan(begun, monkeypatch):
    async def gone(*args):
        raise RuntimeError("toy failure")

    monkeypatch.setattr(begun.kit.store, "read_pack_part", gone)
    said = await begun.map({"what": "toy unit", "size": 4})
    assert "written as plan-1" in said and "was not counted: a read failed" in said and MISSING not in said


def _counted(frame, held, outline=({},)):
    parts = parts_of(PACK)
    return MAP_COUNT.say(frame, held, {n: parts[n] for n in MAP_COUNT.reads(frame, held, tuple(parts))}, outline)


def test_each_skill_counts_from_where_it_stands_to_the_end_of_the_frame():
    said = _counted("A2", facts(reading="A2", speaking="A1+", writing="pre_A1", listening="A2"))
    assert "CD002" not in said and "CD003" in said and "CD004" in said      # reading has passed its half-level
    assert "A1 grammar (1): G01" in said and "A2 sounds (1): S01" in said and "A2+ grammar (1): G03" in said
    assert "G04" not in said and "F01" not in said                         # retired; past the frame


def test_with_no_pack_only_the_load_is_told_and_odd_entries_break_nothing():
    odd = ({"items": "G01", "size": "four"}, {"items": ["toy form", "toy form"], "can_dos": None, "size": 2.0}, {})
    assert MAP_COUNT.say("A1", facts(), {}, odd).startswith(
        "new grammar points, phrases and sounds in each unit's lessons: u1 0 in no size given · u2 1 in 2 · u3 0 in no")
    assert MAP_COUNT.say("A1", facts(), {}, ()) == "" and MAP_COUNT.reads("toy frame", facts(), ("phrases",)) == ()


@pytest.mark.parametrize("frame, level, ahead", [
    ("A1", "pre_A1", ["A0", "A1"]), ("A1", "A0", ["A0", "A1"]), ("A1", "A1", ["A1"]), ("A2", "A1", ["A1", "A2", "A2+"]),
    ("B1", "B1", ["B1"]), ("B2", "B2", ["B2"]), ("C1", "B2+", ["C1"]), ("C2", "C2", ["C2", "C2+"]), ("C2", "beyond", [])])
def test_a_frame_ends_with_the_last_half_level_the_pack_has_of_it(frame, level, ahead):
    pack, = parse_packs(under(ladder_files()), load_yaml_text)
    parts, held = parts_of(pack), facts(**{skill: level for skill in ("reading", "speaking", "writing")})
    reads = MAP_COUNT.reads(frame, held, tuple(parts))
    said = MAP_COUNT.say(frame, held, {name: parts[name] for name in reads}, ({},))
    assert [half for half in LADDER if f"{half} grammar (1): G100{LADDER.index(half)}" in said] == ahead
    assert [name for name in reads if name.startswith("cando")] == [f"cando-{half_slug(half)}" for half in ahead]
