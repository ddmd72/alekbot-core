"""A call that measures (COACHING_PLATFORM_RFC §5.6.2; `call_measure.py`): which calls get such a task and from what, how
the mark travels to the voice partner's block and to the call's review, and what the review may record. From facts, and
over a stored course through the real hooks, kernel and store kit. Every value is a marker."""
from datetime import datetime, timezone
from functools import partial

import pytest

from src.adapters.filesystem_skill_loader import SYSTEM_SKILLS_ROOT
from src.composition import coaching_setup
from src.composition.coaching_setup import learning_call_course
from src.domain.call_text_file import CallTextEntry
from src.domain.call_text_markdown import render_call_text_file
from src.domain.coaching.api import SittingLine
from src.domain.coaching_types.learning import call_desk_texts as call_texts
from src.domain.coaching_types.learning.call_course import INTAKE_TASK, UNIT_TASK, call_course
from src.domain.coaching_types.learning.call_measure import HEARD_ALONE, MEASURE_FRAMING, Measure, review_of_measure
from src.domain.coaching_types.learning.kept_call import TASK_FIELD, TASK_MAX, CallTask, task_of, with_task
from src.domain.coaching_types.learning.tutor_call_block import (COURSE_BLOCK_FRAMING, COURSE_MEASURE_FRAMING,
                                                                 LessonLists, render_course_block)
from src.domain.coaching_types.learning.tutor_call_review_texts import (TASK_HEADING, TUTOR_CALL_RUN_ORIGIN,
                                                                        course_event_header, with_must_say)
from src.domain.project_turn_keys import RECORD_DAY_KEY, RUN_FILE_KEY, RunFile
from src.domain.turn_identity import TURN_ID_CONTEXT_KEY
from src.services.coaching.call_reader import CallReader
from tests.support.coaching_store_kit import SLUG, USER, value
from tests.support.learning_kit import facts
from tests.unit.coaching.write_world import ZONE, item
from tests.unit.coaching_types.learning.lesson_world import LessonWorld
from tests.unit.coaching_types.learning.test_learning_records import REGISTRY

LINE = SittingLine("plan-1", 1, "u1", 1, "u1:l1")
INTAKE = value("b1", "bound_for", {"value": "intake"})
CHECKED = CallTask("Toy task one", LINE, Measure.CHECK, ("toy-check-1", "toy-check-2"))
UNIT = CallTask("Toy task two", None, Measure.UNIT)
SPENT = ({"what": "Toy final  task"}, ({"call": "Toy call one"}, {"what": "Toy line"}))


# ----------------------------------------------------------------------------- which call measures, and what


def test_a_line_with_check_tasks_makes_its_call_a_measure_of_them():
    line = (LINE, {"call": "Toy task one", "check_tasks": ("toy-check-1", "toy-check-2")})
    assert call_course(facts(), True, line, None, True).task == CHECKED
    assert call_course(facts(), True, None, line, False).task == CHECKED


def test_every_call_of_the_intake_is_a_first_sample_whatever_the_day_held():
    asked = call_course(facts(INTAKE), True, None, None, False).task
    assert asked == CallTask(INTAKE_TASK, None, Measure.INTAKE)
    assert call_course(facts(INTAKE), True, None, (LINE, {"call": "Toy task"}), True).task == asked      # the trial's day
    assert call_course(facts(INTAKE), False, None, None, False).task is None                            # paused: practice
    later = value("b1", "bound_for", {"value": "goals"})
    after = call_course(facts(later), True, None, None, False).task                                     # over, no unit planned
    assert after.practice and after.measure is None


def test_the_intakes_task_names_the_soonest_situation_still_ahead():
    held = facts(INTAKE, value("s1", "situations", {"text": "Toy situation undated"}, key="s1"),
                 value("s2", "situations", {"text": "Toy  situation near", "date": "2027-04-01"}, key="s2"),
                 value("s3", "situations", {"text": "Toy situation past", "date": "2027-03-01", "outcome": "done"}, key="s3"),
                 value("s4", "situations", {"text": "Toy situation dropped", "date": "2027-03-02"}, key="s4", status="ended"))
    task = call_course(held, True, None, None, False).task
    assert task.text == f"{INTAKE_TASK} The situation: Toy situation near" and len(task.text) <= TASK_MAX


@pytest.mark.parametrize("spent, text", [
    (SPENT, UNIT_TASK + "Toy final task"),
    (({}, SPENT[1]), "Toy call one"),                              # no map: the last call the plan had
    (({}, ({"what": "Toy line"},)), None),
])
def test_after_the_last_line_a_call_has_the_units_own_task(spent, text):
    task = call_course(facts(), True, None, None, False, spent=spent).task
    assert task == (CallTask(text, None, Measure.UNIT) if text else None)


def test_the_evening_of_the_last_line_still_has_that_lines_task():
    today = (LINE, {"call": "Toy task one"})
    assert call_course(facts(), True, today, None, True, spent=SPENT).task == CallTask("Toy task one", LINE)


# ----------------------------------------------------------------------------- the mark on its way


@pytest.mark.parametrize("task", [CHECKED, UNIT, CallTask("Toy \"task\"", LINE)])
def test_a_measure_is_read_back_from_its_record_and_from_the_kept_file(task):
    call = render_call_text_file("Toy call", datetime(2027, 3, 8, tzinfo=timezone.utc), 60, "", [CallTextEntry("a", "b")])
    assert CallTask.from_record(task.to_record()) == task
    assert task_of(with_must_say(with_task(call, task), ())) == task


def test_a_task_of_no_line_and_no_measure_and_a_broken_mark_are_no_task():
    assert CallTask.from_record({"text": "Toy task"}) is None
    for change in ({"measure": "toy"}, {"checks": "toy-check-1"}, {"checks": [1]}, {"checks": None}):
        assert CallTask.from_record({**CHECKED.to_record(), **change}) is None
    assert set(CallTask("Toy task", LINE).to_record()) == {"text", "line", "plan", "version", "attempt"}   # as before


def test_the_block_of_a_measure_says_so_and_any_other_stays_as_it_was():
    measured = render_course_block({}, "", LessonLists(), "Toy task one", Measure.CHECK)
    plain = render_course_block({}, "", LessonLists(), "Toy task one")
    assert f'    task: "{HEARD_ALONE}Toy task one"\n    measure: "check"\n' in measured
    assert measured.startswith(COURSE_MEASURE_FRAMING) and MEASURE_FRAMING in measured
    assert plain.startswith(COURSE_BLOCK_FRAMING) and "measure" not in plain and HEARD_ALONE not in plain
    # The two never stand together: the lists are what a lesson's task works with, and wait in a measure.
    works_with = "the lists below are what it works with"
    assert works_with in plain and works_with not in measured


def test_a_task_as_long_as_a_line_may_hold_is_whole_in_a_measures_block():
    long = "x" * TASK_MAX
    assert f'"{HEARD_ALONE}{long}"' in render_course_block({}, "", LessonLists(), long, Measure.UNIT)


def test_the_review_of_a_measure_is_sent_to_the_text_with_the_scale_and_told_which_check_tasks():
    header = course_event_header("toy.md", review_of_measure(CHECKED.measure, CHECKED.checks))
    for said in ("check_tasks", '["toy-check-1", "toy-check-2"]', "coach-block-check", "learning:check_task", TASK_HEADING):
        assert said in header
    assert "coach-intake" in review_of_measure(Measure.INTAKE) and "coach-unit-end" in review_of_measure(Measure.UNIT)
    assert review_of_measure(None) == "" and "coach-block-check" not in course_event_header("toy.md")


@pytest.mark.parametrize("measure", list(Measure))
def test_the_text_a_measures_review_is_sent_to_ships(measure):
    [name] = [folder.name for folder in SYSTEM_SKILLS_ROOT.glob("coach-*") if folder.name in review_of_measure(measure)]
    assert (SYSTEM_SKILLS_ROOT / name / "SKILL.md").is_file()


# ----------------------------------------------------------------------------- over a stored course


def _course_of(world, monkeypatch):
    monkeypatch.setattr(coaching_setup, "CallReader", partial(CallReader, clock=world.clock))
    return learning_call_course(REGISTRY, world.store)


async def test_a_call_of_the_stored_intake_and_after_the_stored_units_last_line(kit_db, monkeypatch):
    world = await LessonWorld(kit_db).begin((), bound_for="intake")
    of = _course_of(world, monkeypatch)
    assert (await of(USER, SLUG, ZONE)).task == CallTask(INTAKE_TASK, None, Measure.INTAKE)
    await world.acquainted()
    turn = await world.turn()
    await world.wrote(turn.coaching("goals", item("set", attribute="bound_for", value="unit_plan")))
    await world.wrote(turn.coaching("goals", item("set", attribute="frame", fields={"value": "A1"})))
    await world.plan(({"what": "Toy line one", "call": "Toy call one"},))
    lesson = await world.turn()
    await world.wrote(lesson.lesson("open"))
    await world.wrote(lesson.lesson("close", line_ran="yes", evidence=[{"kind": "sample", "fields": {
        "skill": "writing", "help": "alone"}}]))
    assert world.next_line() is None
    assert (await of(USER, SLUG, ZONE)).task.measure is None                    # that evening: the lesson's own
    world.night()
    assert (await of(USER, SLUG, ZONE)).task == CallTask("Toy call one", None, Measure.UNIT)
    turn = await world.turn()
    await world.wrote(turn.coaching("plan", item("plan", kind="programme_plan", for_="A1", in_force=True,
                                                 outline=[{"what": "Toy final task"}], why="correction: toy reason")))
    assert (await of(USER, SLUG, ZONE)).task.text == "Toy call one"             # the map is still being checked
    [plan] = [k for k, p in world.kit.raw("coaching_plans").items() if p["plan_kind"] == "programme_plan"]
    await world.kit.append(value("val-map", "programme_plan", {"plan": plan, "version": 1}, on=world.today()))
    world.kit.meter.take()
    assert (await of(USER, SLUG, ZONE)).task == CallTask(UNIT_TASK + "Toy final task", None, Measure.UNIT)
    assert world.kit.meter.take() <= 36                     # the interests among them, for the talk of a course with no unit
    await world.wrote(turn.coaching("unit_end", item("set", attribute="unit_result", fields={"result": "met"})))
    assert (await of(USER, SLUG, ZONE)).task == CallTask("Toy call one", None, practice=True)   # judged: practice


async def _review(world, task):
    file = RunFile("projects/toy/calls/call-a.md", "Line marker one\nLine marker number two", {TASK_FIELD: task.to_record()},
                   world.today())
    return await world.turn(learner=False, origin=TUTOR_CALL_RUN_ORIGIN, context={
        TURN_ID_CONTEXT_KEY: "call:call-a", RECORD_DAY_KEY: world.today().isoformat(), RUN_FILE_KEY: file.to_context()})


async def test_the_review_of_a_check_held_in_a_call_records_its_score(kit_db):
    world = await LessonWorld(kit_db).begin()
    turn = await _review(world, CHECKED)
    scored = {"kind": "check_task", "quote": "marker number two",
              "fields": {"task": "toy-check-1", "skill": "speaking", "score": 2, "max": 3}}
    assert not (await turn.lesson("record", evidence=[scored])).failed
    [kept] = world.evidence()
    assert (kept["evidence_kind"], kept["fields"]["score"], kept["source"]["kind"]) == (
        "learning:check_task", 2, "file_quote")


async def test_a_measure_of_no_line_is_evidence_and_never_a_lesson(kit_db):
    world = await LessonWorld(kit_db).begin()
    turn = await _review(world, UNIT)
    sample = {"kind": "sample", "fields": {"skill": "speaking", "help": "alone"}, "quote": "marker number two"}
    kept = await turn.lesson("record", evidence=[sample])
    assert not kept.failed and call_texts.CALL_RECORDED_ALONE in kept.result_str
    refused = await turn.lesson("close", line_ran="yes")
    assert refused.failed and call_texts.CALL_HAS_NO_TASK in refused.result_str and world.lessons() == []
    assert [e["fields"].get("task") for e in world.evidence()] == [None, "Toy task two"]     # the call's own result
