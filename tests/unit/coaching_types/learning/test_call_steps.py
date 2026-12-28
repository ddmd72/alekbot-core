"""The task of an intake's call as the coach writes it (COACHING_PLATFORM_RFC §5.6.2; `call_steps.py`): from the tool's call to
the record of the meeting, into the voice partner's block, the kept file and the call's review, over a stored course through
the real hooks, kernel and store kit. The one task written out is invented; every other value is a marker."""
import json
from datetime import timedelta
from functools import partial

import pytest

from src.adapters.filesystem_skill_loader import SYSTEM_SKILLS_ROOT, load_system_skills
from src.composition import coaching_setup
from src.composition.coaching_setup import learning_call_course
from src.domain.call_text_file import CallTextEntry
from src.domain.call_text_markdown import render_call_text_file
from src.domain.coaching.pages import sittings_page
from src.domain.coaching_types.learning import lesson_texts as texts
from src.domain.coaching_types.learning.call_course import INTAKE_TASK, INTAKE_TASKS
from src.domain.coaching_types.learning.call_measure import HEARD_ALONE, MEASURE_FRAMING, Measure
from src.domain.coaching_types.learning.call_steps import STEPS_FIELD, STEPS_MAX
from src.domain.coaching_types.learning.kept_call import TASK_MAX, CallTask, task_of, with_task
from src.domain.coaching_types.learning.tutor_lesson_opening import OPENING_FIELD, LessonOpening
from src.domain.voice_mode import VoiceMode
from src.services.coaching.call_reader import CallReader
from src.services.coaching_types.learning.tutor_call_review_task import TutorCallReviewTask
from tests.support.coaching_store_kit import SLUG, USER
from tests.support.voice_tickets import call_kind_key, ticket_key
from tests.unit.coaching.write_world import DAY, ZONE, item
from tests.unit.coaching_types.learning.lesson_world import ANY_SHEET, COMES_BACK, EVENING, LessonWorld
from tests.unit.coaching_types.learning.test_call_sheet_short_in_the_summary import _now_page
from tests.unit.coaching_types.learning.test_learning_records import LEARNING, REGISTRY
from tests.unit.coaching_types.learning.test_tutor_call_service import _service, _setup

STEPS = """What the call is for: Alex Doe speaks with two people, all alone, and gets something settled with one of them.

FIRST. You are a customer in the queue of a shop, new in town. Alex stands before you in the queue.
1. Ask who that is and what brings them here.
   To hear: a name and one thing more.
   Not followed: «Soy nuevo aquí. ¿Y usted? ¿Quién es?»
   Comes easily: ask what they do all day.

SECOND. You are at the desk of Ferretería El Tornillo Feliz. Alex ordered a lock and a key and comes to fetch them today.
2. Say that they are not here and come on Friday after six. Then ask when Alex will come.
   To hear: a day and an hour of their own that fit.
   Not followed: «Hoy no están. El viernes, después de las seis, sí. ¿Cuándo viene usted?»
   Comes easily: say that you close at half past six that day."""
ENDS = {"line_ran": "yes"}
OWES = "send call_steps, as coach-call-brief has it"


@pytest.fixture
async def world(kit_db):
    return await LessonWorld(kit_db).begin((), bound_for="intake")


@pytest.fixture
def played(world, monkeypatch):
    """The task a call that rings now is given."""
    monkeypatch.setattr(coaching_setup, "CallReader", partial(CallReader, clock=world.clock))
    of = learning_call_course(REGISTRY, world.store)

    async def task():
        return (await of(USER, SLUG, ZONE)).task
    task.of = of
    return task


def _steps(world, n=-1):
    return world.lessons()[n]["record"].get(STEPS_FIELD)


def _of(text):
    return CallTask(text, None, Measure.INTAKE)


# ----------------------------------------------------------------------------- the whole road


@pytest.mark.parametrize("text", [STEPS, (STEPS + "\n").ljust(STEPS_MAX, "x")], ids=["written", "at-the-limit"])
async def test_what_the_coach_wrote_reaches_the_voice_partner_the_kept_file_and_the_review_whole(world, played, text):
    assert STEPS_MAX > TASK_MAX and len(text) <= STEPS_MAX
    await world.wrote((await world.turn()).lesson("open"))
    said = await world.wrote((await world.turn()).lesson("record", call_steps=text))
    assert texts.STEPS_KEPT.strip() in said.result_str and _steps(world) == text
    assert await played() == _of(text)

    service = _service()

    async def course(user_id, slug, zone):
        return await played.of(USER, SLUG, ZONE)
    service._course = course
    setup, store = _setup(service)
    await setup.prepare("t1", "u1", "a1", "web", VoiceMode.TUTOR)
    given = store.data[ticket_key("t1")]["instructions"]
    [row] = [line for line in given.splitlines() if line.startswith("    task: ")]
    assert json.loads(row.removeprefix("    task: ")) == HEARD_ALONE + text
    assert '    measure: "intake"\n' in given and MEASURE_FRAMING in given

    opening = LessonOpening.from_record(json.loads(json.dumps(store.data[call_kind_key("t1")][OPENING_FIELD])))
    assert opening.task == _of(text) and opening.sheet is None
    call = render_call_text_file("Toy call", EVENING, 60, "", [CallTextEntry("Line marker one", "Partner marker")])
    kept = with_task(call, opening.task)
    assert task_of(kept) == _of(text)
    path = f"projects/{SLUG}/calls/toy.md"
    review = TutorCallReviewTask._of_course(path, kept, DAY, (), "")
    assert any(json.dumps(text, ensure_ascii=False) in line for line in review["turn_event"].lines)
    assert CallTask.from_record(review["run_file"].about["task"]) == _of(text)


def test_a_file_of_before_reads_as_it_did():
    call = render_call_text_file("Toy call", EVENING, 60, "", [CallTextEntry("a", "b")])
    old = with_task(call, _of(INTAKE_TASK))
    assert f'- of no plan line: "{INTAKE_TASK}"\n- a measure, intake: []' in old and task_of(old) == _of(INTAKE_TASK)


# ----------------------------------------------------------------------------- which text stands


async def test_the_one_written_last_stands_until_a_newer_one_also_after_a_read_call(world, played):
    assert await played() == _of(INTAKE_TASK)
    await world.wrote((await world.turn()).lesson("open", call_steps="Toy steps one"))
    assert await played() == _of("Toy steps one")
    await world.wrote((await world.turn()).lesson("close", **ENDS))
    await world.called()
    assert await played() == _of("Toy steps one")
    world.night()
    await world.wrote((await world.turn()).lesson("open"))
    assert await played() == _of("Toy steps one")                       # the meeting has none yet
    await world.wrote((await world.turn()).lesson("close", call_steps="Toy steps\n  two", **ENDS))
    assert await played() == _of("Toy steps\n  two")
    await world.wrote((await world.turn()).lesson("record", call_steps="Toy steps three"))
    assert await played() == _of("Toy steps three") and len(world.lessons()) == 2


async def test_a_text_added_to_an_earlier_meeting_is_the_newer_one(world, played):
    await world.wrote((await world.turn()).lesson("open", call_steps="Toy steps one"))
    await world.wrote((await world.turn()).lesson("close", **ENDS))
    first = DAY.isoformat()
    world.night()
    await world.wrote((await world.turn()).lesson("open", call_steps="Toy steps two"))
    await world.wrote((await world.turn()).lesson("close", **ENDS))
    world.clock.now += timedelta(minutes=5)
    said = await world.wrote((await world.turn()).lesson("report", day=first, call_steps="Toy steps late"))
    assert texts.STEPS_KEPT.strip() in said.result_str and _steps(world, 0) == "Toy steps late"
    assert await played() == _of("Toy steps late")


async def test_a_text_for_an_earlier_meeting_takes_the_place_of_the_open_ones_own(world, played):
    await world.wrote((await world.turn()).lesson("open", call_steps="Toy steps one"))
    await world.wrote((await world.turn()).lesson("close", **ENDS))
    first = DAY.isoformat()
    world.night()
    await world.wrote((await world.turn()).lesson("open"))
    said = await world.wrote((await world.turn()).lesson("report", day=first, call_steps="Toy steps late"))
    assert texts.STEPS_KEPT.strip() in said.result_str and _steps(world, 0) == "Toy steps late" and _steps(world) is None
    assert await played() == _of("Toy steps late")                      # the open one has none, and is still asked for it
    await world.wrote((await world.turn()).lesson("record", call_steps="Toy steps two"))
    said = await world.wrote((await world.turn()).lesson("report", day=first, call_steps="Toy steps last"))
    assert texts.STEPS_ON_OPEN.strip() in said.result_str and texts.STEPS_KEPT.strip() not in said.result_str
    assert await played() == _of("Toy steps last")
    assert (_steps(world, 0), _steps(world)) == ("Toy steps late", "Toy steps last")
    await world.wrote((await world.turn()).lesson("close", **ENDS))
    assert await played() == _of("Toy steps last")


async def test_a_text_added_to_a_meeting_of_before_this_intake_began_is_played_too(world, played):
    await world.wrote((await world.turn()).lesson("open", call_steps="Toy steps one"))
    await world.wrote((await world.turn()).lesson("close", **ENDS))
    world.night()
    await world.acquainted()
    await world.wrote((await world.turn()).coaching("goals", item("set", attribute="bound_for", value="goals")))
    world.night(2)
    await world.wrote((await world.turn()).coaching("intake", item("set", attribute="bound_for", value="intake")))
    world.clock.now += timedelta(minutes=5)
    said = await world.wrote((await world.turn()).lesson("report", day=DAY.isoformat(), call_steps="Toy steps late"))
    assert texts.STEPS_KEPT.strip() in said.result_str and await played() == _of("Toy steps late")


async def test_a_meeting_that_the_days_end_closed_keeps_its_text_in_play(world, played):
    await world.wrote((await world.turn()).lesson("open", call_steps="Toy steps one"))
    world.night()
    late = await (await world.turn()).lesson("record", call_steps="Toy steps two")
    assert world.lessons()[0]["status"] == "closed"
    assert late.failed and texts.STEPS_NEED_MEETING.strip() in late.result_str and await played() == _of("Toy steps one")
    await world.wrote((await world.turn()).lesson("report", day=DAY.isoformat(), call_steps="Toy steps two"))
    assert await played() == _of("Toy steps two")


async def test_in_a_pause_the_answer_says_that_it_waits_and_then_it_is_played(world, played):
    await world.wrote((await world.turn()).lesson("open"))
    await world.wrote((await world.turn()).lesson("close", call_steps="Toy steps one", **ENDS))
    today = world.today().isoformat()
    await world.wrote((await world.turn()).coaching("pause", item("add", attribute="pauses", fields={
        "start": today, "resumes_on": (world.today() + timedelta(days=3)).isoformat(), "break_kind": "ordinary",
        "practice": "none", "contact": "may_write"})))
    said = await world.wrote((await world.turn()).lesson("record", call_steps="Toy steps two"))
    assert texts.steps_wait("paused").strip() in said.result_str and texts.STEPS_KEPT.strip() not in said.result_str
    assert (await played()) != _of("Toy steps two")
    world.night(5)
    assert await played() == _of("Toy steps two")


async def test_a_second_intake_plays_nothing_of_the_first(world, played):
    await world.wrote((await world.turn()).lesson("open", call_steps="Toy steps one"))
    await world.wrote((await world.turn()).lesson("close", **ENDS))
    world.night()
    await world.acquainted()
    await world.wrote((await world.turn()).coaching("goals", item("set", attribute="bound_for", value="goals")))
    world.night(2)
    await world.wrote((await world.turn()).coaching("intake", item("set", attribute="bound_for", value="intake")))
    assert await played() == _of(INTAKE_TASKS[0])
    await world.wrote((await world.turn()).lesson("open", call_steps="Toy steps two"))
    assert await played() == _of("Toy steps two")


async def test_a_meeting_older_than_a_calls_look_back_still_gives_its_text(world, played):
    await world.wrote((await world.turn()).lesson("open", call_steps="Toy steps one"))
    await world.wrote((await world.turn()).lesson("close", **ENDS))
    world.night(200)
    assert await played() == _of("Toy steps one")


# ----------------------------------------------------------------------------- what is not taken


async def test_a_text_too_long_is_refused_alone_with_its_size_and_the_one_there_stands(world, played):
    await world.wrote((await world.turn()).lesson("open", call_steps="Toy steps one"))
    long = "x" * (STEPS_MAX + 1)
    said = await (await world.turn()).lesson("record", homework="Toy homework", call_steps=long)
    assert said.failed and texts.steps_refused(texts.reason_steps_long(STEPS_MAX + 1)).strip() in said.result_str
    assert world.lessons()[0]["record"]["homework"] == "Toy homework" and await played() == _of("Toy steps one")


async def test_a_text_too_long_with_the_close_lets_the_meeting_close_and_comes_after_it(world):
    await world.wrote((await world.turn()).lesson("open"))
    turn = await world.turn()
    said = await turn.once(op="lesson", action="close", call_steps="x" * (STEPS_MAX + 1), **ENDS)
    assert "is closed" in said.result_str and f"{STEPS_MAX + 1} characters" in said.result_str and _steps(world) is None
    await world.wrote(turn.once(op="lesson", action="close", call_steps="Toy steps short"))
    assert _steps(world) == "Toy steps short"


async def test_a_lesson_of_the_plan_leaves_it_out_and_keeps_the_rest(kit_db):
    world = await LessonWorld(kit_db).begin()
    opened = await world.wrote((await world.turn()).lesson("open", call_steps="Toy steps"))
    assert texts.STEPS_NOT_HERE.strip() in opened.result_str and _steps(world) is None
    assert world.lessons()[0]["record"]["call_sheet"]
    closed = await (await world.turn()).once(op="lesson", action="close", homework="Toy homework", call_steps="Toy steps",
                                             line_ran="cut_short", stopped="outside")
    assert "is closed" in closed.result_str and texts.STEPS_NOT_HERE.strip() in closed.result_str and _steps(world) is None


async def test_with_no_meeting_today_it_says_where_the_text_belongs(world):
    said = await (await world.turn()).lesson("record", call_steps="Toy steps")
    assert said.failed and texts.STEPS_NEED_MEETING.strip() in said.result_str and world.lessons() == []


async def test_a_store_that_fails_costs_the_text_alone(world, monkeypatch):
    await world.wrote((await world.turn()).lesson("open"))
    turn = await world.turn()

    async def broken(*args, **kwargs):
        raise RuntimeError("toy failure")
    monkeypatch.setattr(world.kernel.sittings, "amend", broken)
    said = await turn.once(op="lesson", action="close", call_steps="Toy steps", **ENDS)
    assert "is closed" in said.result_str and texts.steps_refused(texts.REASON_STEPS_UNWRITTEN).strip() in said.result_str


@pytest.mark.parametrize("filler", ["none", "None.", "None: they want no calls", "-", "  "])
async def test_a_word_that_there_is_none_is_no_task_for_a_call(world, played, filler):
    await world.wrote((await world.turn()).lesson("open", call_steps="Toy steps one"))
    said = await world.wrote((await world.turn()).lesson("record", homework="Toy homework", call_steps=filler))
    assert "call_steps" not in said.result_str and await played() == _of("Toy steps one")


# ----------------------------------------------------------------------------- the end of a meeting


async def test_a_meeting_that_closes_with_none_comes_back_once_and_the_next_close_is_taken(world):
    await world.wrote((await world.turn()).lesson("open"))
    turn = await world.turn()
    first = await turn.once(op="lesson", action="close", **ENDS)
    assert first.failed and COMES_BACK in first.result_str and OWES in first.result_str
    assert world.lessons()[0]["status"] == "open"
    second = await turn.once(op="lesson", action="close", **ENDS)
    assert not second.failed and world.lessons()[0]["status"] == "closed"


async def test_a_meeting_reported_whole_today_is_asked_for_it_too(world):
    turn = await world.turn()
    assert OWES in (await turn.once(op="lesson", action="report", why="Toy why", **ENDS)).result_str
    await world.wrote(turn.once(op="lesson", action="report", why="Toy why", call_steps="Toy steps", **ENDS))
    assert _steps(world) == "Toy steps"


@pytest.mark.parametrize("before, close", [
    ({"call_steps": "Toy steps"}, {}), ({}, {"call_steps": "Toy steps"}), ({}, {"homework": "None: they want no calls."}),
    ({"homework": "none"}, {})], ids=["written", "with-the-close", "no-calls", "no-calls-before"])
async def test_a_meeting_that_has_it_or_whose_learner_wants_no_call_is_not_asked(world, before, close):
    await world.wrote((await world.turn()).lesson("open"))
    if before:
        await world.wrote((await world.turn()).lesson("record", **before))
    closed = await (await world.turn()).once(op="lesson", action="close", **ENDS, **close)
    assert not closed.failed and "is closed" in closed.result_str and OWES not in closed.result_str


async def test_what_a_close_that_came_back_brought_is_kept_with_the_next(world):
    await world.wrote((await world.turn()).lesson("open"))
    turn = await world.turn()
    first = await turn.once(op="lesson", action="close", call_steps="Toy steps")            # why it ended is not said
    assert COMES_BACK in first.result_str and OWES not in first.result_str and _steps(world) is None
    await world.wrote(turn.once(op="lesson", action="close", **ENDS))
    assert _steps(world) == "Toy steps"


# ----------------------------------------------------------------------------- what is shown of it


async def test_the_open_meeting_says_whether_it_is_written_and_nowhere_what_it_says(world):
    title = "TASK OF THIS MEETING'S CALL (call_steps): "
    await world.wrote((await world.turn()).lesson("open"))
    assert f"{title}not written yet" in (await world.turn()).note
    await world.wrote((await world.turn()).lesson("record", call_steps="Toy steps of the call"))
    note, page = (await world.turn()).note, await _now_page(world)
    assert f"{title}written\n" in note + "\n" and f"{title}written\n" in page
    await world.wrote((await world.turn()).lesson("close", call_steps="Toy steps of the call, anew", **ENDS))
    month = sittings_page("2027-03", (await world.store.sittings_since(USER, SLUG, DAY)).records, LEARNING, ZONE)
    after = (await world.turn()).note
    assert "Toy steps" not in note + page + month + after and title not in after


async def test_it_is_nothing_learnt_and_makes_no_meeting_owe_a_call(world):
    await world.wrote((await world.turn()).lesson("open", call_steps="Toy steps", call_sheet=ANY_SHEET))
    await world.wrote((await world.turn()).lesson("close", line_ran="cut_short", stopped="outside"))
    [meeting] = world.lessons()
    assert "call" not in meeting["record"] and "call_sheet" not in meeting["record"]
    bare = await _outcome_without(world)
    assert meeting["outcome"] == bare


async def _outcome_without(world):
    """How the same meeting ends with no task of its call on record."""
    world.night()
    await world.wrote((await world.turn()).lesson("open"))
    await world.wrote((await world.turn()).lesson("close", line_ran="cut_short", stopped="outside"))
    return world.lessons()[-1]["outcome"]


def test_the_text_on_calls_names_the_field_and_the_limit_code_holds_it_to():
    [brief] = [s for s in load_system_skills(SYSTEM_SKILLS_ROOT) if s.name == "coach-call-brief"]
    of_an_assessment = brief.body.partition("## The task of an assessment")[2]
    assert f"`{STEPS_FIELD}`" in of_an_assessment and f"at most {STEPS_MAX} characters" in of_an_assessment
