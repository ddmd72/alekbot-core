"""What the learner is promised of a lesson and its call (COACHING_PLATFORM_RFC §5.6.2): the writer of the task is told by the
lesson's own judge whether the lesson counts with the call, the review is told how the lesson stands, both writers of the
task have one text of what it says, and a close that came back is not contradicted by the phrase sheet beside it. Also the
ids a plan and a sheet may name. Over the real hooks, kernel, fold and store kit. Every value is invented."""
import pytest

from src.composition.coaching_setup import learning_lessons, learning_run_hooks
from src.domain.coaching_hooks import joined_run_hooks
from src.domain.coaching.api import RAN_FIELD
from src.domain.coaching.nameable import ENTRY_LISTS
from src.domain.coaching.names import LIST_PREFIXES
from src.domain.coaching_types.learning import lesson_texts as texts
from src.domain.coaching_types.learning.call_task_texts import CALL_TASK_SAYS, CALL_WAY
from src.domain.coaching_types.learning.lesson_sheet import sheet_of
from src.services.coaching_types.learning.tutor_binding_service import TutorBindingService
from tests.support.coaching_store_kit import SLUG
from tests.unit.coaching.write_world import item
from tests.unit.coaching_types.learning.lesson_world import ANY_SHEET, LINES, LessonWorld, verdict
from tests.unit.coaching_types.learning.test_call_counts_for_its_sheet import evening, review, said, sheet_of_last, went
from tests.unit.coaching_types.learning.test_call_desk import _Users
from tests.unit.coaching_types.learning.test_fold_end import BOTH, MESSAGE, Course, _end
from tests.unit.coaching_types.learning.test_learning_records import REGISTRY

PROMISE, NO_PROMISE = "may promise that", "does not promise it"
FOLD_PROMISE = "may promise that the lesson counts with it"
ENDED = {"line_ran": "cut_short", "stopped": "outside"}


@pytest.fixture
async def world(kit_db):
    return await LessonWorld(kit_db).begin()


@pytest.fixture
async def course(kit_db):
    """An evening with one item of the line's three answered, and the learner gone."""
    return await Course(kit_db).evening()


# ----------------------------------------------------------------------------- the tutor


@pytest.mark.parametrize("answered, ran, promised", [
    (("G01", "G02", "G03"), "yes", True), (("G01", "G02"), "yes", False), (("G01", "G02", "G03"), "cut_short", False)])
async def test_the_close_says_whether_the_goodbye_may_promise_that_the_lesson_counts(world, answered, ran, promised):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict(i) for i in answered]))
    answer = (await world.wrote(turn.lesson("close", line_ran=ran, stopped_words="toy reason", homework="Toy task"))).result_str
    assert (PROMISE in answer, NO_PROMISE in answer) == (promised, not promised)


# ----------------------------------------------------------------------------- the fold


@pytest.mark.parametrize("more, promised", [((), False), (("G01",), False), (("G01", "G03"), True)])
async def test_the_fold_is_told_it_before_it_writes_and_the_call_then_does_what_it_was_told(course, more, promised):
    if more:
        turn = await course.says("Línea uno, línea tres.")
        await course.wrote(turn.lesson("record", evidence=[verdict(i, quote="Línea tres") for i in more]))
    await course.quiet(_end(course.id, **BOTH))
    [shown] = course.requests
    assert (FOLD_PROMISE in shown, NO_PROMISE in shown) == (promised, not promised)
    if not promised:
        lacks = [i for i in ("G01", "G03") if i not in more]
        assert f"since {', '.join(lacks)} of its line ha{'ve' if len(lacks) > 1 else 's'} no answer yet" in shown
    await course.wrote((await review(course, sheet_of_last(course))).lesson("close", line_ran="yes", evidence=[said("G02")]))
    assert went(course) == [("done" if promised else "partial", "in")]


async def test_a_lesson_the_tutor_cut_short_is_promised_nothing_by_the_fold_either(course):
    turn = await course.says("Línea uno, línea tres.")
    await course.wrote(turn.lesson("record", evidence=[verdict(i, quote="Línea tres") for i in ("G01", "G03")]))
    closing = dict(op="lesson", action="close", call_sheet=ANY_SHEET, **ENDED)
    await turn.once(**closing)
    assert not (await turn.once(**closing)).failed and course.lessons()[-1]["record"][RAN_FIELD] == "cut_short"
    await course.quiet(_end(course.id, homework_message=MESSAGE))
    assert NO_PROMISE in course.requests[-1] and FOLD_PROMISE not in course.requests[-1]


# ----------------------------------------------------------------------------- the review of the call


async def test_a_close_of_the_review_sent_again_says_how_the_lesson_stands_as_the_first_did(world):
    opened = await evening(world, "G01")
    turn = await review(world, opened)
    first = (await world.wrote(turn.lesson("close", line_ran="yes", evidence=[said("G01")]))).result_str
    again = (await world.wrote((await review(world, opened, name="call-b")).lesson("close", line_ran="yes"))).result_str
    assert "was in already" in again
    for answer in (first, again):
        assert "The lesson stays partial: G02, G03 of its line have no answer yet" in answer


async def _of_the_voice_partner(world):
    world.hooks = joined_run_hooks(world.kernel.hooks, learning_run_hooks(
        world.words, TutorBindingService(_Users(SLUG)), learning_lessons(REGISTRY, world.kernel.sittings)))
    [found] = [part for part in (await world.turn()).start.summary if part.startswith("Lelik")]
    assert "nobody has rung for it yet" in found
    return found


async def test_the_day_after_the_summary_promises_nothing_of_a_lesson_that_lacks_more(world):
    await evening(world, "G01")
    assert "but the call alone does not make it count" in await _of_the_voice_partner(world)


async def test_the_day_after_the_summary_says_no_more_than_the_call_of_one_that_lacks_only_that(world):
    await evening(world, "G01", "G02", "G03")
    assert "but the call alone does not make it count" not in await _of_the_voice_partner(world)


# ----------------------------------------------------------------------------- one text for both writers


async def test_both_writers_of_the_task_have_the_way_to_ring_and_the_rule_on_what_to_have_ready(course):
    assert CALL_WAY in CALL_TASK_SAYS and CALL_TASK_SAYS in texts.LESSON_PARAMS["homework"]
    await course.quiet(_end(course.id, **BOTH))
    assert CALL_TASK_SAYS in course.requests[-1]


# ----------------------------------------------------------------------------- one answer to a close


async def test_the_phrase_sheet_beside_a_close_that_came_back_does_not_say_the_lesson_is_closed(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    await world.phrase(turn, "Toy phrase one")
    back = await turn.once(op="lesson", action="close", call_sheet=None, **ENDED)
    sent = await world.wrote(turn.tool(op="send_sheet", scope="lesson"))
    assert back.failed and texts.CLOSE_STILL_OWED in sent.result_str and "is closed" not in sent.result_str
    assert world.lessons()[0]["status"] == "open"
    await world.wrote(turn.once(op="lesson", action="close", homework="Toy task", call_sheet=ANY_SHEET, **ENDED))
    [held] = world.lessons()
    assert (held["status"], held["closed_by"], held["record"]["stopped"]) == ("closed", "tutor", "outside")


async def test_the_phrase_sheet_beside_a_report_that_came_back_makes_no_lesson_of_its_own(kit_db):
    world = await LessonWorld(kit_db).begin(lines=())
    await world.wrote(world.phrase(await world.turn(), "Toy phrase one"))       # no unit plan yet: the phrase is on no lesson
    await world.plan(LINES)
    turn = await world.turn()
    back = await turn.once(op="lesson", action="report", call_sheet=None, **ENDED)
    assert back.failed and not world.lessons()
    sent = await world.wrote(turn.tool(op="send_sheet", scope="lesson"))
    assert texts.CLOSE_STILL_OWED in sent.result_str and not world.lessons()


# ----------------------------------------------------------------------------- the ids that may be named


def _sheet(name):
    return {**ANY_SHEET, "look_for": [{"id": name, "moment": "Toy moment."}]}


def _stored(world):
    return sheet_of(world.lessons()[-1]["record"]["call_sheet"])


async def test_an_interest_shown_by_its_id_is_taken_by_the_plan_and_by_the_sheet(world):
    turn = await world.turn()
    await world.wrote(turn.coaching("goals", item("add", attribute="interests", fields={"text": "toy clocks"})))
    plan = {"why": "toy reason", "parts": [{"name": "toy", "text": "Toy part.", "ids": ["LIKE-1", "G01"], "turns": 3}]}
    opened = await turn.once(op="lesson", action="open", lesson_plan=plan, call_sheet=_sheet("like-1"))
    assert not opened.failed, opened.result_str
    assert world.lessons()[0]["plan"]["parts"][0]["ids"] == ["like-1", "G01"]


async def test_a_typical_mistake_is_taken_by_the_plan_and_by_every_writer_of_a_sheet(course):
    mistake = learning_lessons(REGISTRY, course.kernel.sittings).mistakes[0]
    turn = await course.says("Línea uno, línea tres.")
    await course.wrote(turn.lesson("record", lesson_plan={"why": "toy reason", "parts": [
        {"name": "toy", "text": "Toy part.", "ids": [mistake], "turns": 3}]}, call_sheet=_sheet(mistake)))
    assert _stored(course).ids == (mistake,)
    await course.quiet(_end(course.id, homework_message=MESSAGE, call_sheet={**_sheet(mistake), "situation": "Toy fold's scene."}))
    assert course.lessons()[-1]["closed_by"] == "fold" and _stored(course).situation == "Toy fold's scene."


async def test_the_sheet_of_a_review_takes_the_same_ids(world):
    await world.wrote((await world.turn()).coaching("goals", item("add", attribute="interests", fields={"text": "toy clocks"})))
    opened = await evening(world, "G01")
    await world.wrote((await review(world, opened)).lesson("close", line_ran="cut_short", call_sheet=_sheet("like-1")))
    assert _stored(world).ids == ("like-1",)


async def test_an_id_nobody_was_shown_is_taken_by_neither(world):
    turn = await world.turn()
    plan = {"why": "toy reason", "parts": [{"name": "toy", "text": "Toy part.", "ids": ["like-1"], "turns": 3}]}
    refused = await turn.once(op="lesson", action="open", lesson_plan=plan, call_sheet=_sheet("G01"))
    assert "no record knows like-1" in refused.result_str
    refused = await turn.once(op="lesson", action="open", lesson_plan={**plan, "parts": [{**plan["parts"][0], "ids": ["G01"]}]},
                              call_sheet=_sheet("like-1"))
    assert "'like-1'" in refused.result_str and not world.lessons()


async def test_the_folds_sheet_takes_the_same_ids(course):
    turn = await course.says("Toy clocks, línea.")
    await course.wrote(turn.coaching("client_message", item("add", attribute="interests", fields={"text": "toy clocks"})))
    await course.quiet(_end(course.id, homework_message=MESSAGE, call_sheet=_sheet("like-1")))
    assert course.lessons()[-1]["closed_by"] == "fold"


def test_every_list_whose_entries_have_an_id_is_read():
    assert set(ENTRY_LISTS) == set(LIST_PREFIXES)
