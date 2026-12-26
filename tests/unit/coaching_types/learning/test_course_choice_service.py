"""CourseChoiceService (NATIVE_CALL_APP_RFC §5.8): which courses a tutor call can name, what they
are called, the choice moving the voice binding, and the reader of a stored course. The projects are the real store on the
evaluating fake; what a course's records say is a table, except in the last test, which reads a stored course."""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from src.adapters.firestore_project_store import FirestoreProjectStore
from src.composition.coaching_setup import learning_course_summary
from src.domain.coaching.registry import CoachingRegistry
from src.domain.coaching_types.learning.course_name import CourseSummary
from src.domain.coaching_types.learning.tutor_binding import TutorBinding
from src.domain.language import LanguageCode
from src.domain.project import ProjectArchive, ProjectExecutionSetting
from src.domain.user import PerformanceTier
from src.domain.voice_course import VoiceCourse
from src.services.coaching_types.learning.course_choice_service import CourseChoiceService
from src.services.coaching_types.learning.tutor_binding_service import TutorBindingService
from src.services.project_session_service import ProjectSessionService
from tests.support.coaching_store_kit import SLUG, USER
from tests.support.firestore_eval import EvalDb
from tests.unit.coaching.write_world import item
from tests.unit.coaching_types.learning.lesson_world import LessonWorld
from tests.unit.coaching_types.learning.test_learning_records import REGISTRY

SETTING = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE, thinking_effort="medium")
UK, EN = LanguageCode.UK, LanguageCode.EN


class _Users:
    def __init__(self, pointer=None):
        self.pointer, self.broken = pointer, False

    async def get_user(self, user_id):
        return SimpleNamespace(tutor_project=self.pointer)

    async def bind_tutor_project(self, user_id, slug):
        if self.broken:
            raise RuntimeError("store down")
        previous, self.pointer = self.pointer, slug
        return TutorBinding(bound=True, previous=previous)


async def _service(records, *, pointer=None, others=(), closed=()):
    """`records`: slug -> the course's `CourseSummary`, each an open Learning project of u1 unless in `closed`;
    `others`: (user, slug, type) projects besides."""
    projects = FirestoreProjectStore(EvalDb(), "eval_projects")
    sessions = ProjectSessionService(projects, draw_key=lambda: "amber-falcon-river")
    for user, slug, kind in [*(("u1", slug, "learning") for slug in records), *others]:
        await sessions.create_project(user, slug, kind, SETTING)
    for slug in closed:
        await projects.archive_project("u1", slug, ProjectArchive(
            outcome="stopped", archived_at=datetime(2026, 12, 1, tzinfo=timezone.utc)))

    async def summary_of(user_id, slug):
        found = records.get(slug)
        if isinstance(found, Exception):
            raise found
        return found
    users = _Users(pointer)
    return CourseChoiceService(projects, users, TutorBindingService(users), summary_of), users


async def test_the_open_courses_are_listed_with_their_language_level_and_the_last_called():
    service, _ = await _service(
        {"palabras": CourseSummary("es", level="A2"), "vokabeln": CourseSummary("de"), "alt": CourseSummary("fr")},
        pointer="vokabeln", others=[("u1", "garden-shed", "goal"), ("u2", "parole", "learning")], closed=["alt"])
    assert set(await service.open_courses("u1", UK)) == {
        VoiceCourse("palabras", "Іспанська", "es", "A2", last=False),
        VoiceCourse("vokabeln", "Німецька", "de", None, last=True)}


async def test_a_learning_project_without_a_programme_is_no_course():
    service, _ = await _service({"palabras": CourseSummary("es"), "notes": None})
    assert [c.project for c in await service.open_courses("u1", EN)] == ["palabras"]
    assert await service.open_course("u1", "notes") is None


@pytest.mark.parametrize("summary, name, code", [
    (CourseSummary("other", own_name="toylang"), "Toylang", None),
    (CourseSummary(), "toy-course", None),                              # an intake that has not recorded a language yet
    (CourseSummary("other"), "toy-course", None),
    (CourseSummary("xx"), "XX", "xx"),                                  # a pack whose language has no label yet
], ids=["other", "not-yet", "other-unnamed", "unlabelled"])
async def test_a_course_no_language_label_covers_still_has_a_name(summary, name, code):
    service, _ = await _service({"toy-course": summary})
    [course] = await service.open_courses("u1", UK)
    assert (course.name, course.language) == (name, code)


async def test_two_courses_of_one_language_are_told_apart_by_their_projects():
    service, _ = await _service({"palabras": CourseSummary("es"), "viaje": CourseSummary("es"), "vokabeln": CourseSummary("de")})
    assert {c.project: c.name for c in await service.open_courses("u1", EN)} == {
        "palabras": "Spanish · palabras", "viaje": "Spanish · viaje", "vokabeln": "German"}


@pytest.mark.parametrize("slug", ["alt", "garden-shed", "parole", "nowhere", "../palabras", ""],
                         ids=["closed", "another-type", "another-users", "unknown", "no-slug", "empty"])
async def test_a_call_can_name_only_the_callers_own_open_course(slug):
    service, _ = await _service({"palabras": CourseSummary("es"), "alt": CourseSummary("fr"), "parole": None},
                                others=[("u1", "garden-shed", "goal"), ("u2", "parole", "learning")], closed=["alt"])
    assert await service.open_course("u1", slug) is None
    assert (await service.open_course("u1", "palabras")).slug == "palabras"


async def test_a_store_that_fails_raises_for_the_list_and_for_a_named_course():
    service, _ = await _service({"palabras": RuntimeError("store down")})
    with pytest.raises(RuntimeError):
        await service.open_courses("u1", EN)
    with pytest.raises(RuntimeError):
        await service.open_course("u1", "palabras")


async def test_the_choice_moves_the_voice_binding_and_a_failed_write_does_not_reach_the_call():
    service, users = await _service({"palabras": CourseSummary("es"), "vokabeln": CourseSummary("de")}, pointer="palabras")
    await service.chosen("u1", "vokabeln")
    assert users.pointer == "vokabeln"
    users.broken = True
    await service.chosen("u1", "palabras")
    assert users.pointer == "vokabeln"


async def test_a_kept_calls_course_has_its_name_after_it_closed_and_none_when_the_project_is_gone():
    service, _ = await _service({"alt": CourseSummary("fr")}, closed=["alt"])
    assert await service.name_of("u1", "alt", EN) == "French"
    assert await service.name_of("u1", "nowhere", EN) is None


@pytest.mark.parametrize("summary", [CourseSummary(), CourseSummary("other")], ids=["not-yet", "other-unnamed"])
async def test_a_course_with_no_recorded_language_is_called_by_its_projects_title(summary):
    service, _ = await _service({"toy-course": summary})
    assert await service.name_of("u1", "toy-course", UK) == "toy-course"


async def test_before_learning_is_a_coaching_type_no_course_has_a_summary_and_the_store_is_not_read():
    read = learning_course_summary(CoachingRegistry.build([]), object())        # a store with nothing to read
    assert await read("u1", "palabras") is None


async def test_a_stored_course_says_its_language_and_the_level_it_works_towards(kit_db):
    world = await LessonWorld(kit_db).begin()
    read = learning_course_summary(REGISTRY, world.store)
    assert await read(USER, SLUG) == CourseSummary()
    turn = await world.turn()
    await world.wrote(turn.coaching("start", item("set", attribute="learning:language", fields={"value": "es"})))
    await world.wrote(turn.coaching("goals", item("set", attribute="frame", fields={"value": "A2"})))
    assert await read(USER, SLUG) == CourseSummary(language="es", level="A2")
    assert await read(USER, "no-programme") is None


# ------------------------------------------------------------------- a call that names no course, and the list's `last`

ES, DE = CourseSummary("es"), CourseSummary("de")


@pytest.mark.parametrize("records, pointer, closed, goes, last", [
    ({"palabras": ES, "vokabeln": DE}, None, ["vokabeln"], "palabras", ["palabras"]),
    ({"palabras": ES, "vokabeln": DE}, "vokabeln", ["vokabeln"], "palabras", ["palabras"]),
    ({"palabras": ES}, None, [], "palabras", ["palabras"]),
    ({"palabras": ES, "vokabeln": DE}, None, [], None, []),
    ({"palabras": ES, "vokabeln": DE}, "vokabeln", [], "vokabeln", ["vokabeln"]),
    ({"palabras": ES, "notes": None}, "notes", [], "notes", []),
    ({"notes": None}, None, [], None, []),
], ids=["cleared-one-left", "closed-still-named", "never-bound-one", "two-none-bound", "bound", "bound-outside-the-list",
        "no-course"])
async def test_a_call_that_names_no_course_goes_to_the_bound_project_else_to_the_only_course(records, pointer, closed,
                                                                                            goes, last):
    service, users = await _service(records, pointer=pointer, closed=closed)
    project = await service.course_of_call("u1")
    assert (project.slug if project else None) == goes
    assert [c.project for c in await service.open_courses("u1", EN) if c.last] == last
    assert users.pointer == pointer                                     # the rule moves no binding


async def test_courses_that_cannot_be_read_leave_the_bound_project_its_call_and_an_unbound_call_unbound():
    broken = {"palabras": RuntimeError("store down")}
    bound, _ = await _service(broken, pointer="palabras")
    unbound, _ = await _service(broken)
    assert (await bound.course_of_call("u1")).slug == "palabras"
    assert await unbound.course_of_call("u1") is None
