"""A learner who goes quiet in the intake (`DayPlan.speaks`, `day_message.composed`): the comeback and the welcome reach them
though the practice rests, through the real day task over the course's own records. Every value is a marker."""
from datetime import timedelta

from src.domain.coaching_types.learning.practice import ASSESSMENT_LINE
from tests.support.learning_kit import word
from tests.unit.coaching.write_world import DAY, item
from tests.unit.coaching_types.learning.day_course import DayCourse


async def _weeks(course, first, days=21):
    """The messages of `days` days in a row, by the day they went out."""
    runs = {n: await course.day(DAY + timedelta(days=n)) for n in range(first, first + days)}
    return {n: run for n, run in runs.items() if run.event is not None}


async def _quiet(kit_db, bound_for):
    course = await DayCourse(kit_db).begin((), bound_for=bound_for)
    course.keep_words(word("W1"), word("W2"))
    await course.turn()                                             # the last the learner writes
    return course


async def test_three_weeks_of_silence_in_the_intake_bring_one_comeback_with_no_word_in_it(kit_db):
    sent = await _weeks(await _quiet(kit_db, "intake"), 1)
    [comeback] = sent.values()
    assert comeback.lines == ("row: comeback", ASSESSMENT_LINE) and "W1" not in comeback.whole


async def test_the_comeback_comes_on_the_day_it_would_outside_the_intake(kit_db):
    outside, inside = [await _weeks(await _quiet(kit_db, bound), 1) for bound in ("unit_plan", "intake")]
    days = [[n for n, run in sent.items() if run.lines[0] == "row: comeback"] for sent in (outside, inside)]
    assert days == [[7], [7]] and any("W1" in line for line in outside[7].lines)


async def test_a_day_of_the_intake_with_nothing_to_say_is_silent_and_an_agreed_one_invites(kit_db):
    course = await _quiet(kit_db, "intake")
    await course.agree("tuesday")
    sent = await _weeks(course, 1, 3)
    assert list(sent) == [1] and sent[1].lines[:2] == ("row: practice", ASSESSMENT_LINE)
    assert sent[1].lines[-1].startswith("sitting offer: ")


async def test_the_day_after_a_dated_pause_brings_the_welcome(kit_db):
    course = await _quiet(kit_db, "intake")
    turn = await course.turn()
    await course.wrote(turn.coaching("pause", item("add", attribute="pauses", fields={
        "start": DAY.isoformat(), "resumes_on": (DAY + timedelta(days=10)).isoformat(), "break_kind": "ordinary",
        "practice": "none", "contact": "unsaid"})))
    sent = await _weeks(course, 1)
    assert sent[10].lines == ("row: welcome", ASSESSMENT_LINE) and "W1" not in sent[10].whole
    assert min(sent) == 10
