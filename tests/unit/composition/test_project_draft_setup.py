"""`_inbox_handover` (composition/project_draft_setup.py): None without an inbox; with one, the handover's copy is wired
to the real `WorkspaceService` over the in-memory store."""
from types import SimpleNamespace

from src.composition.project_draft_setup import _inbox_handover
from src.domain.workspace import BackgroundWrite
from src.services.workspace_service import WorkspaceService
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore


def test_without_an_inbox_there_is_no_handover():
    store = InMemoryWorkspaceStore()
    assert _inbox_handover(SimpleNamespace(inbox=None), WorkspaceService(store)) is None


async def test_the_handover_copy_lands_in_the_project_folder_with_its_origin():
    store = InMemoryWorkspaceStore()
    store.seed("u1", "cases/a.md", "coimbra-weekend notes")
    inbox = object()
    handover = _inbox_handover(SimpleNamespace(inbox=inbox), WorkspaceService(store))

    assert handover is not None
    assert handover.port is inbox
    outcome = await handover.keep_copy("u1", "cases/a.md", "projects/garden-shed/inbox/x-a.md",
                                       "background:inbox-handover:i1")

    assert outcome is BackgroundWrite.WRITTEN
    assert store.live_text("u1", "projects/garden-shed/inbox/x-a.md") == "coimbra-weekend notes"
    assert store.versions_of("u1", "projects/garden-shed/inbox/x-a.md")[-1].origin == "background:inbox-handover:i1"
