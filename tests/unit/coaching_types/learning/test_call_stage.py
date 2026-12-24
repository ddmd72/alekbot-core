"""The learner's stage in the voice partner's block (COACHING_PLATFORM_RFC §5.6.2): there as soon as the course has it,
before a unit gives the project its mode, and unchanged inside a unit. Whole calls over a stored course: the real call
service, course reader, project store and mode mirror. Every value is a marker."""
from functools import partial
from types import SimpleNamespace

import pytest

from src.composition import coaching_setup
from src.composition.coaching_setup import learning_call_course
from src.domain.coaching_types.learning.call_course import CallCourse, call_course
from src.domain.coaching_types.learning.vocabulary import STAGE
from src.services.coaching.call_reader import CallReader
from src.services.coaching.mode_mirror import ModeMirror
from src.services.coaching_types.learning.tutor_call_service import CallDelivery, TutorCallService
from tests.support.coaching_store_kit import SLUG, USER, value
from tests.support.learning_kit import facts
from tests.unit.coaching.write_world import ZONE, item
from tests.unit.coaching_types.learning.lesson_world import LessonWorld
from tests.unit.coaching_types.learning.test_learning_records import REGISTRY

WORDS, SENTENCES, GRAMMAR = "learning-words", "learning-sentences", "learning-grammar"


class _Users:
    async def get_user(self, user_id):
        return SimpleNamespace(config=SimpleNamespace(timezone=ZONE))


class CallWorld:
    """A course and the calls held of it."""

    def __init__(self, course, monkeypatch) -> None:
        monkeypatch.setattr(coaching_setup, "CallReader", partial(CallReader, clock=course.clock))
        self.course, self.projects = course, course.host.projects
        self.mirror = ModeMirror(self.projects, course.store, course.clock)
        self.calls = TutorCallService(
            self.projects, course.host.guard.catalogues, course.host.store, _Users(), now=course.clock,
            delivery=CallDelivery(notifications=None, files=None, queue=None, review_deadline_s=0),
            course=learning_call_course(REGISTRY, course.store))

    async def write(self, step, *records):
        await self.course.wrote((await self.course.turn()).coaching(step, *records))

    async def stage(self, step, said):
        await self.write(step, item("set", attribute=STAGE, fields={"value": said}, why="correction: toy reason"))

    async def unit(self, name):
        await self.course.plan(({"what": "Toy line one"},), name)
        await self.mirror.mirror(USER, SLUG, STAGE)

    async def mode(self):
        """The block's `mode`, with the project read anew, as a call does; the mirror is replayed first, as every run does."""
        await self.mirror.mirror(USER, SLUG, STAGE)
        context = await self.calls.call_context(await self.projects.get_project(USER, SLUG))
        [line] = [line for line in context.block.split("\n") if line.startswith("    mode: ")]
        return line.removeprefix('    mode: "').removesuffix('"')


async def test_the_intakes_call_has_the_stage_from_the_moment_the_course_has_it(kit_db, monkeypatch):
    world = CallWorld(await LessonWorld(kit_db).begin((), bound_for="intake"), monkeypatch)
    assert (await world.projects.get_project(USER, SLUG)).mode is None and await world.mode() == ""
    await world.stage("intake", WORDS)
    assert await world.mode() == WORDS
    await world.stage("intake", SENTENCES)                                       # a later evening showed more
    assert await world.mode() == SENTENCES
    assert (await world.projects.get_project(USER, SLUG)).mode is None           # the call alone knows it: no unit yet
    await world.course.acquainted()
    await world.write("goals", item("set", attribute="bound_for", value="unit_plan"))
    assert await world.mode() == SENTENCES                                       # the way to the first unit, no longer intake


async def test_inside_a_unit_the_stage_stays_and_with_the_next_one_the_new_one_comes(kit_db, monkeypatch):
    world = CallWorld(await LessonWorld(kit_db).begin((), bound_for="intake"), monkeypatch)
    await world.stage("intake", SENTENCES)
    await world.course.acquainted()
    await world.write("goals", item("set", attribute="bound_for", value="unit_plan"))
    await world.unit("u1")
    assert (await world.projects.get_project(USER, SLUG)).mode == SENTENCES and await world.mode() == SENTENCES
    world.course.night()
    await world.stage("sitting", GRAMMAR)
    assert await world.mode() == SENTENCES
    await world.write("unit_end", item("set", attribute="unit_result", fields={"result": "met"}, why="toy"))
    assert await world.mode() == GRAMMAR                                         # no unit runs that it could change midway
    await world.unit("u2")
    assert (await world.projects.get_project(USER, SLUG)).mode == GRAMMAR and await world.mode() == GRAMMAR


async def test_what_a_later_intake_finds_holds_from_then_on_though_the_old_unit_has_no_result(kit_db, monkeypatch):
    world = CallWorld(await LessonWorld(kit_db).begin((), bound_for="intake"), monkeypatch)
    await world.stage("intake", GRAMMAR)
    await world.course.acquainted()
    await world.write("goals", item("set", attribute="bound_for", value="unit_plan"))
    await world.unit("u1")
    world.course.night()
    await world.write("sitting", item("set", attribute="bound_for", value="intake"))
    assert await world.mode() == GRAMMAR
    await world.stage("intake", SENTENCES)
    assert await world.mode() == SENTENCES
    await world.course.acquainted()
    await world.write("goals", item("set", attribute="bound_for", value="plan"))
    assert (await world.projects.get_project(USER, SLUG)).mode == GRAMMAR        # the mirror waits for the next unit
    assert await world.mode() == SENTENCES                                       # the call does not go back to the old stage


def _course(stage=None, bound=None, running=False, by="sitting"):
    held = [value("v1", STAGE, {"value": stage}, by=by)] if stage else []
    held += [value("v2", "bound_for", {"value": bound})] if bound else []
    return call_course(facts(*held), True, None, None, False, running=running)


@pytest.mark.parametrize("course, mirrored, said", [
    (_course(), "", ""), (_course(), WORDS, WORDS), (CallCourse(read=False), WORDS, WORDS),     # nothing known of it
    (_course(SENTENCES), WORDS, SENTENCES),                                      # a mode the project was made with
    (_course(SENTENCES, running=True), WORDS, WORDS),
    (_course(SENTENCES, running=True), "", SENTENCES),                           # first said inside a unit: nothing to keep
    (_course(SENTENCES, "intake", running=True), WORDS, SENTENCES),              # a later intake breaks into a unit
    (_course(SENTENCES, "plan", running=True, by="intake"), WORDS, SENTENCES),   # it is over, the next unit not begun
])
def test_which_word_the_block_takes_for_the_stage(course, mirrored, said):
    assert course.mode(mirrored) == said
