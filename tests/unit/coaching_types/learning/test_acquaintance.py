"""The first two steps of a course end only with what a plan is built from (COACHING_PLATFORM_RFC §5.3.7 item 6, §5.6.1):
what is missing stands in the summary and in the refusal by one list, a refusal of the days says how they are sent, and
the mistakes of the learner's first language reach the coach before any level does. Every value is invented."""
import re

import pytest

from src.domain.coaching.records import ProgrammeRoot
from src.domain.coaching.run_kind import RunKind
from src.domain.coaching.summary import PROGRESS_MAX, render_summary
from src.domain.coaching_types.learning.call_course import INTAKE_TASKS, call_course
from src.services.coaching.programme_reader import ProgrammeReader
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.write_world import DAY, MORNING, item
from tests.unit.coaching_types.learning.lesson_world import PLACED, LessonWorld
from tests.unit.coaching_types.learning.test_learning_first_evening import SKILLS, Course, _sample, course  # noqa: F401

WEEK = (item("set", attribute="rhythm", fields={"text": "two short evenings"}),
        item("set", attribute="availability", key="sittings", value="monday, thursday"),
        item("set", attribute="availability", key="window", value="18:30"),
        item("set", attribute="learning:lesson_length", fields={"minutes": 25}),
        item("set", attribute="learning:language", fields={"value": "es"}))
TOLD = {"goals": {"what": "a toy goal, and why it matters now"},
        "situations": {"text": "a toy talk at a counter, in person"},
        "self_view": {"text": "a toy course before this one"}, "interests": {"text": "toy topic"}}


def _tell(name, **fields):
    return item("set" if name == "self_view" else "add", attribute=name, fields=fields or TOLD[name])


async def _shown(course):  # noqa: F811
    return await ProgrammeReader(course.store, course.registry, {}).read(USER, SLUG, "learning", DAY, DAY)


async def _progress(course):  # noqa: F811
    summary = render_summary(await _shown(course), RunKind.CHAT)
    assert summary.cut == ()
    lines = summary.text.split("\n")
    at = next(i for i, line in enumerate(lines) if line.startswith("progress of `intake`"))
    end = next(i for i in range(at + 1, len(lines)) if not lines[i].startswith("- "))
    assert len("\n".join(lines[at:end])) < PROGRESS_MAX
    return lines[at:end]


def _bind(to):
    return item("set", attribute="bound_for", value=to, why="Correction: the step is over")


async def test_the_start_does_not_end_while_the_days_and_the_hour_were_refused_in_the_same_call(course):  # noqa: F811
    wrong = (item("set", attribute="availability", key="sittings", fields={"text": "Monday and Thursday"}),
             item("set", attribute="availability", key="window", fields={"value": "from 18:30"}))
    answer = await course.write(WEEK[0], *wrong, *WEEK[3:], _bind("intake"), step="start")
    assert answer.refused == 3
    assert "start does not conclude yet: not in force: availability:sittings, availability:window" in answer.text
    assert "send value as the ids alone, separated by commas, out of monday, tuesday" in answer.text
    assert "send value as a time alone, as hh:mm" in answer.text
    ended = await course.write(*WEEK[1:3], _bind("intake"), step="start")
    assert not ended.failed and ended.refused == 0, ended.text


@pytest.mark.parametrize("left_out", range(len(WEEK)))
async def test_each_part_of_the_week_holds_the_start(course, left_out):  # noqa: F811
    answer = await course.write(*(w for i, w in enumerate(WEEK) if i != left_out), _bind("intake"), step="start")
    assert answer.refused == 1 and "start does not conclude yet" in answer.text
    assert WEEK[left_out]["attribute"] in answer.text.split("not in force: ")[1]


async def test_ids_that_are_no_weekdays_are_told_once_and_with_their_form(course):  # noqa: F811
    answer = await course.write(item("set", attribute="availability", key="sittings",
                                     fields={"value": "Monday, Thursday and Friday"}), step="start")
    assert answer.failed and answer.text.count("wednesday") == 1
    assert "send value as the ids alone, separated by commas" in answer.text


async def test_the_intake_ends_by_the_list_the_summary_shows_and_a_word_of_not_saying_is_an_answer(course):  # noqa: F811
    await course.write(*(item("set", attribute="learning:level", key=s, standing="not_shown") for s in SKILLS),
                       item("set", attribute="learning:first_language", fields={"value": "uk"}))
    for name in TOLD:
        line = next(ln for ln in await _progress(course) if "only they can say" in ln)
        refused = await course.write(_bind("goals"))
        assert refused.failed and "intake does not conclude yet: only the client can say these" in refused.text
        left = list(TOLD)[list(TOLD).index(name):]
        for said in (line, refused.text):
            assert [n for n in re.findall(r"\(`(\w+)`\)", said)] == left
        own = {"text": "would rather not say"} if name == "interests" else {}
        told = await course.write(_tell(name, **own))
        assert not told.failed, told.text
    assert not any("only they can say" in ln for ln in await _progress(course))
    [counted] = [ln for ln in await _progress(course) if ln.startswith("- exit: done by them")]
    refused = await course.write(_bind("goals"))
    assert refused.failed and "only the client" not in refused.text
    for short in ("reading, 0 of 5", "writing, 0 of 3", "calls with Lelik that were read, 0 of 3"):
        assert short in counted and short in refused.text
    await course.typed_tasks()
    await course.calls_read()
    ended = await course.write(_bind("goals"))
    assert not ended.failed, ended.text


@pytest.mark.parametrize("step", ["goals", "plan", "sitting", "review"])
async def test_no_other_step_takes_the_course_past_an_open_intake_and_each_may_keep_it_there(course, step):  # noqa: F811
    passed_by = await course.write(_bind("plan"), step=step)
    assert passed_by.failed and "learning:level:writing" in passed_by.text and "(`interests`)" in passed_by.text
    assert "The course has not left intake: write what is missing by a call with step intake" in passed_by.text
    kept = await course.write(_bind("intake"), step=step)
    assert not kept.failed, kept.text
    await course.typed_tasks()
    await course.calls_read()
    ended = await course.write(*PLACED, *(_tell(name) for name in TOLD), _bind("goals"))
    assert not ended.failed, ended.text
    after = await course.write(_bind("plan"), step=step)
    assert not after.failed, after.text


async def test_the_start_does_not_go_past_the_intake_nor_the_intake_past_the_start(kit_db):
    new = Course(kit_db())
    await new.store.create_root(USER, SLUG, ProgrammeRoot(package="learning", form_version=1, created_at=MORNING, start_on=DAY))
    over = await new.write(*WEEK, _bind("unit_plan"), step="start")
    assert over.refused == 1 and "(`goals`)" in over.text and "write what is missing by a call with step intake" in over.text
    unstarted = Course(kit_db())
    await unstarted.store.create_root(USER, SLUG, ProgrammeRoot(package="learning", form_version=1,
                                                                          created_at=MORNING, start_on=DAY))
    early = await unstarted.write(_bind("intake"))
    assert early.failed and "start does not conclude yet: not in force: rhythm" in early.text


async def test_after_an_intake_a_course_is_bound_anew_by_any_step_and_a_second_intake_asks_nothing_told(course):  # noqa: F811
    await course.typed_tasks()
    await course.calls_read()
    first = await course.write(*PLACED, *(_tell(name) for name in TOLD), _bind("goals"))
    assert not first.failed, first.text
    week = await course.write(*WEEK, _bind("unit_plan"), step="start")                   # a later change of the week
    assert not week.failed, week.text
    again = await course.write(_bind("intake"), step="return_entry")
    assert not again.failed, again.text
    early = await course.write(_bind("goals"))
    assert early.failed and "learning:first_language" in early.text and "only the client" not in early.text


async def test_a_situation_they_would_rather_not_name_is_told_and_no_calls_task(course):  # noqa: F811
    unsaid = "would rather not say"
    await course.write(_tell("situations", text=unsaid, outcome="not named"))
    assert not any("(`situations`)" in ln for ln in await _progress(course))
    summary = await _shown(course)
    assert unsaid not in render_summary(summary, RunKind.CHAT).text
    assert not [n for n in range(len(INTAKE_TASKS))
                if unsaid in call_course(summary.facts, True, None, (), (), intake_calls=n).task.text]
    await course.write(_tell("situations"))
    told = (await _shown(course)).facts
    assert [n for n in range(len(INTAKE_TASKS)) if TOLD["situations"]["text"] in call_course(
        told, True, None, (), (), intake_calls=n).task.text] == [1]                 # the second call plays it, no other


async def test_what_ended_is_asked_anew_and_what_stands_is_not(course):  # noqa: F811
    await course.write(*(_tell(name) for name in TOLD))
    assert not any("only they can say" in ln for ln in await _progress(course))
    await course.write(item("set", attribute="situations", key="situ-1", fields={"status": "ended"},
                            why="Correction: the toy talk is off"))
    [line] = [ln for ln in await _progress(course) if "only they can say" in ln]
    assert re.findall(r"\(`(\w+)`\)", line) == ["situations"]


async def test_a_belief_whose_sample_is_in_says_so_and_speaking_stands_open_until_the_calls_are_read(course):  # noqa: F811
    first = await _progress(course)
    assert "- learning:level:writing: open" in first and "- learning:sample:writing: open" in first
    assert "- learning:level:speaking: open until the calls with Lelik are read, or they want none" in first
    await course.write(_sample("writing"), _sample("reading"))
    then = await _progress(course)
    for skill in ("writing", "reading"):
        assert f"- learning:level:{skill}: open, though the sample is in" in then
        assert not any(f"sample:{skill}" in ln for ln in then)                       # said once
    await course.write(item("set", attribute="learning:level", key="writing", fields={"value": "A1"}),
                       item("set", attribute="learning:level", key="speaking", standing="not_shown"))
    placed = await _progress(course)
    assert "- learning:sample:writing: done (1 of 1)" in placed and "- learning:level:speaking: not shown" in placed


async def test_a_meeting_held_to_its_end_is_not_the_end_of_the_intake(kit_db):
    world = await LessonWorld(kit_db).begin((), bound_for="intake")
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[
        {"kind": "sample", "fields": {"skill": "writing", "help": "alone"}}]))
    await world.wrote(turn.lesson("close", line_ran="yes"))
    [held] = world.lessons()
    assert (held["line"], held["status"], held["outcome"]) == ("trial", "closed", "done")
    turn = await world.turn()
    exits = [ln for ln in turn.note.split("\n") if ln.startswith("- exit: ")]                    # none for the meeting
    assert len(exits) == 3 and any(ln.startswith("- exit: only they can say") for ln in exits)
    assert "- exit: every placed belief has a value or not_shown: no" in exits
    assert "- exit: done by them and on record: reading, 0 of 5; writing, 0 of 3; calls with Lelik that were read, 0 of 3" in exits
    assert "trial lesson" not in turn.note and "intake_complete" not in turn.note
    ended = await turn.coaching("intake", _bind("goals"))
    assert ended.failed and "intake does not conclude yet" in ended.result_str


async def test_that_one_meeting_was_held_says_nothing_of_the_intakes_end(course):  # noqa: F811
    text = "\n".join(await _progress(course))
    assert "trial" not in text and "intake_complete" not in text and "every placed belief has a value" in text
