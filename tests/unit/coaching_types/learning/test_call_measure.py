"""A call that measures (COACHING_PLATFORM_RFC §5.6.2; `call_measure.py`): which calls get such a task and from what, how
the mark travels to the voice partner's block and to the call's review, and what the review may record. From facts, and
over a stored course through the real hooks, kernel and store kit. Every value is a marker."""
from dataclasses import replace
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
from src.domain.coaching_types.learning.call_course import INTAKE_TASK, INTAKE_TASKS, UNIT_TASK, WAITING_TALK, call_course
from src.domain.coaching_types.learning.call_measure import HEARD_ALONE, MEASURE_FRAMING, Measure, review_of_measure
from src.domain.coaching_types.learning.lesson_sheet import OpenedSheet
from src.domain.coaching_types.learning.kept_call import TASK_FIELD, TASK_MAX, CallTask, task_of, with_task
from src.domain.coaching_types.learning.tutor_call_block import (COURSE_BLOCK_FRAMING, COURSE_MEASURE_FRAMING,
                                                                 render_course_block)
from src.domain.coaching_types.learning.tutor_call_review_texts import (SHEET_HEADING, TASK_HEADING, TUTOR_CALL_RUN_ORIGIN,
                                                                        CallKind, course_event_header, with_must_say)
from src.domain.project_turn_keys import RECORD_DAY_KEY, RUN_FILE_KEY, RunFile
from src.domain.turn_identity import TURN_ID_CONTEXT_KEY
from src.services.coaching.call_reader import CallReader
from tests.support.coaching_store_kit import SLUG, USER, value
from tests.support.learning_kit import facts
from tests.unit.coaching.write_world import ZONE, item
from tests.unit.coaching_types.learning.lesson_world import ANY_SHEET, LessonWorld
from tests.unit.coaching_types.learning.test_call_plays_its_sheet import CHECK, SHEET, _key, _lesson
from tests.unit.coaching_types.learning.test_learning_records import REGISTRY

LINE = SittingLine("plan-1", 1, "u1", 1, "u1:l1")
INTAKE = value("b1", "bound_for", {"value": "intake"})
CHECKED = CallTask("Toy task one", LINE, Measure.CHECK, ("toy-check-1", "toy-check-2"))
UNIT = CallTask("Toy task two", None, Measure.UNIT)
SPENT = ({"what": "Toy final  task"}, ({"call": "Toy call one"}, {"what": "Toy line"}))


# ----------------------------------------------------------------------------- which call measures, and what


def test_a_sheet_that_looks_for_check_tasks_makes_its_call_a_measure_of_them_and_a_line_alone_does_not():
    line = (LINE, {"call": "Toy task one", "check_tasks": ("toy-check-1", "toy-check-2")})
    two = replace(CHECK, look_for=(*CHECK.look_for, replace(CHECK.look_for[0], id="CHK2")))
    played = call_course(facts(), True, line, (_lesson(sheet=two),), ()).sheet
    assert played == OpenedSheet(_key(), LINE, two)
    assert (played.sheet.measure, played.sheet.checks) == (Measure.CHECK, ("CHK1", "CHK2"))
    assert SHEET.measure is None
    unwritten = call_course(facts(), True, line, (), ())
    assert unwritten.task is None and unwritten.sheet is None


def test_every_call_of_the_intake_is_a_first_sample_whatever_the_day_held():
    asked = call_course(facts(INTAKE), True, None, (), ()).task
    assert asked == CallTask(INTAKE_TASK, None, Measure.INTAKE)
    assert call_course(facts(INTAKE), True, None, (LINE, {"call": "Toy task"}), True).task == asked      # the trial's day
    assert call_course(facts(INTAKE), False, None, (), ()).task is None                            # paused: practice
    later = value("b1", "bound_for", {"value": "goals"})
    after = call_course(facts(later), True, None, (), ()).task                                     # over, no unit planned
    assert after.text.startswith(WAITING_TALK) and after.line is None and after.measure is None


def test_the_second_task_of_the_intake_names_the_soonest_situation_still_ahead():
    held = facts(INTAKE, value("s1", "situations", {"text": "Toy situation undated"}, key="s1"),
                 value("s2", "situations", {"text": "Toy  situation near", "date": "2027-04-01"}, key="s2"),
                 value("s3", "situations", {"text": "Toy situation past", "date": "2027-03-01", "outcome": "done"}, key="s3"),
                 value("s4", "situations", {"text": "Toy situation dropped", "date": "2027-03-02"}, key="s4", status="ended"))
    assert call_course(held, True, None, (), ()).task.text == INTAKE_TASK                       # the first one has none
    task = call_course(held, True, None, (), (), intake_calls=1).task
    before, after = INTAKE_TASKS[1].split("{refused}")
    assert task.text == (
        f"{before}2. They hold to what they need when it is refused. You are the other side of this situation of theirs, "
        f"and you object once, with a reason: Toy situation near{after}") and len(task.text) <= TASK_MAX


@pytest.mark.parametrize("spent, text", [
    (SPENT, UNIT_TASK + "Toy final task"),
    (({}, SPENT[1]), None),                                        # no map: an old line's call is no final task
    (({}, ({"what": "Toy line"},)), None),
])
def test_after_the_last_line_a_call_has_the_units_own_task(spent, text):
    task = call_course(facts(), True, None, (), (), spent=spent).task
    assert task == (CallTask(text, None, Measure.UNIT) if text else None)


def test_after_the_last_line_its_lessons_call_comes_before_the_units_task():
    course = call_course(facts(), True, None, (_lesson(),), (), spent=SPENT)
    assert course.sheet == OpenedSheet(_key(), LINE, SHEET) and course.task is None


# ----------------------------------------------------------------------------- the mark on its way


@pytest.mark.parametrize("task", [CHECKED, UNIT, CallTask("Toy \"task\"", LINE)])
def test_a_measure_is_read_back_from_its_record_and_from_the_kept_file(task):
    call = render_call_text_file("Toy call", datetime(2027, 3, 8, tzinfo=timezone.utc), 60, "", [CallTextEntry("a", "b")])
    assert CallTask.from_record(task.to_record()) == task
    assert task_of(with_must_say(with_task(call, task), ())) == task


def test_a_task_of_no_line_reads_back_without_a_measure_and_a_broken_mark_is_no_task():
    assert CallTask.from_record({"text": "Toy task"}) == CallTask("Toy task", None)
    for broken in ({}, {"text": ""}, {"text": 1}, {"text": "Toy task", "line": "u1:l1"}, {"text": "Toy task", "practice": True, "line": "u1:l1"}):
        assert CallTask.from_record(broken) is None
    for change in ({"measure": "toy"}, {"checks": "toy-check-1"}, {"checks": [1]}, {"checks": None}):
        assert CallTask.from_record({**CHECKED.to_record(), **change}) is None
    assert set(CallTask("Toy task", LINE).to_record()) == {"text", "line", "plan", "version", "attempt"}   # as before


def test_the_block_of_a_measure_says_so_and_any_other_stays_as_it_was():
    measured = render_course_block({}, "", "Toy task one", measure=Measure.CHECK)
    plain = render_course_block({}, "", "Toy task one")
    assert f'    task: "{HEARD_ALONE}Toy task one"\n    measure: "check"\n' in measured
    assert measured.startswith(COURSE_MEASURE_FRAMING) and MEASURE_FRAMING in measured
    assert plain.startswith(COURSE_BLOCK_FRAMING) and "measure" not in plain and HEARD_ALONE not in plain
    of_no_lesson = "nothing in it has to be got through"                     # a measure is there to be done whole
    assert of_no_lesson in plain and of_no_lesson not in measured


def test_a_task_as_long_as_a_line_may_hold_is_whole_in_a_measures_block():
    long = "x" * TASK_MAX
    assert f'"{HEARD_ALONE}{long}"' in render_course_block({}, "", long, measure=Measure.UNIT)


@pytest.mark.parametrize("kind, heading", [(CallKind.SHEET, SHEET_HEADING), (CallKind.LINE_TASK, TASK_HEADING)])
def test_the_review_of_a_measure_is_sent_to_the_text_with_the_scale_and_told_which_check_tasks(kind, heading):
    header = course_event_header("toy.md", review_of_measure(CHECKED.measure, CHECKED.checks), kind=kind)
    for said in ("check_tasks", '["toy-check-1", "toy-check-2"]', "coach-block-check", "learning:check_task", heading):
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
    evening = await of(USER, SLUG, ZONE)                                        # the lesson's own, until it is in
    assert (evening.sheet.lesson, evening.sheet.sheet.situation) == (world.lessons()[0]["id"], ANY_SHEET["situation"])
    assert evening.task is None
    await world.call_in()
    assert world.next_line() is None
    world.night()
    once_more = CallTask(ANY_SHEET["situation"], None)
    assert (await of(USER, SLUG, ZONE)).task == once_more                       # the unit has no map to take its task from
    turn = await world.turn()
    await world.wrote(turn.coaching("plan", item("plan", kind="programme_plan", for_="A1", in_force=True,
                                                 outline=[{"what": "Toy final task"}], why="correction: toy reason")))
    assert (await of(USER, SLUG, ZONE)).task == once_more                       # the map is still being checked
    [plan] = [k for k, p in world.kit.raw("coaching_plans").items() if p["plan_kind"] == "programme_plan"]
    await world.kit.append(value("val-map", "programme_plan", {"plan": plan, "version": 1}, on=world.today()))
    world.kit.meter.take()
    assert (await of(USER, SLUG, ZONE)).task == CallTask(UNIT_TASK + "Toy final task", None, Measure.UNIT)
    assert world.kit.meter.take() <= 36                     # the interests among them, for the talk of a course with no unit
    await world.wrote(turn.coaching("unit_end", item("set", attribute="unit_result", fields={"result": "met"})))
    assert (await of(USER, SLUG, ZONE)).task == once_more                       # judged: nothing is measured any more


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
    for action in ("report", "close"):
        said = await turn.lesson(action, line_ran="yes")
        assert call_texts.CALL_RECORDED_ALONE in said.result_str and world.lessons() == []
    assert world.next_line() == "u1:l1"
    assert [e["fields"].get("task") for e in world.evidence()] == [None, "Toy task two"]     # the call's own result


def test_the_review_of_an_intake_call_records_the_can_dos_of_its_task_and_keeps_no_words():
    said = review_of_measure(Measure.INTAKE)
    for named in ("learning:can_do_attempt", "client/programme-items/", "not_done too", "No word or phrase is kept"):
        assert named in said
    assert "learning:can_do_attempt" not in review_of_measure(Measure.CHECK) + review_of_measure(Measure.UNIT)
