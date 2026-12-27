"""What the tasks of an intake add up to (`domain/coaching_types/learning/level_count.py`): the rule on toy half-levels, held against
the one the step's text gives, and the section of the summary in each state of a course, over the real reader and tools. Every value
is a marker."""
from pathlib import Path

import pytest

from src.composition import coaching_setup
from src.domain.coaching.names import RecordKind
from src.domain.coaching.run_kind import RunKind
from src.domain.coaching.summary import SUMMARY_MAX, render_summary
from src.domain.coaching_types.learning.level_count import HEAD, HEAD_WHOLE, LevelCount, count_level
from src.domain.coaching_types.learning.views import LEVEL_BUDGET
from src.domain.coaching_types.learning.vocabulary import CALL_UNREAD
from src.services.coaching.programme_reader import ProgrammeReader
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.write_world import DAY, item
from tests.unit.coaching_types.learning.lesson_world import LessonWorld
from tests.unit.coaching_types.learning.test_learning_records import LEARNING, REGISTRY

SCALE = ("A1", "A1+", "A2", "A2+", "B1", "B1+")
SECTION = "learning:level_count"


def _tries(said, texts=None):
    """`A2 + , B1 -`: a half-level and whether it was managed, each on a message of its own unless `texts` names them."""
    marks = [entry.split() for entry in said.split(",")] if said else []
    names = texts or [f"m{n}" for n in range(len(marks))]
    return [(half, mark == "yes", text) for (half, mark), text in zip(marks, names)]


# ----------------------------------------------------------------------------- the rule


@pytest.mark.parametrize("said, half, managed, tried", [
    ("A2 yes, A2+ yes, B1 no, A2+ yes, A2+ no", "A2+", 3, 5),                    # the border, and two more texts at it
    ("A2+ yes, A2+ yes, B1 yes", "B1", 3, 3),                                    # writing: half a level up, managed
    ("A2+ yes, A2+ yes, B1 no", "A2+", 2, 3),                                    # and not: never the one they failed
    ("A2 yes, A2 yes, A2 yes", "A2", 3, 3),                                      # easy ones prove no more than they are
    ("A2 yes, A2 yes, B1 yes", "A2+", 3, 3),                                     # what lies above it proves it too
    ("A2 no, A2 no, A2 no, B1 yes, B1 yes, B1 yes", "B1", 3, 3),                 # the highest counts
    ("A1 yes, A1 yes, A1 no, B1+ no, B1+ no", "A1", 2, 3),                       # what lies further off does not
])
def test_the_highest_half_level_with_most_of_the_tasks_at_it_or_next_to_it_managed(said, half, managed, tried):
    count = count_level(_tries(said), SCALE)
    assert (count.half, count.managed, count.tried) == (half, managed, tried)


@pytest.mark.parametrize("said, texts, lacks", [
    ("", None, "there are 0"), ("A2 yes", None, "there is 1"), ("A2 yes, A2 yes", None, "there are 2"),
    ("A1 yes, A2+ yes, B1+ yes", None, "no 3 of the tasks lie at one"),
    ("A2 yes, A2 yes, A2 no, A2 no", None, "at no half-level were most"),         # half is not most
    ("A2 yes, A2 yes, B1 no", None, "at no half-level were most"),                # two at A2, and nothing managed at A2+ or higher
    ("A2 no, A2 no, A2 no", ["m1", "m1", "m1"], "at no half-level were most"),    # more texts would not help
    ("A2 yes, A2 yes, A2 yes", ["m1", "m1", "m1"], "recorded on one message"),
])
def test_what_is_missing_for_a_count_is_said(said, texts, lacks):
    count = count_level(_tries(said, texts), SCALE)
    assert count.half is None and lacks in count.lacks


def test_two_texts_are_enough():
    assert count_level(_tries("A2 yes, A2 yes, A2 yes", ["m1", "m1", "m2"]), SCALE) == LevelCount("A2", 3, 3, 2)


def test_next_to_it_goes_by_the_half_levels_of_the_pack():
    tries = _tries("A2 yes, A2 yes, B1 yes")
    assert count_level(tries, SCALE).half == "A2+" and count_level(tries, ("A1", "A2", "B1")).half == "B1"


def test_the_section_gives_the_rule_of_the_steps_text():
    """A change of the text's rule is a change of the count: this is where it shows."""
    text = " ".join(Path("src/skills/smart/coach-intake/SKILL.md").read_text().split())
    assert ("after the fourth meeting: the highest half-level where they managed most of at least three tasks tried at it or next to "
            "it, from two texts or more.") in text
    assert "most of at least three tasks at it or next to it were managed, from two texts or more" in HEAD
    assert "one of those managed lies at it or higher" in HEAD              # the one condition the text lacks is said


# ----------------------------------------------------------------------------- the section


def _can_do(skill, half, n=0):
    [pack] = [p for p in coaching_setup._course_things(LEARNING).packs if p.code == "es"]
    return [c.id for c in pack.can_dos if (c.skill, c.half) == (skill, half)][n]


class Course:
    """A course in its intake, whose tasks are recorded as the tutor records them, each on a message of its own."""

    def __init__(self, world):
        self.world = world
        self.reader = ProgrammeReader(world.store, REGISTRY, {})

    async def tasks(self, skill, said, help_=None):
        for half, managed, _ in _tries(said):
            named = _can_do(skill, half) if half in SCALE or half == "B2" else half
            fields = {"can_do": named, "skill": skill, "help": help_ or ("alone" if managed else "not_done")}
            await self.world.wrote((await self.world.turn()).coaching("intake", item(
                "observe", kind="learning:can_do_attempt", fields=fields)))

    async def bound(self, step):
        await self.world.wrote((await self.world.turn()).coaching("learning:level_change", item(
            "set", attribute="bound_for", value=step, why="correction: toy")))

    async def read(self, state=True):
        return await self.reader.read(USER, SLUG, "learning", self.world.today(), DAY, state=state)

    async def shown(self, kind=RunKind.CHAT, uncut=False):
        """The section's lines after its head; None when it is not there."""
        text = render_summary(await self.read(), kind, uncut).text
        assert len(text) < SUMMARY_MAX or uncut
        lines, head = text.split("\n"), HEAD_WHOLE if uncut else HEAD
        if head not in lines:
            assert "LEVEL COUNTED" not in text
            return None
        at = lines.index(head)
        return lines[at + 1:at + 3]


@pytest.fixture
async def course(kit_db):
    world = await LessonWorld(kit_db).begin((), bound_for="intake")
    await world.wrote((await world.turn()).coaching("start", item("set", attribute="learning:language", value="es", why="correction: toy")))
    return Course(world)


READ, WRITTEN = "A2 yes, A2+ yes, B1 no, A2+ yes, A2+ no", "A2+ yes, A2+ yes, B1 yes"       # five and three


async def test_it_stands_once_the_tasks_of_both_skills_are_in_and_never_before(course):
    assert await course.shown() is None
    await course.tasks("reading", READ)
    await course.tasks("writing", "A2+ yes, A2+ yes")
    assert await course.shown() is None and await course.shown(uncut=True) is None      # the last one of either is missing
    await course.tasks("writing", "B1 yes")
    assert await course.shown() == await course.shown(uncut=True) == [
        "- reading: A2+, 3 managed of 5 tried at it or next to it, over 5 messages of theirs; managed of tried: A2 1 of 1, "
        "A2+ 2 of 3, B1 0 of 1",
        "- writing: B1, 3 managed of 3 tried at it or next to it, over 3 messages of theirs; managed of tried: A2+ 2 of 2, B1 1 of 1"]


async def test_reading_one_task_short_shows_nothing_either(course):
    await course.tasks("writing", WRITTEN)
    await course.tasks("reading", "A2 yes, A2+ yes, B1 no, A2+ yes")
    assert await course.shown() is None


async def test_with_a_meeting_open_it_waits_for_its_end(course):
    await course.tasks("reading", READ)
    await course.world.wrote((await course.world.turn()).lesson("open", line="trial"))
    await course.tasks("writing", WRITTEN)
    assert await course.shown() is None and await course.shown(uncut=True) is None
    await course.world.wrote((await course.world.turn()).lesson("close", line="trial", outcome="done"))
    assert await course.shown() is not None and await course.shown(uncut=True) is not None


async def test_help_and_a_can_do_the_pack_lacks_are_told_apart_and_not_counted(course):
    await course.tasks("writing", WRITTEN)
    await course.tasks("reading", "A2 yes, A2 yes, toy-can-do yes")
    await course.tasks("reading", "A2 yes, A2 yes", help_="with_help")      # tasks of the intake all the same: five are in
    assert (await course.shown())[0] == (
        "- reading: no half-level: it takes 3 unaided tasks and there are 2; managed of tried: A2 2 of 2; "
        "not counted: 2 done with help, 1 whose can-do is not one of the pack's")


async def test_tasks_recorded_on_one_message_are_of_one_text(course):
    await course.tasks("reading", READ)
    turn = await course.world.turn()
    await course.world.wrote(turn.coaching("intake", *(item("observe", kind="learning:can_do_attempt", fields={
        "can_do": _can_do("writing", "A2", n), "skill": "writing", "help": "alone"}) for n in range(3))))
    assert "no half-level: the tasks that would give one were recorded on one message" in (await course.shown())[1]


async def test_at_the_packs_top_it_says_that_it_cannot_see_further(course):
    await course.tasks("reading", "B1+ yes, B2 yes, B2 yes, B2 yes, B2 yes")
    await course.tasks("writing", WRITTEN)
    reading, writing = await course.shown()
    assert "B2, 5 managed of 5" in reading and "the pack has no task of reading above B2" in reading and "above" not in writing


async def test_only_the_chat_of_an_intake_has_it(course):
    await course.tasks("reading", READ)
    await course.tasks("writing", WRITTEN)
    for kind in RunKind:
        assert (await course.shown(kind) is not None) is (kind is RunKind.CHAT)
    await course.world.acquainted()
    for step in ("goals", "sitting", "learning:skill_check"):
        await course.bound(step)
        assert await course.shown() is None and await course.shown(uncut=True) is None
    await course.tasks("reading", "A2 yes")              # a late write under the intake's step: at work again, and no intake
    assert (await course.read()).facts.epoch_began is not None and await course.shown() is None


async def test_an_answer_whose_marks_disagree_is_not_managed_and_the_line_reconciles_the_records(course):
    await course.tasks("reading", "A2 yes, A2 yes")
    turn = await course.world.turn()
    await course.world.wrote(turn.coaching("intake", *(item("observe", kind="learning:can_do_attempt", fields={
        "can_do": _can_do("reading", "A2"), "skill": "reading", "help": help_}) for help_ in ("alone", "with_help", "not_done"))))
    await course.world.wrote((await course.world.turn()).coaching("intake", item("observe", kind="learning:can_do_attempt", fields={
        "can_do": _can_do("writing", "A2"), "skill": "reading", "help": "alone"})))
    await course.tasks("writing", WRITTEN)
    assert (await course.shown())[0] == (
        "- reading: A2, 2 managed of 3 tried at it or next to it, over 3 messages of theirs; managed of tried: A2 2 of 3; "
        "1 recorded with marks that disagree, taken as not managed; "
        "not counted: 2 written down again for the same answer, 1 whose can-do is of another skill")


async def test_it_is_gone_once_both_levels_are_written_in_this_intake(course):
    await course.tasks("reading", READ)
    await course.tasks("writing", WRITTEN)
    for skill, gone in (("reading", False), ("writing", True)):
        await course.world.wrote((await course.world.turn()).coaching("intake", item(
            "set", attribute="learning:level", key=skill, fields={"value": "A2+"}, why="correction: toy")))
        assert (await course.shown() is None, await course.shown(uncut=True) is None) == (gone, gone)
    await course.world.acquainted()
    await course.bound("goals")
    course.world.night()
    await course.bound("intake")                        # the levels of the intake before do not hide the count of this one
    await course.tasks("reading", READ)
    await course.tasks("writing", WRITTEN)
    assert await course.shown() is not None


async def test_a_second_intake_starts_anew(course):
    await course.tasks("reading", READ)
    await course.tasks("writing", WRITTEN)
    await course.world.acquainted()
    await course.bound("goals")
    course.world.night()
    await course.bound("intake")
    assert await course.shown() is None
    await course.tasks("reading", "B1 yes, B1 yes, B1 yes, B1 yes, B1 yes")
    await course.tasks("writing", WRITTEN)
    assert (await course.shown())[0].endswith("managed of tried: B1 5 of 5")


async def test_a_course_with_no_pack_has_nothing_counted(kit_db):
    course = Course(await LessonWorld(kit_db).begin((), bound_for="intake"))
    await course.world.tried("reading", 5)
    await course.world.tried("writing", 3)
    assert await course.shown() is None


async def test_tasks_that_could_not_be_read_show_nothing_and_the_summary_stands(course, monkeypatch):
    await course.tasks("reading", READ)
    await course.tasks("writing", WRITTEN)
    whole = course.world.store.evidence_since

    async def broken(user, slug, since, kinds):
        if CALL_UNREAD in kinds:                        # the state's read; the progress section has its own
            raise RuntimeError("toy store down")
        return await whole(user, slug, since, kinds)

    monkeypatch.setattr(course.world.store, "evidence_since", broken)
    assert await course.shown() is None


async def test_the_epochs_are_read_once_in_an_intake_and_never_out_of_one(course, monkeypatch):
    read, plain = [], course.world.store.records_on

    async def noted(user, slug, kind, since):
        read.append(kind)
        return await plain(user, slug, kind, since)

    monkeypatch.setattr(course.world.store, "records_on", noted)
    began = (await course.read()).facts.epoch_began
    assert began is not None and read.count(RecordKind.EPOCH) == 1
    await course.world.acquainted()
    await course.bound("sitting")
    read.clear()
    assert (await course.read()).facts.epoch_began is None and RecordKind.EPOCH not in read


async def test_its_fullest_lines_fit_its_budget(course):
    for skill in ("reading", "writing"):
        await course.tasks(skill, "A2 yes, A2+ yes, B1 yes, B1+ yes, B2 yes, B2 yes, toy-can-do yes")
        await course.tasks(skill, "A2 yes", help_="with_help")
    lines = await course.shown()
    assert len("\n".join([HEAD, *lines]).encode()) < LEVEL_BUDGET
    assert SECTION not in render_summary(await course.read(), RunKind.CHAT).cut
