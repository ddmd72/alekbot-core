"""The fold ends a lesson that owes its call (`fold_end.py`, COACHING_PLATFORM_RFC §5.7): it writes the call's sheet from what
was really met and the task as a message, both or neither, and is asked again while one is missing. The fold's own delivery
over the store kit (`test_fold_end.Course`), its answer a script. Every value is invented."""
import pytest

from src.domain.coaching_types.learning.fold_end import left
from src.domain.coaching_types.learning.lesson_sheet import sheet_of
from tests.unit.coaching_types.learning.lesson_world import ANY_SHEET, verdict
from tests.unit.coaching_types.learning.test_fold_end import MESSAGE, Course, _end

NEW = {**ANY_SHEET, "situation": "Toy scene as it was met.", "look_for": [{"id": "G02", "moment": "Toy moment two."}]}
TASK = "Toy task: ring the toy shop."


@pytest.fixture
async def course(kit_db):
    return await Course(kit_db).evening()


def _sheet(course):
    return sheet_of(course.lessons()[-1]["record"]["call_sheet"])


async def test_a_lesson_nobody_ended_gets_its_sheet_and_its_task_and_the_task_reaches_them_once(course):
    await course.quiet(_end(course.id, homework_message=MESSAGE, call_sheet=NEW))
    [shown] = course.requests
    assert f"was not ended · {course.id}" in shown and "`call_sheet` is what Lelik plays from" in shown
    assert "is from before the lesson ended" in shown and "`look_for`, a list of objects" in shown
    assert 'situation: "Toy scene."' in shown                                    # the fold reads the sheet it replaces
    held = course.lessons()[-1]
    assert (held["closed_by"], held["record"]["ran"], held["record"]["call"]) == ("fold", "cut_short", "owed")
    assert _sheet(course).ids == ("G02",) and held["kept_text"]["text"] == MESSAGE
    assert await course.due() == {"posted": True, "on_record": True} and course.posted == [MESSAGE]
    await course.says("Toy good night.")
    await course.quiet()
    assert "lesson_end" not in course.requests[-1]


@pytest.mark.parametrize("sent", [{"homework_message": MESSAGE}, {"call_sheet": NEW},
                                  {"homework_message": "none: toy", "call_sheet": NEW},
                                  {"homework_message": MESSAGE, "call_sheet": {**NEW, "settled": ""}},
                                  {"homework_message": MESSAGE, "call_sheet": {**NEW, "look_for": [{"id": "Z99", "moment": "Toy."}]}}])
async def test_one_without_the_other_writes_nothing_and_the_next_fold_asks_again(course, sent):
    await course.quiet(_end(course.id, **sent))
    assert course.lessons()[-1]["status"] == "open" and _sheet(course).ids == ("G01",) and not course.dispatch.calls
    await course.says("Toy once more.")
    await course.quiet(_end(course.id, homework_message=MESSAGE, call_sheet=NEW))
    assert course.lessons()[-1]["status"] == "closed" and _sheet(course).ids == ("G02",)


async def test_a_sheet_of_the_fold_may_look_for_a_word_of_theirs(course):
    await course.wrote(course.phrase(await course.says("Toy phrase."), "Toy phrase one"))
    [word] = course.lessons()[-1]["record"]["words"]
    await course.quiet(_end(course.id, homework_message=MESSAGE, call_sheet={**NEW, "look_for": [{"id": word, "moment": "Toy."}]}))
    assert _sheet(course).words == (word,)


async def _closed(course, **args):
    """The tutor's close, taken after it came back; `call_sheet` only when `args` brings it."""
    turn = await course.says("Toy good night.")
    sent = dict(op="lesson", action="close", line_ran="cut_short", stopped="outside", **{"call_sheet": None, **args})
    if (await turn.once(**sent)).failed:
        await course.wrote(turn.once(**sent))


async def test_a_task_on_record_with_no_sheet_since_is_asked_for_the_sheet_alone_with_the_task_beside(course):
    await _closed(course, homework=TASK)
    await course.quiet(_end(course.id, call_sheet=NEW))
    [shown] = course.requests
    assert "was not prepared to the end" in shown and f'agrees with it in every fact: "{TASK}"' in shown
    assert "`homework_message` is" not in shown
    held = course.lessons()[-1]
    assert _sheet(course).ids == ("G02",) and held["closed_by"] == "tutor" and not held.get("kept_text")
    await course.says("Toy fine.")
    await course.quiet()
    assert "lesson_end" not in course.requests[-1]


async def test_a_lesson_whose_end_brought_both_is_asked_for_nothing(course):
    await _closed(course, homework=TASK, call_sheet=NEW)
    await course.quiet()
    assert "lesson_end" not in course.requests[0]


async def test_a_none_on_record_gives_way_to_the_task_of_the_call(course):
    await _closed(course, homework="none, toy", call_sheet=NEW)
    await course.quiet(_end(course.id, homework_message=MESSAGE))
    assert "agrees with the sheet on record" in course.requests[0]
    assert course.lessons()[-1]["kept_text"]["text"] == MESSAGE and _sheet(course).ids == ("G02",)
    assert await course.due() == {"posted": True, "on_record": True}
    assert course.lessons()[-1]["record"]["homework"] == MESSAGE


async def test_a_text_the_queue_refused_is_asked_for_alone_since_the_sheet_is_there(course):
    course.dispatch.fail = True
    await course.quiet(_end(course.id, homework_message=MESSAGE, call_sheet=NEW))
    course.dispatch.fail = False
    assert course.lessons()[-1]["closed_by"] == "fold" and not course.lessons()[-1].get("kept_text")
    await course.says("Toy good night.")
    await course.quiet(_end(course.id, homework_message=MESSAGE))
    assert "`call_sheet` is what" not in course.requests[-1] and course.lessons()[-1]["kept_text"]["text"] == MESSAGE


async def test_a_lesson_whose_call_is_in_is_closed_with_its_reason_alone(course):
    key = next(iter(course.kit.raw("coaching_sittings")))
    course.kit.raw("coaching_sittings")[key]["record"]["call"] = "in"
    await course.wrote((await course.says("Línea tres.")).lesson("record", homework=TASK, evidence=[verdict("G03", quote="Línea tres")]))
    await course.quiet(_end(course.id))
    assert "call_sheet` is" not in course.requests[0] and course.lessons()[-1]["closed_by"] == "fold"


def test_nothing_is_asked_in_the_middle_of_a_talk():
    from dataclasses import replace

    from tests.unit.coaching_types.learning.test_fold_end import _open, _talk
    from tests.support.coaching_store_kit import at
    from tests.support.learning_kit import DAY
    held = _open(opened_at=at(DAY, 1), record={"call": "owed", "call_sheet": "toy"})
    assert (left(_talk(held=held)).owed, left(_talk(held=held)).sheet) == (True, True)
    assert left(replace(_talk(held=held), quiet=False)) is None
