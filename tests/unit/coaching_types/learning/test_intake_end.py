"""The end of the intake, held by what the learner did (`steps.READING_TASKS`, `WRITING_TASKS`, `CALLS_READ`;
`held_evidence.py`): the refusal and the summary, over a stored course and the real tools. Every value is a marker."""
import pytest

from src.domain.coaching.names import BOUND_FOR
from tests.unit.coaching.write_world import item
from tests.unit.coaching_types.learning.lesson_world import PLACED, TOLD, LessonWorld

LEVEL = "learning:level"
CLOSED_BY = "a skill short of its tasks is closed by its `learning:level`"


def _level(skill, **said):
    return item("set", attribute=LEVEL, key=skill, why="correction: toy", **said)


def _shown(skill, level="A1"):
    return _level(skill, fields={"value": level})


def _not_shown(skill):
    return _level(skill, standing="not_shown")


class Intake:
    """An intake that lacks only what the learner has to do: what they can say is told and every belief is placed."""

    def __init__(self, world):
        self.world = world

    @classmethod
    async def begun(cls, kit_db):
        self = cls(await LessonWorld(kit_db).begin((), bound_for="intake"))
        await self.wrote(*PLACED, *TOLD)
        return self

    async def wrote(self, *records):
        await self.world.wrote((await self.world.turn()).coaching("intake", *records))

    async def tried(self, skill, times, help_="alone"):
        await self.world.tried(skill, times, help_)

    async def called(self, times=1):
        await self.world.called(times)

    async def ends(self):
        """The refusal of the end, or "" when the intake ended; and the summary's line of the same turn."""
        turn = await self.world.turn()
        shown = next(ln for ln in turn.note.split("\n") if ln.startswith("- exit: done by them"))
        said = await turn.coaching("intake", item("set", attribute=BOUND_FOR, value="goals", why="correction: toy"))
        return (said.result_str if said.failed else ""), shown


@pytest.fixture
async def intake(kit_db):
    return await Intake.begun(kit_db)


async def test_the_counts_end_it_the_same_evening_and_the_refusal_names_only_what_is_missing(intake):
    refused, shown = await intake.ends()
    for named in ("reading, 0 of 5", "writing, 0 of 3", "calls with Lelik that were read, 0 of 3"):
        assert named in refused and named in shown
    assert CLOSED_BY in refused and "Until they are in, `bound_for` is left as it is." in refused
    await intake.tried("reading", 5, "not_done")                    # one they could not do counts like any other
    await intake.tried("writing", 2)
    await intake.called(3)
    refused, shown = await intake.ends()
    assert "not on record: writing, 2 of 3. They" in refused and "reading, 5 of 5" in shown
    await intake.tried("writing", 1)
    assert (await intake.ends())[0] == ""


async def test_a_refusal_on_the_evening_of_the_last_task_does_not_close_a_skill_and_the_next_day_it_does(intake):
    await intake.tried("reading", 5)
    await intake.called(3)
    await intake.wrote(_not_shown("writing"))
    assert "writing, 0 of 3" in (await intake.ends())[0]
    intake.world.night()
    assert "writing, 0 of 3" in (await intake.ends())[0]            # said before: it is said anew on a later day
    await intake.wrote(_not_shown("writing"))
    refused, shown = await intake.ends()
    assert refused == "" and "writing, 0 of 3, and no more is waited for" in shown


async def test_a_task_of_any_skill_after_the_no_makes_it_an_old_one(intake):
    await intake.tried("writing", 3)
    await intake.called(3)
    intake.world.night()
    await intake.wrote(_not_shown("reading"))
    await intake.tried("writing", 1)                                # later that evening they did one more
    assert "reading, 0 of 5" in (await intake.ends())[0]
    intake.world.night(2)
    await intake.wrote(_not_shown("reading"))
    assert (await intake.ends())[0] == ""


@pytest.mark.parametrize("skill", ["reading", "writing", "speaking"])
async def test_one_task_of_a_skill_then_its_level_the_next_day_closes_it_whichever_the_skill(intake, skill):
    for other, count in (("reading", 5), ("writing", 3)):
        await intake.tried(other, 1 if other == skill else count)
    await intake.called(1 if skill == "speaking" else 3)
    await intake.wrote(_shown(skill))
    assert ", 1 of " in (await intake.ends())[0]                    # the evening of the task
    intake.world.night()
    await intake.wrote(_shown(skill))
    assert (await intake.ends())[0] == ""


@pytest.mark.parametrize("level", ["A1", "A0", "pre_A1"])
async def test_a_level_with_nothing_of_the_skill_on_record_closes_nothing_a_beginners_neither(intake, level):
    await intake.tried("reading", 5)
    await intake.tried("writing", 3)
    intake.world.night()
    await intake.wrote(_shown("speaking", level))
    assert "calls with Lelik that were read, 0 of 3" in (await intake.ends())[0]


async def test_a_beginner_ends_by_the_same_rule_on_a_later_day(intake):
    await intake.tried("reading", 1, "not_done")
    await intake.tried("writing", 1, "not_done")
    await intake.called()
    beginner = [_shown(skill, "A0") for skill in ("reading", "writing", "speaking")]
    await intake.wrote(*beginner)
    assert "reading, 1 of 5" in (await intake.ends())[0]
    intake.world.night()
    await intake.wrote(*beginner)
    assert (await intake.ends())[0] == ""


async def test_who_showed_something_and_will_show_no_more_is_not_trapped_by_the_level_found(intake):
    await intake.tried("reading", 5)
    await intake.tried("writing", 1)
    await intake.called(3)
    await intake.wrote(_shown("writing"))
    intake.world.night()
    await intake.wrote(_not_shown("writing"))                       # kept in the log, not put in the level's place
    assert (await intake.ends())[0] == ""
    [level] = [v for v in intake.world.kit.raw("coaching_current")[LEVEL]["values"] if v["key"] == "writing"]
    assert level["fields"]["value"] == "A1"


async def test_who_refuses_every_call_or_every_task_ends_the_day_after(intake):
    skills = ("reading", "writing", "speaking")
    await intake.wrote(*map(_not_shown, skills))
    assert "0 of 3" in (await intake.ends())[0]                     # the day the intake began
    intake.world.night()
    await intake.wrote(*map(_not_shown, skills))
    assert (await intake.ends())[0] == ""


async def test_the_level_and_the_end_may_come_in_one_call(intake):
    await intake.tried("reading", 5)
    await intake.tried("writing", 3)
    intake.world.night()
    await intake.wrote(_not_shown("speaking"), item("set", attribute=BOUND_FOR, value="goals"))


async def test_a_second_intake_counts_only_what_came_since_it_began(intake):
    await intake.tried("reading", 5)
    await intake.tried("writing", 3)
    await intake.called(3)
    assert (await intake.ends())[0] == ""
    intake.world.night()
    await intake.wrote(item("set", attribute=BOUND_FOR, value="intake"))
    await intake.wrote(*PLACED)
    refused, _ = await intake.ends()
    assert "reading, 0 of 5" in refused and "writing, 0 of 3" in refused and "were read, 0 of 3" in refused
    await intake.tried("reading", 5)
    await intake.tried("writing", 3)
    await intake.called(3)
    await intake.wrote(item("set", attribute=BOUND_FOR, value="intake", why="correction: said again"))   # opens no other
    await intake.wrote(*PLACED)
    assert (await intake.ends())[0] == ""


@pytest.mark.parametrize("kind, fields", [
    ("learning:sample", {"help": "alone"}), ("learning:verdict", {"item": "G01", "verdict": "right"}), ("learning:error", {"item": "G01"}),
])
async def test_any_evidence_of_a_skill_supports_its_level_and_counts_for_no_task(intake, kind, fields):
    await intake.tried("reading", 5)
    await intake.called(3)
    await intake.wrote(item("observe", kind=kind, quote="Línea uno", fields={"skill": "writing", **fields}))
    intake.world.night()
    await intake.wrote(_shown("writing"))
    refused, shown = await intake.ends()
    assert refused == "" and "writing, 0 of 3, and no more is waited for" in shown


async def test_evidence_of_another_skill_or_of_an_earlier_intake_supports_no_level(intake):
    sample = item("observe", kind="learning:sample", quote="Línea uno", fields={"skill": "writing", "help": "alone"})
    await intake.wrote(sample)
    await intake.tried("reading", 5)
    await intake.tried("writing", 3)
    await intake.called(3)
    assert (await intake.ends())[0] == ""
    await intake.wrote(item("set", attribute=BOUND_FOR, value="intake", why="correction: toy"))      # that very evening
    await intake.wrote(*PLACED)
    await intake.tried("reading", 5)
    await intake.called(3)
    intake.world.night(2)
    await intake.wrote(_shown("writing"))
    assert "writing, 0 of 3" in (await intake.ends())[0]


@pytest.mark.parametrize("step", ["intake", "goals"])
async def test_the_refusal_never_asks_to_bind_the_course_for_the_intake_it_is_bound_for(intake, step):
    said = await (await intake.world.turn()).coaching(step, item("set", attribute=BOUND_FOR, value="goals"))
    assert said.failed and "`bound_for` is left as it is" in said.result_str
    assert "bound for intake" not in said.result_str and "bind the course" not in said.result_str
    assert ("and until then leave `bound_for` as it is" in said.result_str) is (step == "goals")


async def test_a_start_that_would_go_past_an_intake_never_held_is_still_told_to_bind_it(kit_db):
    world = await LessonWorld(kit_db).begin((), bound_for="start")
    said = await (await world.turn()).coaching("start", item("set", attribute=BOUND_FOR, value="goals", why="correction: toy"))
    assert said.failed and "until then bind the course for intake" in said.result_str
    assert "`bound_for` is left as it is" not in said.result_str
