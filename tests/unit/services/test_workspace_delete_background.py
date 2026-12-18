"""WorkspaceService.delete_background (decisions/lesson_calls_in_owner_inbox.md): code takes back a file it wrote itself
(a lesson call kept in its project for a post that then failed). Only its own origin's live file at that exact path is
deleted, conditionally on the generation listed; a file of another origin, a missing one and one written again
meanwhile stay; the deleted version stays in history."""
from src.services.workspace_service import WorkspaceService
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

USER = "u1"
PATH = "projects/vokabeln/calls/call-2026-12-09-0950-ab12.md"
ORIGIN = "background:tutor_call"


def _world():
    store = InMemoryWorkspaceStore()
    mine = store.seed(USER, PATH, "the call", origin=ORIGIN)
    store.seed(USER, PATH + ".bak", "a neighbour", origin=ORIGIN)
    return WorkspaceService(store), store, mine


async def test_its_own_file_is_deleted_and_kept_in_history_and_a_neighbour_stays():
    svc, store, mine = _world()
    assert await svc.delete_background(USER, PATH, origin=ORIGIN) is True
    assert store.live_text(USER, PATH) is None and store.live_text(USER, PATH + ".bak") == "a neighbour"
    [deleted] = store.versions_of(USER, mine.path)
    assert deleted.deleted_by == ORIGIN


async def test_a_file_of_another_origin_or_no_file_is_not_touched():
    svc, store, _ = _world()
    store.seed(USER, "projects/vokabeln/notes.md", "the owner's", origin="chat")
    assert await svc.delete_background(USER, "projects/vokabeln/notes.md", origin=ORIGIN) is False
    assert await svc.delete_background(USER, "projects/vokabeln/calls/none.md", origin=ORIGIN) is False
    assert store.live_text(USER, "projects/vokabeln/notes.md") == "the owner's"


async def test_another_users_file_at_the_same_path_is_not_touched():
    svc, store, _ = _world()
    assert await svc.delete_background("u2", PATH, origin=ORIGIN) is False
    assert store.live_text(USER, PATH) == "the call"


async def test_a_file_written_again_after_the_listing_stays():
    svc, store, _ = _world()
    listing = store.list

    async def written_meanwhile(user_id, prefix, include_versions=False):
        entries = await listing(user_id, prefix, include_versions)
        store.seed(USER, PATH, "written again", origin=ORIGIN)
        return entries

    store.list = written_meanwhile          # type: ignore[method-assign]
    assert await svc.delete_background(USER, PATH, origin=ORIGIN) is False
    assert store.live_text(USER, PATH) == "written again"
