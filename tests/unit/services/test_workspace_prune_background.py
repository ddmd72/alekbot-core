"""WorkspaceService.prune_background (AGENT_WORKSPACE_RFC D-line "secretary records"): code that keeps its own records
for a set time deletes, in one folder, the live files it wrote itself before a cutoff; a file of another origin, a newer
file and a file written again meanwhile stay; a deleted record stays in history; a path that is not a folder is refused.
`live_paths` lists a folder's live files, for a name chosen before writing.

The store's clock stamps the n-th write at 2026-10-20 06:00 + n minutes."""
from datetime import datetime, timezone

import pytest

from src.domain.exceptions import WorkspaceRefused
from src.services.workspace_service import WorkspaceService
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

USER = "u1"
FOLDER = "references/inbox/money_transaction/"
ORIGIN = "background:inbox_secretary"
CUTOFF = datetime(2026, 10, 20, 6, 3, 30, tzinfo=timezone.utc)      # after the third write, before the fourth


def _world():
    store = InMemoryWorkspaceStore()
    old = store.seed(USER, FOLDER + "2026-08-01-0700.md", "old", origin=ORIGIN, read_only=True)      # 06:01
    mine = store.seed(USER, FOLDER + "notes.md", "the bot's own", origin="chat")                       # 06:02
    elsewhere = store.seed(USER, "references/2026-08-01-0700.md", "elsewhere", origin=ORIGIN)          # 06:03
    fresh = store.seed(USER, FOLDER + "2026-10-20-0700.md", "fresh", origin=ORIGIN, read_only=True)  # 06:04
    return WorkspaceService(store), store, (old, mine, elsewhere, fresh)


async def test_only_the_origins_files_in_the_folder_older_than_the_cutoff_are_deleted_and_kept_in_history():
    svc, store, (old, mine, elsewhere, fresh) = _world()
    assert await svc.prune_background(USER, FOLDER, origin=ORIGIN, older_than=CUTOFF) == 1
    assert store.live_text(USER, old.path) is None
    assert [store.live_text(USER, e.path) for e in (mine, elsewhere, fresh)] == ["the bot's own", "elsewhere", "fresh"]
    [deleted] = store.versions_of(USER, old.path)
    assert deleted.deleted_by == ORIGIN


async def test_a_file_written_again_after_the_listing_stays():
    svc, store, (old, *_) = _world()
    listing = store.list

    async def written_meanwhile(user_id, folder):
        entries = await listing(user_id, folder)
        store.seed(USER, old.path, "written again", origin=ORIGIN)
        return entries

    store.list = written_meanwhile          # type: ignore[method-assign]
    assert await svc.prune_background(USER, FOLDER, origin=ORIGIN, older_than=CUTOFF) == 0
    assert store.live_text(USER, old.path) == "written again"


async def test_a_path_that_is_not_a_folder_is_refused():
    svc, _, _ = _world()
    with pytest.raises(WorkspaceRefused):
        await svc.prune_background(USER, FOLDER + "notes.md", origin=ORIGIN, older_than=CUTOFF)


async def test_live_paths_lists_the_folders_live_files_and_refuses_a_file_path():
    svc, store, (old, mine, elsewhere, fresh) = _world()
    store.seed(USER, FOLDER + "gone.md", "x", origin=ORIGIN)
    await svc.prune_background(USER, FOLDER, origin=ORIGIN, older_than=CUTOFF)      # deletes the oldest batch
    assert await svc.live_paths(USER, FOLDER) == {mine.path, fresh.path, FOLDER + "gone.md"}
    with pytest.raises(WorkspaceRefused):
        await svc.live_paths(USER, FOLDER + "notes.md")
