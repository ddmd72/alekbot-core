"""The lines of a unit's plan now that every lesson has its call and the call's sheet is written on the lesson's evening
(COACHING_PLATFORM_RFC §5.6.2): no line has to say anything of a call, `call_gives` may, and what a line was once given for
the voice partner stays readable and is given to no line any more. Over the shipped descriptor whole. Every value is a marker."""
from dataclasses import replace

import pytest

from src.domain.coaching.names import PlanKind
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.validation import TypeAssets
from src.domain.coaching_types.learning.lesson_sheet import sheet_schema
from src.infrastructure.coaching.coaching_tool import build_coaching_declaration
from src.services.coaching.after_write import AfterWriteDispatch
from src.services.coaching.write_service import CoachingWriteService
from tests.support.coaching_store_kit import SLUG, USER
from tests.support.shipped_coaching_types import shipped_descriptors
from tests.unit.coaching.write_world import Clock, item
from tests.unit.coaching_types.learning.test_learning_records import TEXTS, Course, _summary
from tests.unit.coaching_types.learning.test_learning_records import course as course  # noqa: F401 - the fixture

SHIPPED = next(d for d in shipped_descriptors() if d.package == "learning")
PLAN = SHIPPED.vocabulary.plan_fields
OLD_FIELDS = {"call": "Toy scene", "practice": "Toy small scene", "talk": "Toy way", "pace": "slow"}
OLD_LINE = {"what": "Toy line one", "items": ("G01",), **OLD_FIELDS}
BARE = {"what": "Toy line two", "items": ["G02"]}


def _writes(course, descriptor):
    registry = CoachingRegistry.build([TypeRegistration(descriptor, TypeAssets(TEXTS, TEXTS))])
    return CoachingWriteService(course.store, registry, AfterWriteDispatch({}).dispatch, clock=Clock())


@pytest.fixture
def judged(course):  # noqa: F811
    """The course's writes under the shipped descriptor whole."""
    course.writes = _writes(course, SHIPPED)
    return course


@pytest.fixture
async def older(judged):
    """A plan in force from when a line's scene was written ahead: its first line has all four fields, its second none."""
    before = replace(SHIPPED, vocabulary=replace(SHIPPED.vocabulary, plan_fields=replace(PLAN, kept=())))
    new, judged.writes = judged.writes, _writes(judged, before)
    saved = await judged.write("unit_plan", _plan([{**OLD_LINE, "items": ["G01"]}, BARE]),
                               item("set", attribute="bound_for", value="sitting"))
    assert not saved.failed and saved.refused == 0, saved.text
    judged.writes = new
    return judged


def _plan(outline, **args):
    return item("plan", kind="unit_plan", for_="u1", outline=outline, in_force=True, **args)


async def _lines(course: Course, plan="plan-1"):  # noqa: F811
    found = (await course.store.plans(USER, SLUG, PlanKind.UNIT_PLAN, "u1")).records
    return [dict(line) for line in next(p for p in found if p.envelope.id == plan).outline]


async def test_a_plan_that_says_nothing_of_a_call_is_taken_however_many_lines_it_has(judged):
    saved = await judged.write("unit_plan", _plan([{"what": f"Toy line {n}"} for n in range(1, 7)]))
    assert not saved.failed and "; in force" in saved.text and "missing" not in saved.text, saved.text
    assert len(await _lines(judged)) == 6


async def test_a_line_may_say_what_its_call_is_to_show_and_needs_nothing_beside_it(judged):
    saved = await judged.write("unit_plan", _plan([{**BARE, "call_gives": "Toy reason"}]))
    assert not saved.failed and "missing" not in saved.text and "left out" not in saved.text, saved.text
    assert (await _lines(judged))[0]["call_gives"] == "Toy reason"


@pytest.mark.parametrize("name", sorted(OLD_FIELDS))
async def test_a_scene_sent_for_a_line_is_dropped_with_a_word_and_the_plan_stands(judged, name):
    saved = await judged.write("unit_plan", _plan([{**BARE, name: OLD_FIELDS[name]}]))
    assert not saved.failed and "; in force" in saved.text, saved.text
    assert f"line 1: {name}: a line no longer takes this field" in saved.text
    assert name not in (await _lines(judged))[0]


async def test_an_old_lines_scene_comes_along_into_a_new_version_and_goes_by_null(older):
    kept = await older.write("unit_plan", _plan([{"line": 1, "call_gives": "Toy reason"}, {"line": 2}],
                                                derived_from="plan-1"), turn="t-2")
    assert not kept.failed and "no longer takes" not in kept.text, kept.text
    assert (await _lines(older, "plan-2"))[0] == {**OLD_LINE, "call_gives": "Toy reason"}
    gone = await older.write("unit_plan", _plan([{"line": 1, **dict.fromkeys(OLD_FIELDS)}, {"line": 2}],
                                                derived_from="plan-2"), turn="t-3")
    assert not gone.failed, gone.text
    assert (await _lines(older, "plan-3"))[0] == {"what": "Toy line one", "items": ("G01",), "call_gives": "Toy reason"}


async def test_whoever_writes_the_sheet_reads_an_old_lines_scene_in_the_summary(older):
    said = (await _summary(older)).text
    assert all(value in said for value in OLD_FIELDS.values()), said


def test_the_tool_offers_a_line_none_of_the_four_and_says_nothing_of_a_need():
    line = build_coaching_declaration(SHIPPED)["parameters"]["properties"]["records"]["items"]["properties"]["outline"][
        "items"]["properties"]
    assert not set(OLD_FIELDS) & set(line) and "call_gives" in line
    assert SHIPPED.unit_plan_rule is None and set(PLAN.kept) == set(OLD_FIELDS)


def test_what_a_line_says_of_its_call_is_a_part_of_the_sheet_by_the_same_name_and_length():
    [gives] = [spec for spec in PLAN.line_fields if spec.name == "call_gives"]
    assert f"At most {gives.maximum} characters." in sheet_schema()["properties"]["call_gives"]["description"]
