"""What the count of an intake's tasks rests on (`domain/coaching_types/learning/level_count.py`): what the learner did, not how many
times or under which name the tutor wrote it down. Over the real reader and tools; every value is a marker."""
from tests.unit.coaching.write_world import item
from tests.unit.coaching_types.learning.test_level_count import READ, WRITTEN, _can_do, course  # noqa: F401


def _attempt(half, help_="alone", n=0, of="reading", said="reading", note=""):
    return item("observe", kind="learning:can_do_attempt", note=note,
                fields={"can_do": _can_do(of, half, n), "skill": said, "help": help_})


async def _on_one_message(course, *attempts):  # noqa: F811
    await course.world.wrote((await course.world.turn()).coaching("intake", *attempts))


async def _half_of_reading(course):  # noqa: F811
    await course.tasks("writing", WRITTEN)
    shown = await course.shown()
    return None if shown is None else shown[0].removeprefix("- reading: ").partition(",")[0]


async def test_one_answer_written_down_three_times_does_not_raise_the_level(course):  # noqa: F811
    """At B1 one text managed of two and none at B1+: an even split with the one at A2+. So it is A2+, two of three."""
    await course.tasks("reading", "A1 yes, A2+ yes, B1 no, B1+ no")
    await _on_one_message(course, *(_attempt("B1", note=f"toy {n}") for n in range(3)))
    assert await _half_of_reading(course) == "A2+"


async def test_one_answer_missed_and_written_down_three_times_does_not_lower_it(course):  # noqa: F811
    await course.tasks("reading", "A1 yes, A2+ yes, A2+ yes, A2+ yes")
    await _on_one_message(course, *(_attempt("B1", "not_done", note=f"toy {n}") for n in range(3)))
    assert await _half_of_reading(course) == "A2+"


async def test_a_can_do_of_another_skill_proves_nothing_of_this_one(course):  # noqa: F811
    await course.tasks("reading", "A2 yes, A2 yes, A2 yes, A2 yes, A2 yes")
    for n in range(6):
        await _on_one_message(course, _attempt("B1", of="writing", n=n))
    assert await _half_of_reading(course) == "A2"


async def test_an_intake_longer_than_two_weeks_is_counted_whole(course):  # noqa: F811
    await course.tasks("reading", "A2 yes, A2+ yes, B1 no")
    course.world.night(16)
    await course.tasks("reading", "A2+ yes, A2+ no")
    await course.tasks("writing", WRITTEN)
    assert (await course.shown())[0].startswith("- reading: A2+, 3 managed of 5 ")


async def test_a_task_recorded_without_help_named_is_told_and_moves_nothing(course):  # noqa: F811
    await course.tasks("reading", "A2 yes, A2 yes, A2 yes")
    for n in range(2):
        await _on_one_message(course, item("observe", kind="learning:can_do_attempt",
                                           fields={"can_do": _can_do("reading", "B1", n), "skill": "reading"}))
    await course.tasks("writing", WRITTEN)
    reading = (await course.shown())[0]
    assert reading.startswith("- reading: A2, 3 managed of 3 ") and "2 with no `help` on record" in reading


async def test_a_second_intake_on_the_same_day_leaves_the_first_ones_tasks_out(course):  # noqa: F811
    await course.tasks("reading", READ)
    await course.tasks("writing", WRITTEN)
    await course.world.acquainted()
    await course.bound("goals")
    await course.bound("intake")
    assert await course.shown() is None
    await course.tasks("reading", "B1 yes, B1 yes, B1 yes, B1 yes, B1 yes")
    await course.tasks("writing", WRITTEN)
    assert (await course.shown())[0].endswith("managed of tried: B1 5 of 5")
