"""A skill the course leaves for later (`vocabulary.LATER_SKILLS`) is never named as missing: nobody asks for it, so such
a line would stand for ever and push the coach to what cannot be done (COACHING_PLATFORM_RFC §5.3.4, §5.6.1). On one
section's facts, over whole runs of a stored course, and against the step texts that leave it. Every value is a marker."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching.anchors import Anchor, Anchors
from src.domain.coaching_types.learning import strands
from src.domain.coaching_types.learning.steps import CALLS_READ, READING_TASKS, WRITING_TASKS
from src.domain.coaching_types.learning.vocabulary import ASKED_SKILLS, LATER_SKILLS, SKILLS
from src.adapters.filesystem_skill_loader import SYSTEM_SKILLS_ROOT
from tests.support.coaching_store_kit import at
from tests.unit.coaching.write_world import DAY, item
from tests.unit.coaching_types.learning.day_course import DayCourse
from tests.unit.coaching_types.learning.lesson_world import TOLD, LessonWorld, verdict
from tests.unit.coaching_types.learning.test_learning_strands import _ago, _evidence, _facts


def _kinds(*evidence):
    held = _facts(evidence=evidence)
    return strands.kinds_of_work(replace(held, anchors={"sitting": Anchors(
        by_step={"sitting": Anchor("s-1", _ago(1), at(_ago(1)))})}))


def test_the_skills_are_those_asked_for_and_those_left_for_later():
    assert set(ASKED_SKILLS) | set(LATER_SKILLS) == set(SKILLS) and not set(ASKED_SKILLS) & set(LATER_SKILLS)


def test_only_a_skill_the_course_asks_for_is_named_as_left_out():
    assert _kinds().endswith("nothing in 14 days: reading, speaking, writing")
    assert "nothing" not in _kinds(*(_evidence("learning:sample", 2, skill) for skill in ASKED_SKILLS))


def test_work_at_a_later_skill_that_is_on_record_is_still_shown():
    assert "last: listening Sat 2027-03-06 · nothing in 14 days: reading, speaking, writing" in _kinds(
        _evidence("learning:sample", 2, "listening"))


@pytest.mark.parametrize("name", ["coach-intake", "coach-block-check", "coach-unit-plan", "coach-unit-map"])
def test_the_texts_leave_for_later_what_the_code_does(name):
    """The day a text asks for listening, `LATER_SKILLS` lets it go."""
    said = " ".join((SYSTEM_SKILLS_ROOT / name / "SKILL.md").read_text(encoding="utf-8").replace("*", "").split()).lower()
    assert "left for later" in said and all(skill in said for skill in LATER_SKILLS)


async def test_no_run_of_a_course_asks_for_listening(kit_db):
    course = await DayCourse(kit_db).begin([{"what": "Toy line one", "items": ["G01"]}])
    turn = await course.turn()
    await course.wrote(turn.lesson("open"))
    await course.wrote(turn.lesson("record", evidence=[verdict("G01")]))
    await course.wrote(turn.lesson("close", line_ran="yes"))
    message = await course.day(DAY + timedelta(days=1))
    chat = (await course.turn()).note
    assert "nothing in 14 days: reading, speaking\n" in chat                    # writing was worked at
    assert "listening" not in chat and "listening" not in message.note


async def test_the_intake_waits_for_a_level_of_listening_and_for_no_sample_of_it(kit_db):
    course = await LessonWorld(kit_db).begin((), bound_for="intake")
    note = (await course.turn()).note
    for skill in SKILLS:
        assert f"- learning:level:{skill}: open" in note
        assert (f"- learning:sample:{skill}: open" in note) == (skill in ASKED_SKILLS)
    await course.wrote((await course.turn()).coaching(
        "intake", item("set", attribute="learning:level", key="listening", standing="not_shown")))
    assert [line for line in (await course.turn()).note.split("\n") if "listening" in line] == [
        "- learning:level:listening: not shown"]


async def test_the_intake_is_not_over_while_listening_has_neither_a_level_nor_not_shown(kit_db):
    """Left for later, not left out: its text has it written down as `not_shown`, and the exit holds it to that."""
    course = await LessonWorld(kit_db).begin((), bound_for="intake")
    turn = await course.turn()
    await course.wrote(turn.coaching("intake", item("set", attribute="learning:first_language", fields={"value": "other"}), *TOLD, *(
        item("set", attribute="learning:level", key=skill, fields={"value": "A1"}) for skill in ASKED_SKILLS)))
    await course.tried("reading", READING_TASKS)
    await course.tried("writing", WRITING_TASKS)
    await course.called(CALLS_READ)                                             # nothing but listening holds the end
    over = item("set", attribute="bound_for", value="goals")
    refused = await turn.coaching("intake", over)
    assert refused.failed and "learning:level:listening" in refused.result_str
    assert not any(f"learning:level:{skill}" in refused.result_str for skill in ASKED_SKILLS)
    await course.wrote(turn.coaching(
        "intake", item("set", attribute="learning:level", key="listening", standing="not_shown"), over))
