"""A Learning course that keeps what the learner asked for, and its invitation on an agreed lesson day, as whole runs over
the real hooks and the in-memory store (COACHING_PLATFORM_RFC §5.2.3, §5.4.6). Every value is a marker."""
from datetime import timedelta

from src.domain.coaching.checker_input import input_attributes
from src.domain.coaching_types.learning.learning_signal import SignalKind
from tests.support.learning_kit import word
from tests.unit.coaching.write_world import DAY, item
from tests.unit.coaching_types.learning.day_course import DayCourse
from tests.unit.coaching_types.learning.lesson_world import LessonWorld
from tests.unit.coaching_types.learning.test_lesson_plan import part, plan
from tests.unit.coaching_types.learning.test_learning_views import LEARNING

TUESDAY = DAY + timedelta(days=1)


def _asked(note):
    return next((line for line in note.split("\n") if line.startswith("ASKED FOR")), "")


async def _wished(world, *texts):
    await world.wrote((await world.turn()).coaching(
        "client_message", *(item("add", attribute="requests", value=text) for text in texts)))


async def test_two_requests_stand_beside_each_other_until_the_review_ends_the_one_that_is_met(kit_db):
    course = await LessonWorld(kit_db).begin()
    await _wished(course, "Toy wish one", "Toy wish two")
    course.night()
    turn = await course.turn()
    assert all(said in _asked(turn.note) for said in ('req-1 "Toy wish one"', 'req-2 "Toy wish two"'))
    await course.wrote(turn.coaching("review", item("set", attribute="requests", key="req-1", fields={"status": "ended"})))
    left = _asked((await course.turn()).note)
    assert "Toy wish one" not in left and 'req-2 "Toy wish two"' in left


async def test_a_lessons_plan_may_name_the_request_it_works_on_and_nothing_waits_for_an_answer_to_it(kit_db):
    course = await LessonWorld(kit_db).begin()
    await _wished(course, "Toy wish one")
    turn = await course.turn()
    await course.wrote(turn.lesson("open", lesson_plan=plan(part("toy talk", "G01", "req-1"))))
    note = (await course.turn()).note
    assert "toy talk" in note and "req-1" in note
    assert not [line for line in note.split("\n") if "no answer" in line and "req-1" in line]


def test_the_checker_of_a_plan_reads_the_requests_the_plan_names():
    assert all("requests" in input_attributes(LEARNING, (milestone,)) for milestone in ("first_plan", "learning:re_aim"))


async def test_an_agreed_day_with_no_word_due_no_phrase_and_no_theme_still_invites(kit_db):
    course = await DayCourse(kit_db).begin([{"items": ["G01"]}])
    await course.agree("tuesday")
    course.keep_words(word("W1", due=DAY + timedelta(days=9)))
    run = await course.day(TUESDAY)
    assert run.lines[0] == "row: practice" and run.lines[-1] == "sitting offer: today is an agreed sitting day"
    assert not any("words due today" in line or "phrases" in line and "no recent lesson" not in line for line in run.lines)
    assert [card.kind for card in run.cards] == [f"learning:{SignalKind.LESSON_OFFER.value}"]
    assert "(tuesday, an agreed day)" in run.note
