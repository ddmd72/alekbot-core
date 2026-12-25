"""What Learning refuses of a value because of the packs it holds (`src/domain/coaching_types/learning/value_rule.py`), and what
evidence may still name once a pack retired it: through the real write tool and the store kit, over two invented packs, one
that ends with B1 and one from A0 to above C2."""
from dataclasses import replace

import pytest

from src.adapters.filesystem_project_template_loader import (PROJECT_PACKAGES_ROOT, load_project_packages,
                                                             load_yaml_text)
from src.adapters.firestore_coaching_store import FirestoreCoachingStore
from src.composition.coaching_setup import _type_data
from src.domain.coaching.api import Facts
from src.domain.coaching.descriptor import ValueRule
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.store_schema import StoreSchema
from src.domain.coaching.validation import TypeAssets, descriptor_problems
from src.domain.coaching_types.learning.course_pack import parse_packs
from src.domain.coaching_types.learning.descriptor import descriptor
from src.domain.coaching_types.learning.lesson_rule import CourseThings
from src.services.coaching.after_write import AfterWriteDispatch
from src.services.coaching.write_service import CoachingWriteService
from tests.support.coaching_store_kit import CLIENT_DAYS, DAY, PROJECTS, CoachingStoreKit
from tests.support.invented_pack import FILES, ladder_files, pack_files, under
from tests.unit.coaching.write_world import Clock, World, item
from tests.unit.coaching_types.learning.test_pack_use import facts

SHIPPED = _type_data(load_project_packages(PROJECT_PACKAGES_ROOT), "learning")
SHORT, LONG = ladder_files("es", ("A1", "A2", "B1")), ladder_files("en")
LONG["l1/uk_ru.md"] = LONG["l1/uk_ru.md"].replace("- XL1008 · toy error C2+", "- XL1008 · toy error C2+ · retired: 2027-01-05")
LEARNING = descriptor(replace(SHIPPED, packs={**under(SHORT, "es"), **under(LONG, "en")}))
TEXTS = frozenset(use.skill for use in LEARNING.steps.uses) | {t for box in LEARNING.boxes for t in box.texts}


@pytest.fixture
def course(kit_db):
    kit = CoachingStoreKit(kit_db)
    kit.store = FirestoreCoachingStore(kit.db, PROJECTS, CLIENT_DAYS, StoreSchema.of([LEARNING]), meter=kit.meter)
    registry = CoachingRegistry.build([TypeRegistration(LEARNING, TypeAssets(TEXTS, TEXTS))])
    writes = CoachingWriteService(kit.store, registry, AfterWriteDispatch({}).dispatch, clock=Clock())

    async def wrote(step, *records):
        return await writes.write(replace(World.run(None), package="learning"), {"step": step, "records": list(records)})

    kit.wrote = wrote
    return kit


def _language(**fields):
    return item("set", attribute="learning:language", fields=fields)


def _frame(value, why="correction: toy reason"):
    return item("set", attribute="frame", fields={"value": value}, why=why)


@pytest.mark.parametrize("name, code", [("Enish", "en"), (" enish ", "en"), ("EN", "en"), ("esish", "es")])
async def test_other_with_the_name_of_a_language_there_is_a_pack_for_is_refused_and_names_its_code(course, name, code):
    refused = await course.wrote("start", _language(value="other", name=name))
    assert refused.failed and f"write `value` {code} " in refused.text
    assert course.raw("coaching_code_pack_copies") == {}
    assert not (await course.wrote("start", _language(value=code))).failed
    assert course.raw("coaching_code_pack_copies")["pc-1"]["pack"] == code


@pytest.mark.parametrize("fields", [{"value": "other", "name": "Old Enish"}, {"value": "other"}, {"value": "en", "name": "Enish"}])
async def test_another_language_no_name_and_a_code_beside_its_name_stand(course, fields):
    assert not (await course.wrote("start", _language(**fields))).failed


async def test_the_name_told_after_other_is_judged_with_it(course):
    assert not (await course.wrote("start", _language(value="other"))).failed
    late = await course.wrote("start", item("set", attribute="learning:language", fields={"name": "Enish"}, why="correction: toy"))
    assert late.failed and "write `value` en " in late.text


async def test_a_course_aims_as_far_as_the_last_level_of_its_pack_and_no_further(course):
    assert not (await course.wrote("start", _language(value="es"))).failed
    for frame in ("A1", "A2", "B1"):
        assert not (await course.wrote("goals", _frame(frame))).failed
    refused = await course.wrote("goals", _frame("B2"))
    assert refused.failed and "the course's pack ends with B1" in refused.text
    outside = await course.wrote("goals", _frame("A0"))
    assert outside.failed and "takes one of A1, A2, B1, B2, C1, C2" in outside.text       # A0 is part of A1, no aim of its own


@pytest.mark.parametrize("language", [{"value": "en"}, {"value": "other", "name": "toy tongue"}, None])
async def test_the_longest_pack_and_a_course_with_none_may_aim_at_every_level(course, language):
    if language is not None:
        assert not (await course.wrote("start", _language(**language))).failed
    for frame in ("A1", "B2", "C1", "C2"):
        assert not (await course.wrote("goals", _frame(frame))).failed


@pytest.mark.parametrize("level", ["pre_A1", "A0", "A1", "A2", "A2+", "B1", "B2", "C1", "C2", "C2+", "beyond"])
async def test_a_skill_can_be_placed_at_every_half_level_of_the_pack(course, level):
    placed = await course.wrote("intake", item("set", attribute="learning:level", key="reading", fields={"value": level}))
    assert not placed.failed, placed.text


async def test_a_course_goes_from_its_last_half_level_into_the_next_frame_on_a_copy_of_its_own(course):
    await course.wrote("start", _language(value="en"))
    for number, frame in enumerate(("B2", "C1", "C2"), start=2):
        await course.wrote("goals", _frame(frame))
        answer = await course.wrote("plan", item("plan", kind="programme_plan", for_=frame, outline=[{"what": "toy", "size": 2}]))
        assert not answer.failed and f"{frame} grammar (1)" in answer.text
        assert course.raw("coaching_code_pack_copies")[f"pc-{number}"]["serves"] == frame
    assert "C2+ grammar (1): G1008" in answer.text


async def test_an_error_may_name_a_mistake_the_pack_has_retired_since_the_course_copied_it(course):
    assert "XL1008" in LEARNING.value_sets["typical_mistakes"]
    told = await course.wrote("sitting", item("observe", kind="learning:error", quote="toy words", fields={
        "mistake": "XL1008", "skill": "writing"}))
    assert "takes one of" not in told.text
    unknown = await course.wrote("sitting", item("observe", kind="learning:error", quote="toy words", fields={
        "mistake": "XL1099", "skill": "writing"}))
    assert "field 'mistake' takes one of" in unknown.text


def test_what_is_retired_stays_nameable_in_evidence_and_is_in_nothing_a_plan_draws_from():
    files = pack_files({"l1/uk_ru.md": FILES["l1/uk_ru.md"].replace("counts from: never", "retired: 2027-01-05")})
    things = CourseThings(parse_packs(under(files), load_yaml_text))
    held = facts()
    assert {"XL004"} <= set(things.mistakes) and {"XL004"} <= set(things.mistakes_of(held))
    assert "G04" in things.items_of(held) and "G04" not in things.ids and "XL004" not in things.ids
    assert things.items_of(Facts(day=DAY)) == ()


def test_a_rule_asked_of_an_attribute_nobody_declares_or_one_of_open_keys_is_refused_at_start():
    assets = TypeAssets(TEXTS, TEXTS)
    assert descriptor_problems(LEARNING, assets) == ()
    wrong = replace(LEARNING, value_rule=ValueRule({"learning:toy": ("learning:item_label",)}, lambda *_: ""))
    assert descriptor_problems(wrong, assets) == (
        "value_rule: 'learning:item_label' is no attribute with one document",
        "value_rule: 'learning:toy' is no attribute with one document")


# --- a skill's level, and the plan of a level, are held to the course's own pack -------------------------------------


def _level(value, skill="reading"):
    return item("set", attribute="learning:level", key=skill, fields={"value": value})


@pytest.mark.parametrize("language, value, told", [
    ("en", "B2+", "nearest it has are B2 and C1"),      # between two it has
    ("en", "A1+", "nearest it has are A1 and A2"),
    ("es", "A0", "nearest it has is A1"),               # before its first, though the other pack held has it
    ("es", "C1", "nearest it has is B1")])              # past its last
async def test_a_half_level_the_courses_pack_lacks_is_refused_and_those_near_it_are_named(course, language, value, told):
    assert not (await course.wrote("start", _language(value=language))).failed
    refused = await course.wrote("intake", _level(value))
    assert refused.failed and told in refused.text and f"has no {value}" in refused.text
    assert "`pre_A1`" in refused.text and "`beyond`" in refused.text


@pytest.mark.parametrize("value", ["pre_A1", "A1", "A2", "B1", "beyond"])
async def test_the_half_levels_of_the_pack_and_the_two_ends_stand(course, value):
    await course.wrote("start", _language(value="es"))
    assert not (await course.wrote("intake", _level(value))).failed


async def test_a_language_with_no_pack_takes_every_half_level(course):
    await course.wrote("start", _language(value="other", name="toy tongue"))
    assert not (await course.wrote("intake", _level("B2+"))).failed


async def test_a_skill_nobody_heard_yet_is_written_with_no_level(course):
    await course.wrote("start", _language(value="es"))
    heard = await course.wrote("intake", item("set", attribute="learning:level", key="listening", standing="not_shown"))
    assert not heard.failed, heard.text


def test_no_level_or_aim_a_course_on_the_shipped_spanish_pack_may_write_today_is_refused():
    rule = descriptor(SHIPPED).value_rule.problem
    course_ = facts(language="es")
    for level in ("pre_A1", "A1", "A1+", "A2", "A2+", "B1", "B1+", "B2", "beyond"):
        assert rule("learning:level", {"value": level}, course_) == ""
    assert [rule("frame", {"value": frame}, course_) for frame in ("A1", "A2", "B1", "B2")] == [""] * 4


async def test_a_plan_for_a_level_past_the_courses_pack_is_refused_and_makes_no_copy(course):
    await course.wrote("start", _language(value="es"))

    def plan(level):
        return item("plan", kind="programme_plan", for_=level, outline=[{"what": "toy", "size": 2}])

    refused = await course.wrote("plan", plan("B2"))
    assert refused.failed and "the course's pack ends with B1" in refused.text
    assert set(course.raw("coaching_code_pack_copies")) == {"pc-1"} and course.raw("coaching_plans") == {}
    assert not (await course.wrote("plan", plan("B1"))).failed


async def test_a_unit_named_as_a_level_is_no_aim(course):
    await course.wrote("start", _language(value="es"))
    told = await course.wrote("unit_plan", item("plan", kind="unit_plan", for_="C1", outline=[{"what": "toy"}]))
    assert "pack ends with" not in told.text
