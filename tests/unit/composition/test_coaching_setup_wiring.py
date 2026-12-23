"""The coaching kernel's composition (`src/composition/coaching_setup.py`; COACHING_PLATFORM_RFC §5.3.3, §5.4.5) with
the toy type registered, over the store kit: a span written through the coaching tool moves the status mirror through
the host's Passport writer (the write service's `on_spans`), and the workspace serves `client/` pages for a registered
type's programme and none while no type is registered. Every value is invented."""
from dataclasses import replace
from types import SimpleNamespace

import pytest

from src.composition.coaching_setup import coaching_kernel, with_client_root
from src.domain.coaching import coaching_tool_texts as texts
from src.domain.coaching.registry import CoachingRegistry
from src.domain.coaching_hooks import ProjectRun, ProjectView
from src.domain.llm import ToolCall
from src.domain.run_project import run_project_scope
from src.domain.turn_identity import TURN_ID_CONTEXT_KEY
from src.domain.workspace import WorkspaceCall
from src.services.workspace_service import WorkspaceService
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER, CoachingStoreKit
from tests.unit.coaching.write_world import REGISTRY, ROOT, Clock, item
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

VIEW = ProjectView(slug=SLUG, project_type=toy.PACKAGE)


@pytest.fixture
async def kit(kit_db):
    kit = CoachingStoreKit(kit_db)
    await kit.store.create_root(USER, SLUG, ROOT)
    return kit


def _run() -> ProjectRun:
    context = {TURN_ID_CONTEXT_KEY: "slack:ev-1", "current_message_parts": [SimpleNamespace(text="Toy answer one.")]}
    return ProjectRun(user_id=USER, owner_present=True, context=context, zone="Europe/Berlin", run_origin="chat",
                      generation=1)


async def test_a_span_written_through_the_tool_moves_the_status_mirror_through_the_passport_writer(kit):
    written = []

    async def passport(user_id: str, slug: str, status: str) -> None:
        written.append((user_id, slug, status))

    kernel = coaching_kernel(REGISTRY, kit.store, {toy.PACKAGE: toy.ToyServices()}, clock=Clock(),
                             passport_writer=passport)
    start = await kernel.hooks.run_start(VIEW, _run())
    assert written == [(USER, SLUG, "active")]                    # the run start's mirror, after the read
    handler = start.handlers[texts.COACHING_TOOL]
    span = {"start": "2027-03-08", "break_kind": "toy:travel", "practice": "none", "contact": "unsaid"}
    result = await handler(ToolCall(name=texts.COACHING_TOOL,
                                    args={"step": "pause", "records": [item("add", attribute="pauses", fields=span)]}))
    assert not result.failed, result.result_str
    assert written == [(USER, SLUG, "active"), (USER, SLUG, "paused")]     # on_spans, right after the commit
    note = await handler(ToolCall(name=texts.COACHING_TOOL, args={
        "step": "pause", "records": [item("note", topic="footing", text="toy note")]}))
    assert not note.failed and len(written) == 2                  # a commit with no span moves nothing


async def _view(service: WorkspaceService, path: str):
    with run_project_scope(SLUG):
        return await service.run(WorkspaceCall(user_id=USER, origin="chat", fire_key=None), "view", {"path": path})


async def test_the_workspace_serves_client_pages_for_a_registered_type_and_none_without_one(kit):
    workspace = WorkspaceService(InMemoryWorkspaceStore())
    served = with_client_root(workspace, REGISTRY, kit.store, {toy.PACKAGE: toy.ToyServices()})
    assert served is not workspace
    listing = await _view(served, "client/")
    assert not listing.failed and "client/now.md" in listing.text and "read-only" in listing.text
    now = await _view(served, "client/now.md")
    assert not now.failed and now.text.strip()
    dark = with_client_root(workspace, CoachingRegistry.build([]), kit.store)
    assert dark is workspace
    assert "client/now.md" not in (await _view(dark, "client/")).text
    assert with_client_root(None, REGISTRY, kit.store) is None


async def test_the_real_pages_are_read_through_the_projects_own_folder_and_a_project_with_no_programme_keeps_its_files(kit):
    files = InMemoryWorkspaceStore()
    served = with_client_root(WorkspaceService(files), REGISTRY, kit.store, {toy.PACKAGE: toy.ToyServices()})
    inside = await _view(served, f"projects/{SLUG}/client/index.md")
    assert not inside.failed and inside.text == (await _view(served, "client/index.md")).text
    files.seed(USER, "projects/toy-shed/client/list.md", "toy shed list")
    with run_project_scope("toy-shed"):
        own = await served.run(WorkspaceCall(user_id=USER, origin="chat", fire_key=None), "view",
                               {"path": "projects/toy-shed/client/list.md"})
    assert "toy shed list" in own.text


def test_without_a_workspace_store_or_the_projects_there_is_no_words_ledger():
    from src.composition.coaching_setup import build_words_ledger
    assert build_words_ledger(None, object()) is None
    assert build_words_ledger(InMemoryWorkspaceStore(), None) is None


def test_the_lesson_is_no_part_of_learnings_tool_until_the_type_is_registered():
    from src.composition.coaching_setup import learning_lessons, learning_run_hooks
    from tests.unit.coaching_types.learning.test_learner_tool import _learning_registries
    from tests.unit.coaching_types.learning.test_learning_records import REGISTRY as WITH_LEARNING
    learning = ProjectView(slug=SLUG, project_type="learning", registries=_learning_registries())
    assert learning_lessons(CoachingRegistry.build([]), object()) is None
    assert learning_lessons(REGISTRY, object()) is None                     # another type's registration
    [before] = learning_run_hooks(object(), None).project_tools(learning)
    [dark] = learning_run_hooks(object(), None, None).project_tools(learning)
    assert before == dark and "lesson" not in dark["parameters"]["properties"]["op"]["enum"]
    sittings = object()
    parts = learning_lessons(WITH_LEARNING, sittings)
    assert parts.sittings is sittings
    [course] = learning_run_hooks(object(), None, parts).project_tools(learning)
    assert "lesson" in course["parameters"]["properties"]["op"]["enum"]
    assert learning_run_hooks(object(), None, parts).project_tools(ProjectView(slug=SLUG, project_type="goal")) == ()


async def test_a_learning_project_with_no_course_keeps_its_spoken_note_and_is_refused_a_lesson():
    from src.composition.coaching_setup import learning_lessons, learning_run_hooks
    from src.domain.coaching_types.learning.learner_record_texts import SPOKEN_TURN_NOTE
    from src.domain.coaching_types.learning.lesson_texts import REASON_NO_COURSE
    from src.domain.project_turn_keys import SPOKEN_TURN_KEY
    from tests.unit.coaching_types.learning.lesson_world import LessonWorld
    from tests.unit.coaching_types.learning.test_learning_records import REGISTRY as WITH_LEARNING
    from tests.support.firestore_eval import EvalDb
    world = LessonWorld(EvalDb)
    await world.begin()
    hooks = learning_run_hooks(world.words, None, learning_lessons(WITH_LEARNING, object()))
    seen = []

    def record(write):
        seen.append(write)
        return "bound"

    start = await hooks.run_start(world.view, ProjectRun(user_id=USER, owner_present=True, record=record,
                                                         context={SPOKEN_TURN_KEY: True}))
    assert start.summary == (SPOKEN_TURN_NOTE,)
    answer = await seen[0](world.host.call(tools={"learner_record"}), SLUG, "learner_record",
                           {"op": "lesson", "action": "open"}, world.today())
    assert answer.failed and REASON_NO_COURSE in answer.text and world.lessons() == []


async def test_a_learning_project_keeps_the_cap_of_new_phrases_until_the_type_is_registered(kit_db):
    """The hooks of a project without the registered type, with no lessons: the fourth phrase of a block that day is refused, as before."""
    from src.composition.coaching_setup import learning_run_hooks
    from tests.unit.coaching_types.learning.lesson_world import LessonWorld
    world = await LessonWorld(kit_db).begin()
    world.hooks = learning_run_hooks(world.words, None, None)
    turn = await world.turn()
    for n in range(1, 4):
        await world.wrote(world.phrase(turn, f"Toy phrase {n}"))
    fourth = await world.phrase(turn, "Toy phrase 4")
    assert fourth.failed and "asked_for_more" in fourth.result_str
    assert not (await world.phrase(turn, "Toy phrase 4", asked_for_more=True)).failed


async def test_a_course_of_another_type_gets_no_lesson_desk_though_its_run_is_bound_to_a_programme():
    from src.composition.coaching_setup import learning_lessons, learning_run_hooks
    from src.domain.coaching_types.learning.lesson_texts import REASON_NO_COURSE
    from src.domain.project_turn_keys import SPOKEN_TURN_KEY
    from tests.unit.coaching_types.learning.lesson_world import LessonWorld
    from tests.unit.coaching_types.learning.test_learning_records import REGISTRY as WITH_LEARNING
    from tests.support.firestore_eval import EvalDb

    class Reached(Exception):
        """The desk asked the kernel something."""

    class Sittings:
        async def standing(self, run, box):
            raise Reached

    world = LessonWorld(EvalDb)
    await world.begin()
    seen = []
    hooks = learning_run_hooks(world.words, None, learning_lessons(WITH_LEARNING, Sittings()))
    for project_type in ("goal", "learning"):
        await hooks.run_start(
            replace(world.view, project_type=project_type),
            ProjectRun(user_id=USER, owner_present=True, record=seen.append, context={SPOKEN_TURN_KEY: True},
                       programme=SimpleNamespace(run=None, write=None)))
    other, course = [await write(world.host.call(tools={"learner_record"}), SLUG, "learner_record",
                                 {"op": "lesson", "action": "open"}, world.today()) for write in seen]
    assert REASON_NO_COURSE in other.text and REASON_NO_COURSE not in course.text
