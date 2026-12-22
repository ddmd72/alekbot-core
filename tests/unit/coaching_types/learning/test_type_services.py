"""Learning's half of the kernel (`services/coaching_types/learning/type_services.py`): it fits the descriptor, and the
stage reaches the project's mode when a unit plan comes into force, once however often it is replayed. Over the real
stores, the kernel's after-write dispatch and an in-memory workspace. Every value is invented."""
from datetime import timedelta

import pytest

from src.adapters.firestore_coaching_store import FirestoreCoachingStore
from src.adapters.firestore_project_store import FirestoreProjectStore
from src.composition.coaching_setup import ServicesDeps, learning_services
from src.domain.coaching.api import ProgrammeRef
from src.domain.coaching.projection import DocName
from src.domain.coaching.records import ProgrammeRoot
from src.domain.coaching.store_calls import CommitNames, CommitWrites
from src.domain.coaching.store_schema import StoreSchema
from src.domain.coaching.validation import services_problems
from src.domain.project import Project, ProjectExecutionSetting
from src.domain.project_mode import ProjectModeEntry
from src.domain.user import PerformanceTier
from src.services.coaching.after_write import AfterWriteDispatch
from src.services.coaching.mode_mirror import ModeMirror
from src.services.project_registry_guard import ProjectRegistryGuard
from tests.support.coaching_store_kit import CLIENT_DAYS, PROJECTS, SLUG, USER, at, value
from tests.support.learning_kit import DAY, PACKAGES, facts, word, words_file
from tests.support.shipped_coaching_types import shipped_descriptors
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

LEARNING = next(d for d in shipped_descriptors() if d.package == "learning")
START = DAY - timedelta(days=30)


class Course:
    def __init__(self, db) -> None:
        self.projects = FirestoreProjectStore(db, PROJECTS)
        self.store = FirestoreCoachingStore(db, PROJECTS, CLIENT_DAYS, StoreSchema.of([LEARNING]))
        self.files = InMemoryWorkspaceStore()
        self.services = learning_services(ServicesDeps(
            self.projects, self.files, ProjectRegistryGuard(self.projects, PACKAGES),
            ModeMirror(self.projects, self.store).mirror))
        self.dispatch = AfterWriteDispatch({"learning": self.services})

    async def open(self) -> None:
        await self.projects.create_project(Project(
            user_id=USER, slug=SLUG, template="learning", created_at=at(START), provenance_key="toy-key-one",
            execution=ProjectExecutionSetting(provider="claude", tier=PerformanceTier.BALANCED)))
        await self.projects.append_mode(USER, SLUG, ProjectModeEntry(mode="learning-words", since=at(START), generation=0),
                                        expected_current=None)
        await self.store.create_root(USER, SLUG, ProgrammeRoot(package="learning", form_version=1, created_at=at(START),
                                                              start_on=START))

    async def write(self, *records) -> None:
        """One commit, told to the type as the write service tells it."""
        names = CommitNames(docs=tuple({DocName(r.attribute): None for r in records}))
        await self.store.commit(USER, SLUG, names, lambda reads: CommitWrites(records=records))
        await self.dispatch.dispatch("learning", ProgrammeRef(USER, SLUG), records)

    async def modes(self):
        return [e.mode for e in (await self.projects.get_project(USER, SLUG)).modes]


@pytest.fixture
async def course(kit_db):
    c = Course(kit_db())
    await c.open()
    return c


def _unit_plan(n, attempt=1, on=DAY):
    return (value(f"val-1{n}", "unit_plan", {"plan": f"plan-{n}", "version": n}, on, n, by="unit_plan"),
            value(f"val-2{n}", "unit", {"id": "u1", "attempt": attempt}, on, n, by="unit_plan"))


async def test_the_services_fit_the_descriptor(course):
    assert services_problems(LEARNING, course.services) == ()
    assert course.services.after_write_kinds == ("unit_plan",)      # each kind more is a mirror's reads after its write


async def test_the_stage_becomes_the_projects_mode_when_a_unit_plan_comes_into_force_and_once(course):
    await course.write(value("val-1", "learning:stage", {"value": "learning-sentences"}, DAY, 0, by="learning:level_change"))
    assert await course.modes() == ["learning-words"]                              # no unit yet: nothing is in force
    await course.write(*_unit_plan(1))
    for _ in range(2):
        await course.dispatch.replay(course.store, USER, SLUG, "learning")
    assert await course.modes() == ["learning-words", "learning-sentences"]


async def test_without_a_mode_mirror_or_working_files_the_course_still_has_its_facts(course):
    bare = learning_services(ServicesDeps(course.projects, None, ProjectRegistryGuard(course.projects, PACKAGES)))
    await bare.after_write(ProgrammeRef(USER, SLUG), ("unit_plan",), _unit_plan(1)[:1])
    got = await bare.facts(ProgrammeRef(USER, SLUG), facts(), DAY)
    assert got.typed["words_due"] == 0 and await course.modes() == ["learning-words"]


async def test_the_facts_and_the_rows_are_of_the_projects_own_words_file(course):
    course.files.seed(USER, f"projects/{SLUG}/words.md", words_file(word("W1"), word("W2")))
    programme = ProgrammeRef(USER, SLUG)
    assert (await course.services.facts(programme, facts(), DAY)).typed["words_due"] == 2
    assert [r["id"] for r in await course.services.ledger(programme, "words", 1)] == ["W1"]
