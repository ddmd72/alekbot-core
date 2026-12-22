"""The coaching kernel's composition (`src/composition/coaching_setup.py`; COACHING_PLATFORM_RFC §5.3.3, §5.4.5) with
the toy type registered, over the store kit: a span written through the coaching tool moves the status mirror through
the host's Passport writer (the write service's `on_spans`), and the workspace serves `client/` pages for a registered
type's programme and none while no type is registered. Every value is invented."""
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


def test_without_a_workspace_store_or_the_projects_there_is_no_words_ledger():
    from src.composition.coaching_setup import build_words_ledger
    assert build_words_ledger(None, object()) is None
    assert build_words_ledger(InMemoryWorkspaceStore(), None) is None
