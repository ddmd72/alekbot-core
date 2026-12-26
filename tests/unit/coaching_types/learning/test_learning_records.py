"""Learning's vocabulary through the kernel's write service and store (COACHING_PLATFORM_RFC §5.3.1, §5.6.1): a course's
first records, written as the tutor's tool calls are, read back as stored. The descriptor is the shipped one with the
texts its steps name taken as served; `COACHING_TYPES` stays empty, so none of this runs live. Every value is invented."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.adapters.firestore_coaching_store import FirestoreCoachingStore
from src.domain.coaching.envelope import TurnRef
from src.domain.coaching.names import Modality, PlanKind
from src.domain.coaching.projection import DocName
from src.domain.coaching.records import ProgrammeRoot
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.run import CoachingRun
from src.domain.coaching.store_schema import StoreSchema
from src.domain.coaching.summary import RunKind, render_summary
from src.domain.coaching.validation import TypeAssets
from src.infrastructure.coaching.coaching_tool import build_coaching_declaration
from src.services.coaching.after_write import AfterWriteDispatch
from src.services.coaching.programme_reader import ProgrammeReader
from src.services.coaching.write_service import CoachingWriteService
from tests.support.coaching_store_kit import CLIENT_DAYS, PROJECTS, SLUG, USER, CoachingStoreKit
from tests.support.shipped_coaching_types import shipped_descriptors
from tests.unit.coaching.write_world import DAY, MORNING, ZONE, Clock, item

# The shipped type without its rule of a unit's lines: the plans here, and of the tests that import this, are of other things
# and have no scene for Lelik. The rule is tested over the type as it ships in `test_plan_scenes.py` and `test_call_waiting.py`.
LEARNING = replace(next(d for d in shipped_descriptors() if d.package == "learning"), unit_plan_rule=None)
TEXTS = frozenset(use.skill for use in LEARNING.steps.uses) | {t for box in LEARNING.boxes for t in box.texts}
REGISTRY = CoachingRegistry.build([TypeRegistration(LEARNING, TypeAssets(TEXTS, TEXTS))])
ANSWER = "Respuesta número uno."


class Course:
    def __init__(self, kit_db) -> None:
        db = CoachingStoreKit(kit_db).db
        self.store = FirestoreCoachingStore(db, PROJECTS, CLIENT_DAYS, StoreSchema.of([LEARNING]))
        self.writes = CoachingWriteService(self.store, REGISTRY, AfterWriteDispatch({}).dispatch, clock=Clock())

    async def write(self, step, *records, turn="t-1", days=0):
        run = CoachingRun(user_id=USER, slug=SLUG, package="learning", zone=ZONE, now=MORNING + timedelta(days=days),
                          origin="chat", modality=Modality.TYPED, turn=TurnRef(turn, 1, 0, 1), turn_text=ANSWER,
                          asked_text="Toy question one?")
        return await self.writes.write(run, {"step": step, "records": list(records)})

    async def value(self, attribute, key=None, keyed=False):
        read = await self.store.read_projection(USER, SLUG, (attribute,), keys={attribute: (key,)} if keyed else None)
        doc = read.docs.get(DocName(attribute, key) if keyed else DocName(attribute))
        return doc.value(key) if doc is not None else None


@pytest.fixture
async def course(kit_db):
    made = Course(kit_db)
    await made.store.create_root(USER, SLUG, ProgrammeRoot(package="learning", form_version=1, created_at=MORNING,
                                                           start_on=DAY))
    return made


def test_the_shipped_descriptor_registers_with_its_step_texts_written():
    assert REGISTRY.problems() == ()
    fields = build_coaching_declaration(LEARNING)["parameters"]["properties"]["records"]["items"]["properties"]["fields"]
    assert {"skill", "help", "minutes", "next_check", "can_do", "score"} <= set(fields["properties"])


async def _summary(course, **over):
    read = await ProgrammeReader(course.store, REGISTRY, {}).read(USER, SLUG, "learning", DAY, DAY)
    return render_summary(replace(read, **over), RunKind.CHAT)


async def test_a_new_course_names_its_intake_text_and_what_the_start_asks_before_anything_is_written(course):
    first = await _summary(course)
    assert first.steps == ("start",) and "use_skill coach-intake" in first.text.split("\n")[0]
    assert "- learning:language: open" in first.text and "- rhythm: open" in first.text


async def test_after_a_units_last_line_the_summary_names_the_text_of_its_end(course):
    text = (await _summary(course, unit_in_progress=True)).text
    assert "the unit's end comes next" in text and "use_skill coach-unit-end" in text


def test_a_field_whose_owners_take_the_same_few_words_says_them():
    item = build_coaching_declaration(LEARNING)["parameters"]["properties"]["records"]["items"]["properties"]
    fields = item["fields"]["properties"]
    assert fields["break_kind"] == {"type": "string", "description": "one of: ordinary, illness_or_loss"}
    assert fields["practice"]["description"] == "one of: none, a_little"
    # `value` and `help` mean another thing for each owner, and a day has no words.
    assert not {"description"} & {*fields["value"], *fields["help"], *fields["resumes_on"]}


def test_an_outlines_line_declares_the_unit_fields_and_the_length_a_call_takes():
    items = build_coaching_declaration(LEARNING)["parameters"]["properties"]["records"]["items"]["properties"]
    line = items["outline"]["items"]["properties"]
    assert {"what", "lineage", "kind", "size", "success", "items", "can_dos", "check_tasks", "call", "call_gives", "practice", "talk",
            "pace", "to_understand", "ask_once", "line"} == set(line)
    assert line["line"] == {"type": "integer",
                            "description": "the number of a line of the version in derived_from; a new line has none"}
    assert line["size"] == {"type": "number"} and "enum" not in str(line)
    maximum = next(f.maximum for f in LEARNING.vocabulary.plan_fields.line_fields if f.name == "call")
    assert line["call"]["description"] == f"up to {maximum:g} characters"


async def test_a_unit_plan_keeps_what_holds_and_names_the_lines_fields_it_left_out_or_cut(course):
    outline = [{"what": "toy task one", "items": ["G001", {"id": "G002"}, "G003 new"], "can_dos": ["toy-can-do"]},
               {"what": "toy task two", "call": "x" * 2001, "check_tasks": [{"id": "toy-check"}]}]
    saved = await course.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=outline, in_force=True))
    assert not saved.failed, saved.text
    assert "G003 new" in saved.text and "'G002'" in saved.text and "in field 'items'" in saved.text
    assert "line 2: of the 2001 characters of call the first 2000 fit" in saved.text
    assert "line 2: " in saved.text and "in field 'check_tasks'" in saved.text and "x" * 81 not in saved.text
    [plan] = (await course.store.plans(USER, SLUG, PlanKind.UNIT_PLAN, "u1")).records
    assert plan.outline == ({"what": "toy task one", "items": ("G001",), "can_dos": ("toy-can-do",)},
                            {"what": "toy task two", "call": "x" * 2000})
    assert 'items: "G001"' in (await _summary(course)).text


async def test_the_starts_facts_are_stored_and_a_lesson_length_out_of_bounds_is_refused(course):
    done = await course.write("start", item("set", attribute="learning:language", fields={"value": "es"}),
                              item("set", attribute="learning:lesson_length", fields={"minutes": 45}))
    assert not done.failed, done.text
    assert (await course.value("learning:language")).fields == {"value": "es"}
    assert (await course.value("learning:lesson_length")).fields == {"minutes": 45}
    for minutes in (9, 241):
        refused = await course.write("start", item("set", attribute="learning:lesson_length",
                                                   fields={"minutes": minutes}), turn=f"t-{minutes}", days=1)
        assert "from 10 to 240" in refused.text
    unknown = await course.write("start", item("set", attribute="learning:language", fields={"value": "Spanish"}),
                                 turn="t-5", days=1)
    assert "es, other" in unknown.text
    assert (await course.value("learning:lesson_length")).fields == {"minutes": 45}


async def test_a_level_is_provisional_from_the_intake_and_confirmed_by_the_early_check(course):
    def placed(half, standing):
        return item("set", attribute="learning:level", key="reading", value=half, standing=standing)

    opened = await course.write("learning:level_change", item("set", attribute="bound_for", value="intake"))
    assert not opened.failed, opened.text
    first = await course.write("intake", placed("A2", "measured"))
    assert not first.failed, first.text
    level = await course.value("learning:level", "reading")
    assert (level.fields, level.standing) == ({"value": "A2"}, "provisional")     # the intake places, it concludes nothing
    await course.write("learning:early_check", placed("A1+", "confirmed"), turn="t-2", days=14)
    level = await course.value("learning:level", "reading")
    assert (level.fields, level.standing) == ({"value": "A1+"}, "confirmed")      # a lower finding is not refused


async def test_the_intake_cannot_end_before_every_skill_is_placed_and_the_first_language_known(course):
    refused = await course.write("intake", item("set", attribute="bound_for", value="goals"))
    for name in ("learning:level:listening", "learning:level:writing", "learning:first_language"):
        assert name in refused.text
    assert await course.value("bound_for") is None


async def test_what_the_learner_did_is_stored_with_its_skill_and_its_source(course):
    done = await course.write(
        "intake", item("observe", kind="learning:sample", fields={"skill": "writing", "help": "alone"}),
        item("observe", kind="learning:verdict", quote="número uno",
             fields={"item": "G06", "skill": "writing", "verdict": "right"}),
        item("set", attribute="learning:item_label", key="G06:writing", fields={"next_check": "2027-03-15"}))
    assert not done.failed, done.text
    latest = (await course.store.read_projection(USER, SLUG, ("bound_for",))).latest_evidence
    assert latest["learning:sample"].source.kind == "turn" and latest["learning:sample"].answer_text == ANSWER
    assert latest["learning:verdict"].source.kind == "turn_quote"
    label = await course.value("learning:item_label", "G06:writing", keyed=True)
    assert label.fields == {"next_check": DAY + timedelta(days=7)}                # a check is set before anything is known


@pytest.mark.parametrize("kind, taken", [("learning:can_do_attempt", True), ("learning:task_step", True),
                                         ("learning:sample", False)])
def test_an_attempt_may_be_marked_as_not_managed_and_a_sample_may_not(kind, taken):
    spec = next(k for k in LEARNING.vocabulary.evidence_kinds if k.id == kind)
    assert ("not_done" in next(f for f in spec.fields if f.name == "help").values) is taken
