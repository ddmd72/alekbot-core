"""What a unit's plan is refused for (`domain/coaching_types/learning/plan_scenes.py`, COACHING_PLATFORM_RFC §5.6.2): from
its lines alone, and as the coach's write is answered over the shipped descriptor. Every value is a marker."""
from dataclasses import replace

import pytest

from src.domain.coaching.names import PlanKind
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.validation import TypeAssets
from src.domain.coaching_types.learning.plan_scenes import scene_problems
from src.services.coaching.after_write import AfterWriteDispatch
from src.services.coaching.write_service import CoachingWriteService
from tests.support.coaching_store_kit import SLUG, USER
from tests.support.shipped_coaching_types import shipped_descriptors
from tests.unit.coaching.write_world import Clock, item
from tests.unit.coaching_types.learning.test_learning_records import TEXTS, Course
from tests.unit.coaching_types.learning.test_learning_records import course as course  # noqa: F401 - the fixture

CALL = {"call": "Toy scene", "call_gives": "Toy reason"}
PRACTICE, BARE = {"practice": "Toy scene"}, {"what": "Toy line"}
SHIPPED = next(d for d in shipped_descriptors() if d.package == "learning")


@pytest.mark.parametrize("outline", [
    [], [PRACTICE], [PRACTICE, PRACTICE], [PRACTICE, PRACTICE, CALL], [PRACTICE, PRACTICE, CALL, PRACTICE, PRACTICE],
    [CALL] * 4], ids=["empty", "one", "two", "by-the-third", "between", "all-calls"])
def test_a_plan_with_a_scene_on_every_line_and_no_three_without_a_call_holds(outline):
    assert scene_problems(outline, ()) == ()


@pytest.mark.parametrize("outline, says", [
    ([PRACTICE, BARE, {"call": " ", "practice": ""}], ["lines 2 and 3: no scene for Lelik", "lines 1 to 3: no call among them"]),
    ([{**CALL, **PRACTICE}], ["line 1: both call and practice"]),
    ([{"call": "Toy scene"}], ["line 1: a call without call_gives"]),
    ([CALL, *[PRACTICE] * 3, CALL, *[PRACTICE] * 4], ["lines 2 to 4: no call among them", "lines 6 to 9: no call among them"]),
], ids=["neither", "both", "no-reason", "runs"])
def test_a_refusal_names_the_lines_and_what_to_write(outline, says):
    problems = scene_problems(outline, ())
    assert len(problems) == len(says) and all(p.startswith(s) for p, s in zip(problems, says))


@pytest.mark.parametrize("line", [{**CALL, **PRACTICE}, {"call": "Toy scene"}], ids=["both", "no-reason"])
def test_a_call_that_may_be_mended_into_a_practice_is_told_of_the_run_it_could_leave(line):
    [said] = scene_problems([PRACTICE, PRACTICE, line], ())
    assert "of any 3 lines running one stays a call" in said
    [freed] = scene_problems([PRACTICE, PRACTICE, line], ["how_coached:wish-2"])
    assert "lines running" not in freed


def test_only_the_learners_own_word_on_calls_lifts_the_run_and_nothing_else():
    assert scene_problems([PRACTICE] * 5, ["how_coached:wish-2"]) == ()
    assert len(scene_problems([PRACTICE] * 5, ["goals:goal-1", "situations:situ-1"])) == 1
    assert len(scene_problems([BARE, CALL, {"call": "Toy"}], ["how_coached:wish-2"])) == 2


# ----------------------------------------------------------------------------- the coach's write


@pytest.fixture
def judged(course):  # noqa: F811
    """The course's writes under the shipped descriptor whole."""
    registry = CoachingRegistry.build([TypeRegistration(SHIPPED, TypeAssets(TEXTS, TEXTS))])
    course.writes = CoachingWriteService(course.store, registry, AfterWriteDispatch({}).dispatch, clock=Clock())
    return course


def _plan(outline, **args):
    return item("plan", kind="unit_plan", for_="u1", outline=outline, **args)


async def test_a_refused_plan_is_not_saved_and_what_was_left_out_is_said_beside_it(judged: Course):
    lines = [PRACTICE, {"practice": {"no": "text"}}, {"practice": "toy " * 600}]
    answer = await judged.write("unit_plan", _plan(lines, in_force=True))
    assert answer.failed and "line 2: no scene for Lelik" in answer.text and "line 2: field 'practice' takes text" in answer.text
    assert "line 3: no scene" not in answer.text and "line 3: of the 2399 characters of practice the first 1999 fit" in answer.text
    assert "lines 1 to 3: no call among them" in answer.text
    assert (await judged.store.plans(USER, SLUG, PlanKind.UNIT_PLAN, "u1")).records == ()


async def test_a_wish_written_before_or_in_the_same_call_lifts_the_run_when_the_plan_cites_it(judged: Course):
    wish = item("add", attribute="how_coached", fields={"text": "Toy: no calls"}, **{"as": "w"})
    unnamed = await judged.write("unit_plan", wish, _plan([PRACTICE] * 3))
    assert unnamed.refused == 1 and "no call among them" in unnamed.text
    here = await judged.write("unit_plan", {**wish, "fields": {"text": "Toy: none, please"}}, _plan([PRACTICE] * 3, cites=["$w"]))
    assert not here.failed and here.refused == 0, here.text
    named = await judged.write("unit_plan", _plan([PRACTICE] * 4, cites=["how_coached:wish-1"]))
    assert not named.failed and named.refused == 0, named.text
    guessed = await judged.write("unit_plan", _plan([PRACTICE] * 5, cites=["how_coached:wish-9"]))
    assert guessed.refused == 1                                                      # no such entry is on record


async def test_a_map_is_not_judged_by_the_rule_of_a_units_lines(judged: Course):
    answer = await judged.write("plan", item("plan", kind="programme_plan", for_="A1", outline=[{"what": "Toy unit"}] * 4))
    assert "no scene" not in answer.text and "no call among" not in answer.text


async def test_a_plan_in_force_from_before_stands_until_the_next_version_is_saved(judged: Course):
    older = CoachingRegistry.build([TypeRegistration(replace(SHIPPED, unit_plan_rule=None), TypeAssets(TEXTS, TEXTS))])
    new, judged.writes = judged.writes, CoachingWriteService(judged.store, older, AfterWriteDispatch({}).dispatch, clock=Clock())
    assert not (await judged.write("unit_plan", _plan([BARE] * 4, in_force=True))).failed
    judged.writes = new
    assert not (await judged.write("sitting", item("add", attribute="requests", fields={"text": "Toy wish"}))).failed
    [stands] = (await judged.store.plans(USER, SLUG, PlanKind.UNIT_PLAN, "u1")).records
    assert len(stands.outline) == 4
    assert (await judged.write("unit_plan", _plan([BARE] * 4, in_force=True, why="correction: toy"))).failed
