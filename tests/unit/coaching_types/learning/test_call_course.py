"""What a call takes from its course (`domain/coaching_types/learning/call_course.py`, COACHING_PLATFORM_RFC §5.6.2):
from facts alone here, and from a course as it is stored, with the reads it takes. Every value is a marker."""
from functools import partial

import pytest

from src.composition import coaching_setup
from src.composition.coaching_setup import learning_call_course, learning_course_cutoff
from src.domain.call_local_tool import serve
from src.domain.coaching.registry import CoachingRegistry
from src.domain.coaching.api import SittingLine
from src.domain.coaching_types.learning.call_course import (INTAKE_TASKS, UNIT_TASK, WAITING_TALK, CallCourse,
                                                                  call_course)
from src.domain.coaching_types.learning.call_word_lists import course_tools, next_about
from src.domain.coaching_types.learning.kept_call import TASK_MAX, CallTask
from src.domain.coaching_types.learning.tutor_call_block import COURSE_WISHES_MAX, render_course_block
from src.domain.coaching_types.learning.word_lists import NextUp
from src.services.coaching.call_reader import CallReader
from tests.support.coaching_store_kit import SLUG, USER, value
from tests.support.learning_kit import DAY, WORDS, facts, words_file
from tests.unit.coaching.write_world import ZONE, item
from tests.unit.coaching_types.learning.lesson_world import ANY_SHEET, LessonWorld, verdict
from tests.unit.coaching_types.learning.test_learning_records import REGISTRY


def _at(named):
    return SittingLine("plan-1", 1, "u1", 1, named)


COMING = (_at("u1:l2"), {"call": "Toy task two", "what": "toy subject"})


@pytest.mark.parametrize("active", [True, False])
@pytest.mark.parametrize("bound, talks", [(None, False), ("start", False), ("unit_plan", True)])
def test_a_line_that_names_a_call_gives_none_its_task(active, bound, talks):
    """What a call plays is the sheet of a lesson (`test_call_plays_its_sheet.py`); an older plan's line lends it nothing."""
    course = call_course(facts(*([value("b1", "bound_for", {"value": bound})] if bound else [])), active, COMING, (), ())
    assert course.sheet is None and (course.task is not None) == (talks and active)
    assert course.task is None or course.task.line is None and "Toy task" not in course.task.text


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
    wishes = call_course(_wishes(*said), True, None, (), ()).how_to_talk
    assert wishes == given
    assert f'how_to_talk: "{given}"' in render_course_block({"how_to_talk": wishes}, "", "")


def _whole_words(text, source):
    """`text` is the beginning of `source`, cut between two words."""
    return source.startswith(text) and source[len(text):][:1] in ("", " ")


def test_no_task_is_cut_inside_a_word():
    long = " ".join(f"toyword{n}" for n in range(200))
    meeting = value("s1", "situations", {"text": long}, key="s1")
    talk = call_course(facts(value("v1", "bound_for", {"value": "unit_plan"}), meeting), True, None, (), ()).task
    unit = call_course(facts(), True, None, (), (), spent=({"what": long}, ())).task
    intake = call_course(facts(value("v1", "bound_for", {"value": "intake"}), meeting), True, None, (), (), intake_calls=1).task
    assert _whole_words(talk.text, f"{WAITING_TALK}a role play of a situation of theirs. The situation: {long}")
    assert _whole_words(unit.text, UNIT_TASK + long)
    before, after = INTAKE_TASKS[1].split("{refused}")
    before += ("2. They hold to what they need when it is refused. You are the other side of this situation of theirs, and you "
               "object once, with a reason: ")
    assert intake.text.startswith(before) and intake.text.endswith(after)               # the task's own words all stand
    assert _whole_words(intake.text[len(before):-len(after)], long)
    assert all(TASK_MAX - 15 < len(task.text) <= TASK_MAX for task in (talk, unit, intake))


def test_each_task_of_the_intake_keeps_its_end_with_a_long_entry_of_theirs_in_it():
    said = ("toy " * 75).strip() + "."                                           # 300 characters
    assert len(said) == 300
    held = facts(value("v1", "bound_for", {"value": "intake"}), value("s1", "situations", {"text": said}, key="s1"),
                 value("i1", "interests", {"text": said}, key="i1"))
    texts = [call_course(held, True, None, (), (), intake_calls=n).task.text for n in range(len(INTAKE_TASKS))]
    assert [n for n, text in enumerate(texts) if said in text] == [1, 2]
    assert all(text.endswith(task[-60:]) and len(text) < TASK_MAX for text, task in zip(texts, INTAKE_TASKS))


def test_the_languages_go_by_their_names_and_the_open_wishes_together():
    held = facts(value("v1", "learning:language", {"value": "es"}),
                 value("v2", "learning:first_language", {"value": "other", "name": "Toylang"}),
                 value("w1", "how_coached", {"text": "Toy wish one"}, key="w1"),
                 value("w2", "how_coached", {"text": "Toy wish two"}, key="w2", status="ended"),
                 value("w3", "how_coached", {"text": "Toy  wish three"}, key="w3"))
    course = call_course(held, True, None, (), ())
    assert (course.language, course.first_language, course.how_to_talk) == ("Spanish", "Toylang",
                                                                            "Toy wish one; Toy wish three")
    assert call_course(facts(), True, None, (), ()) == CallCourse()


def test_what_comes_next_is_the_coming_lines_phrases_or_its_subject():
    records = [{"id": "F01", "text": 'a toy thing: "toy phrase"'}]
    named = (_at("u1:l2"), {"items": ("F01",), "what": "toy subject"})
    assert call_course(facts(), True, named, (), (), phrase_records=records).next_up == NextUp(phrases=("toy phrase",))
    assert call_course(facts(), True, COMING, (), ()).next_up == NextUp(about="toy subject")


# ----------------------------------------------------------------------------- over a stored course


async def test_a_call_of_a_stored_course_has_its_lessons_sheet_and_reads_a_bounded_few_documents(kit_db):
    world = await LessonWorld(kit_db).begin(({"items": ["G01"]}, {"what": "Toy line two"}))
    turn = await world.turn()
    await world.wrote(turn.coaching("start", item("set", attribute="learning:language", fields={"value": "es"})))
    await world.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    await world.wrote(turn.lesson("close", line_ran="yes"))
    of = learning_call_course(REGISTRY, world.store)
    world.kit.meter.take()
    course = await of(USER, SLUG, ZONE)
    assert world.kit.meter.take() <= 28         # events and the agreed days, which say whether a call was agreed, among them
    assert course.language == "Spanish" and course.task is None
    assert (course.sheet.lesson, course.sheet.line) == (world.lessons()[0]["id"], _at("u1:l1"))
    assert course.sheet.sheet.situation == ANY_SHEET["situation"]
    assert course.next_up == NextUp(about="Toy line two") and course.read       # the call is of line one, so two comes next
    assert await learning_course_cutoff(REGISTRY, world.store)(USER, SLUG) == 4


@pytest.mark.parametrize("items, up", [
    (["F14"], NextUp(phrases=("Buenos días", "Perdone", "Muchas gracias", "De nada", "Lo siento", "No pasa nada",
                              "Hasta luego"))),
    (["F01", "F02", "F03", "F04"], NextUp(phrases=("¿Puede repetirlo más despacio?", "¿Me lo puede escribir?",
                                                   "¿Cómo se escribe?", "No he entendido la última parte"))),
    (["F12"], NextUp(about="Toy line one")),                                     # a place, with no phrase named for it
], ids=["a-function-with-phrases", "functions-of-one-phrase", "a-description"])
async def test_a_stored_courses_next_phrases_are_those_its_pack_words_in_the_language(kit_db, items, up):
    """Over the shipped pack's own copy: a line of language functions brings what is said, never what they are called."""
    world = await LessonWorld(kit_db).begin(({"items": items, "what": "Toy line one"},))
    turn = await world.turn()
    await world.wrote(turn.coaching("start", item("set", attribute="learning:language", fields={"value": "es"})))
    course = await learning_call_course(REGISTRY, world.store)(USER, SLUG, ZONE)
    assert course.next_up == up
    asked = serve(course_tools(WORDS, words_file(), None, "", DAY, course)[-1], {}, set())
    assert (list(asked[1]) == [p.lower() for p in up.phrases]) if up.phrases else (asked[0] == next_about(up.about))


async def test_the_evenings_call_is_of_the_lesson_the_day_had_and_the_next_days_of_the_next_line(kit_db, monkeypatch):
    """A lesson held in the chat is the call's until its own call is in, the same day and later; the call after that plays the
    same situation once more, since nothing of the next line was taught, until the next lesson has a sheet."""
    world = await LessonWorld(kit_db).begin(({"what": "Toy line one"}, {"what": "Toy line two"}))
    turn = await world.turn()
    await world.wrote(turn.lesson("open"))
    await world.wrote(turn.lesson("close", line_ran="yes", evidence=[{"kind": "sample", "fields": {
        "skill": "writing", "help": "alone"}}]))
    assert world.next_line() == "u1:l1"
    monkeypatch.setattr(coaching_setup, "CallReader", partial(CallReader, clock=world.clock))
    of = learning_call_course(REGISTRY, world.store)
    course = await of(USER, SLUG, ZONE)
    assert (course.sheet.lesson, course.sheet.line, course.task) == (world.lessons()[0]["id"], _at("u1:l1"), None)
    assert course.next_up == NextUp(about="Toy line two")
    world.night()
    assert (await of(USER, SLUG, ZONE)).sheet == course.sheet
    await world.call_in()
    assert world.next_line() == "u1:l2"
    again = await of(USER, SLUG, ZONE)
    assert (again.sheet, again.task, again.repeat) == (None, CallTask(ANY_SHEET["situation"], None), True)
    assert again.next_up == NextUp(about="Toy line two")
    await world.wrote((await world.turn()).lesson("open", call_sheet={**ANY_SHEET, "situation": "Toy scene two."}))
    second = await of(USER, SLUG, ZONE)
    assert (second.sheet.lesson, second.sheet.line) == (world.lessons()[1]["id"], _at("u1:l2"))
    assert second.sheet.sheet.situation == "Toy scene two." and not second.repeat


async def test_a_learning_project_that_is_no_course_costs_one_read_and_gives_nothing(kit_db):
    world = LessonWorld(kit_db)
    world.kit.meter.take()
    assert await learning_call_course(REGISTRY, world.store)(USER, SLUG, ZONE) is None
    assert await learning_course_cutoff(REGISTRY, world.store)(USER, SLUG) is None
    assert world.kit.meter.take() <= 2


def test_until_learning_is_registered_a_call_asks_the_kernel_nothing():
    dark = CoachingRegistry.build([])
    assert learning_call_course(dark, object()) is None and learning_course_cutoff(dark, object()) is None
