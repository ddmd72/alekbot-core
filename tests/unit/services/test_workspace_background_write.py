"""WorkspaceService.write_background — a file stored by code without a model turn (the external task delivery): created
once, never overwritten; a retry of the same write (same origin) is told from a file of another origin; a concurrent
writer is looked at again; an oversize text is refused. The result file is an ordinary workspace file (no mark)."""
import pytest

from src.domain.exceptions import WorkspaceConflict, WorkspaceRefused
from src.domain.workspace import MAX_FILE_BYTES, MAX_TEXT_FILE_BYTES, BackgroundWrite, WorkspaceWriteMeta
from src.services.workspace_service import WorkspaceService
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

USER = "usr-1"
P = "references/external_tasks/2026-11-23-a1b2c3d4.md"
ORIGIN = "background:external_task:a1"


class _RacingStore(InMemoryWorkspaceStore):
    """The first `puts` raise a conflict after another writer took the path."""

    def __init__(self, conflicts: int, rival_origin: str) -> None:
        super().__init__()
        self.conflicts, self.rival_origin = conflicts, rival_origin

    async def put(self, user_id, path, data, meta, if_generation_match):
        if self.conflicts:
            self.conflicts -= 1
            self.seed(user_id, path, "rival", origin=self.rival_origin)
            raise WorkspaceConflict(path)
        return await super().put(user_id, path, data, meta, if_generation_match)


async def test_the_file_is_written_once_and_a_retry_is_told_from_a_stranger():
    store = InMemoryWorkspaceStore()
    svc = WorkspaceService(store)
    assert await svc.write_background(USER, P, "result", origin=ORIGIN) is BackgroundWrite.WRITTEN
    [entry] = store.versions_of(USER, P)
    assert entry.origin == ORIGIN and store.live_text(USER, P) == "result"
    assert await svc.write_background(USER, P, "other", origin=ORIGIN) is BackgroundWrite.REUSED
    assert await svc.write_background(USER, P, "other", origin="background:external_task:zz") is BackgroundWrite.TAKEN
    assert store.live_text(USER, P) == "result" and len(store.versions_of(USER, P)) == 1


async def test_a_file_of_the_owner_on_the_path_is_left_alone():
    store = InMemoryWorkspaceStore()
    store.seed(USER, P, "mine")
    assert await WorkspaceService(store).write_background(USER, P, "x", origin=ORIGIN) is BackgroundWrite.TAKEN
    assert store.live_text(USER, P) == "mine"


async def test_an_oversize_text_is_refused_and_nothing_is_written():
    store = InMemoryWorkspaceStore()
    with pytest.raises(WorkspaceRefused):
        await WorkspaceService(store).write_background(USER, P, "x" * (MAX_FILE_BYTES + 1), origin=ORIGIN)
    assert await store.list(USER, "") == []


async def test_a_concurrent_writer_of_the_same_write_is_reused_and_a_stranger_is_taken():
    same = WorkspaceService(_RacingStore(1, ORIGIN))
    assert await same.write_background(USER, P, "x", origin=ORIGIN) is BackgroundWrite.REUSED
    other = WorkspaceService(_RacingStore(1, "chat"))
    assert await other.write_background(USER, P, "x", origin=ORIGIN) is BackgroundWrite.TAKEN


async def test_two_conflicts_without_a_live_file_end_as_taken():
    class _Ghost(_RacingStore):
        async def put(self, user_id, path, data, meta, if_generation_match):
            self.conflicts -= 1
            raise WorkspaceConflict(path)

    assert await WorkspaceService(_Ghost(2, "chat")).write_background(USER, P, "x", origin=ORIGIN) \
        is BackgroundWrite.TAKEN


# -- replace_background / append_background (the project fold's writes) ------------------------------------------------

F = "projects/demo-project/state.md"
FOLD1, FOLD2 = "demo-project:1", "demo-project:2"


async def test_replace_creates_then_overwrites_and_stamps_the_fold_id():
    store = InMemoryWorkspaceStore()
    svc = WorkspaceService(store)
    first = await svc.replace_background(USER, F, "Topic alpha", origin=ORIGIN, fold_id=FOLD1)
    assert first.fire == FOLD1 and store.live_text(USER, F) == "Topic alpha"
    second = await svc.replace_background(USER, F, "the venue changed", origin=ORIGIN, fold_id=FOLD2)
    assert second.fire == FOLD2 and store.live_text(USER, F) == "the venue changed"
    assert len(store.versions_of(USER, F)) == 2


async def test_replace_with_the_same_fold_id_is_a_no_op():
    store = InMemoryWorkspaceStore()
    svc = WorkspaceService(store)
    first = await svc.replace_background(USER, F, "Topic alpha", origin=ORIGIN, fold_id=FOLD1)
    again = await svc.replace_background(USER, F, "different", origin=ORIGIN, fold_id=FOLD1)
    assert again.generation == first.generation and store.live_text(USER, F) == "Topic alpha"
    assert len(store.versions_of(USER, F)) == 1


async def test_append_creates_then_appends_and_a_retry_does_not_double_it():
    store = InMemoryWorkspaceStore()
    svc = WorkspaceService(store)
    await svc.append_background(USER, F, "one\n", origin=ORIGIN, fold_id=FOLD1)
    await svc.append_background(USER, F, "one\n", origin=ORIGIN, fold_id=FOLD1)       # the retry
    assert store.live_text(USER, F) == "one\n"
    await svc.append_background(USER, F, "two\n", origin=ORIGIN, fold_id=FOLD2)
    assert store.live_text(USER, F) == "one\ntwo\n"
    assert store.versions_of(USER, F)[-1].fire == FOLD2


async def test_a_stale_expected_generation_is_refused_and_nothing_is_written():
    store = InMemoryWorkspaceStore()
    svc = WorkspaceService(store)
    entry = await svc.replace_background(USER, F, "Topic alpha", origin=ORIGIN, fold_id=FOLD1)
    for call in (svc.replace_background, svc.append_background):
        with pytest.raises(WorkspaceConflict):
            await call(USER, F, "x", origin=ORIGIN, fold_id=FOLD2, expected_generation=entry.generation - 1)
        with pytest.raises(WorkspaceConflict):
            await call(USER, "projects/demo-project/new.md", "x", origin=ORIGIN, fold_id=FOLD2, expected_generation=7)
    assert store.live_text(USER, F) == "Topic alpha" and len(store.versions_of(USER, F)) == 1


async def test_the_expected_generation_that_matches_lets_the_write_through():
    store = InMemoryWorkspaceStore()
    svc = WorkspaceService(store)
    entry = await svc.replace_background(USER, F, "a", origin=ORIGIN, fold_id=FOLD1, expected_generation=0)
    await svc.append_background(USER, F, "b", origin=ORIGIN, fold_id=FOLD2, expected_generation=entry.generation)
    assert store.live_text(USER, F) == "ab"


async def test_a_concurrent_writer_between_read_and_put_is_a_conflict_not_an_overwrite():
    store = InMemoryWorkspaceStore()
    store.seed(USER, F, "base")
    store.before_put.append(lambda: store.seed(USER, F, "rival"))
    with pytest.raises(WorkspaceConflict):
        await WorkspaceService(store).append_background(USER, F, "+", origin=ORIGIN, fold_id=FOLD1)
    assert store.live_text(USER, F) == "rival"


async def test_caps_still_hold_for_replace_and_append(monkeypatch):
    import src.services.workspace_service as ws
    store = InMemoryWorkspaceStore()
    svc = WorkspaceService(store)
    with pytest.raises(WorkspaceRefused):                                     # text file over the text cap
        await svc.replace_background(USER, F, "x" * (MAX_TEXT_FILE_BYTES + 1), origin=ORIGIN, fold_id=FOLD1)
    monkeypatch.setattr(ws, "check_caps", lambda live, n: (_ for _ in ()).throw(WorkspaceRefused("full", reason="caps")))
    with pytest.raises(WorkspaceRefused):                                     # a new file past the file/byte cap
        await svc.append_background(USER, F, "x", origin=ORIGIN, fold_id=FOLD1)
    monkeypatch.undo()
    await svc.replace_background(USER, F, "x" * 10, origin=ORIGIN, fold_id=FOLD1)
    monkeypatch.setattr(ws, "check_replace_caps", lambda live, o, n: (_ for _ in ()).throw(WorkspaceRefused("full", reason="caps")))
    with pytest.raises(WorkspaceRefused):                                     # an overwrite past the byte cap
        await svc.replace_background(USER, F, "y", origin=ORIGIN, fold_id=FOLD2)
    assert store.live_text(USER, F) == "x" * 10
