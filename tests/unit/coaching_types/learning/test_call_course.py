"""What a call takes from its course (`domain/coaching_types/learning/call_course.py`, COACHING_PLATFORM_RFC §5.6.2):
from facts alone here, and from a course as it is stored, with the reads it takes. Every value is a marker."""
from functools import partial

import pytest

from src.composition import coaching_setup
from src.composition.coaching_setup import learning_call_course, learning_course_cutoff
from src.domain.coaching.registry import CoachingRegistry
from src.domain.coaching.api import SittingLine
from src.domain.coaching_types.learning.call_course import CallCourse, call_course
from src.domain.coaching_types.learning.kept_call import TASK_MAX, CallTask
from src.domain.coaching_types.learning.tutor_call_block import COURSE_WISHES_MAX, LessonLists, render_course_block
from src.domain.coaching_types.learning.word_lists import NextUp
from src.services.coaching.call_reader import CallReader
from tests.support.coaching_store_kit import SLUG, USER, value
from tests.support.learning_kit import facts
from tests.unit.coaching.write_world import ZONE, item
from tests.unit.coaching_types.learning.lesson_world import LessonWorld
from tests.unit.coaching_types.learning.test_learning_records import REGISTRY


def _at(named):
    return SittingLine("plan-1", 1, "u1", 1, named)


RUNNING, COMING = (_at("u1:l1"), {"call": "Toy task  one"}), (_at("u1:l2"), {"call": "Toy task two", "what": "toy subject"})


@pytest.mark.parametrize("active, today, coming, had_today, task", [
    (True, RUNNING, COMING, True, CallTask("Toy task one", RUNNING[0])),        # the day's lesson, not the next one
    (True, None, COMING, False, CallTask("Toy task two", COMING[0])),
    (True, None, COMING, True, None),                                           # the day's lesson ran no plan's line
    (True, (_at("u1:l1"), {}), COMING, True, None),                             # its line asks nothing of a call
    (True, None, None, False, None),
    (False, None, COMING, False, None),                                         # paused or stopped: practice
], ids=["today", "next", "trial", "no-part", "no-line", "paused"])
def test_the_calls_task_is_the_days_lessons_and_the_next_ones_on_a_day_without_one(active, today, coming, had_today, task):
    assert call_course(facts(), active, today, coming, had_today).task == task


def _wishes(*said):
    return facts(*(value(f"w{n}", "how_coached", {"text": text}, minute=n, key=f"wish-{n}")
                   for n, text in enumerate(said, 1)))


@pytest.mark.parametrize("said, given", [
    (("Toy old", "Toy new"), "Toy new; Toy old"),
    (("Toy old", "b" * COURSE_WISHES_MAX), "b" * COURSE_WISHES_MAX),                    # the older one has no room
    (("Toy old", "b" * COURSE_WISHES_MAX, "Toy new"), "Toy new; Toy old"),              # one too long: left out whole
    ((("toy " * COURSE_WISHES_MAX),), ("toy " * (COURSE_WISHES_MAX // 4)).strip()),     # alone and longer than the room
    ((), ""),
], ids=["order", "full", "whole-ones", "one-huge", "none"])
def test_the_newest_wishes_reach_the_call_first_and_whole(said, given):
    wishes = call_course(_wishes(*said), True, None, None, False).how_to_talk
    assert wishes == given
    assert f'how_to_talk: "{given}"' in render_course_block({"how_to_talk": wishes}, "", LessonLists(), "")


def test_a_long_task_is_cut_to_what_a_plan_line_may_hold():
    [task] = [call_course(facts(), True, None, (_at("u1:l1"), {"call": "toy " * 200}), False).task]
    assert len(task.text) <= TASK_MAX and task.text.endswith("toy")


def test_the_languages_go_by_their_names_and_the_open_wishes_together():
    held = facts(value("v1", "learning:language", {"value": "es"}),
                 value("v2", "learning:first_language", {"value": "other", "name": "Toylang"}),
                 value("w1", "how_coached", {"text": "Toy wish one"}, key="w1"),
                 value("w2", "how_coached", {"text": "Toy wish two"}, key="w2", status="ended"),
                 value("w3", "how_coached", {"text": "Toy  wish three"}, key="w3"))
    course = call_course(held, True, None, None, False)
    assert (course.language, course.first_language, course.how_to_talk) == ("Spanish", "Toylang",
                                                                            "Toy wish one; Toy wish three")
    assert call_course(facts(), True, None, None, False) == CallCourse()


def test_what_comes_next_is_the_coming_lines_phrases_or_its_subject():
    records = [{"id": "F01", "text": "toy phrase"}]
    named = (_at("u1:l2"), {"items": ("F01",), "what": "toy subject"})
    assert call_course(facts(), True, RUNNING, named, True, records).next_up == NextUp(phrases=("toy phrase",))
    assert call_course(facts(), True, RUNNING, COMING, True).next_up == NextUp(about="toy subject")


# ----------------------------------------------------------------------------- over a stored course


async def test_a_call_of_a_stored_course_has_its_lines_task_and_reads_a_bounded_few_documents(kit_db):
    world = await LessonWorld(kit_db).begin(({"items": ["G01"], "call": "Toy task one"}, {"what": "Toy line two"}))
    turn = await world.turn()
    await world.wrote(turn.coaching("start", item("set", attribute="learning:language", fields={"value": "es"})))
    of = learning_call_course(REGISTRY, world.store)
    world.kit.meter.take()
    course = await of(USER, SLUG, ZONE)
    assert world.kit.meter.take() <= 25
    assert course.language == "Spanish" and course.task == CallTask("Toy task one", _at("u1:l1"))
    assert course.next_up == NextUp() and course.read         # the line names an item that is no phrase of a copy
    assert await learning_course_cutoff(REGISTRY, world.store)(USER, SLUG) == 4


async def test_the_evenings_call_is_of_the_lesson_the_day_had_and_the_next_days_of_the_next_line(kit_db, monkeypatch):
    """A lesson done in chat moves the course on; the call that follows it the same day still practises that lesson, since
    nothing of the next line was taught."""
    world = await LessonWorld(kit_db).begin(({"what": "Toy line one", "call": "Toy task one"},
                                             {"what": "Toy line two", "call": "Toy task two"}))
    turn = await world.turn()
    await world.wrote(turn.lesson("open"))
    await world.wrote(turn.lesson("close", line_ran="yes", evidence=[{"kind": "sample", "fields": {
        "skill": "writing", "help": "alone"}}]))
    assert world.next_line() == "u1:l2"
    monkeypatch.setattr(coaching_setup, "CallReader", partial(CallReader, clock=world.clock))
    of = learning_call_course(REGISTRY, world.store)
    course = await of(USER, SLUG, ZONE)
    assert course.task == CallTask("Toy task one", _at("u1:l1")) and course.next_up == NextUp(about="Toy line two")
    world.night()
    assert (await of(USER, SLUG, ZONE)).task == CallTask("Toy task two", _at("u1:l2"))


async def test_a_learning_project_that_is_no_course_costs_one_read_and_gives_nothing(kit_db):
    world = LessonWorld(kit_db)
    world.kit.meter.take()
    assert await learning_call_course(REGISTRY, world.store)(USER, SLUG, ZONE) is None
    assert await learning_course_cutoff(REGISTRY, world.store)(USER, SLUG) is None
    assert world.kit.meter.take() <= 2


def test_until_learning_is_registered_a_call_asks_the_kernel_nothing():
    dark = CoachingRegistry.build([])
    assert learning_call_course(dark, object()) is None and learning_course_cutoff(dark, object()) is None
