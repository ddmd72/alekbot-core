"""The read-only attribute (AGENT_WORKSPACE_RFC D-line "read-only"): a file code keeps is closed to every model
command that would change, move or delete it, and open to the ones that read it. Code's own writes set, keep or
clear the flag through the `read_only` parameter of the background writes."""
import pytest

from src.domain.exceptions import WorkspaceConflict
from src.domain.workspace import WorkspaceCall, WorkspaceDeleteMeta, read_only_note
from src.services.workspace_service import WorkspaceService
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

USER = "u1"
KEPT = "references/money/journal.md"
ORIGIN = "background:money_journal"


def _call(known=None, origin="chat"):
    return WorkspaceCall(user_id=USER, origin=origin, fire_key=None, known=dict(known or {}))


def _world():
    store = InMemoryWorkspaceStore()
    entry = store.seed(USER, KEPT, "line 1\nline 2\n", origin=ORIGIN, read_only=True)
    return WorkspaceService(store), store, entry


def _refused(r):
    assert r.failed and r.text == f"Tool note: {read_only_note(KEPT)}."


class TestModelCommandsOnAReadOnlyFile:
    async def test_create_is_refused_with_or_without_a_view(self):
        svc, store, e = _world()
        _refused(await svc.run(_call(), "create", {"path": KEPT, "content": "x"}))
        _refused(await svc.run(_call({KEPT: e.generation}), "create", {"path": KEPT, "content": "x"}))
        assert store.live_text(USER, KEPT) == "line 1\nline 2\n" and len(store.versions_of(USER, KEPT)) == 1

    async def test_str_replace_and_insert_are_refused(self):
        svc, store, e = _world()
        _refused(await svc.run(_call({KEPT: e.generation}), "str_replace", {"path": KEPT, "old_str": "line 1", "new_str": "x"}))
        _refused(await svc.run(_call(), "insert", {"path": KEPT, "insert_line": -1, "insert_text": "x\n"}))
        assert store.live_text(USER, KEPT) == "line 1\nline 2\n"

    async def test_delete_is_refused(self):
        svc, store, e = _world()
        _refused(await svc.run(_call({KEPT: e.generation}), "delete", {"path": KEPT}))
        assert store.live_text(USER, KEPT) is not None

    async def test_rename_is_refused_from_either_end(self):
        svc, store, _ = _world()
        _refused(await svc.run(_call(), "rename", {"path": KEPT, "new_path": "references/money/moved.md"}))
        store.seed(USER, "scratch/mine.md", "mine")
        _refused(await svc.run(_call(), "rename", {"path": "scratch/mine.md", "new_path": KEPT}))
        assert store.live_text(USER, "scratch/mine.md") == "mine" and store.live_text(USER, KEPT) == "line 1\nline 2\n"

    async def test_copy_onto_it_is_refused(self):
        svc, store, _ = _world()
        store.seed(USER, "scratch/mine.md", "mine")
        _refused(await svc.run(_call(), "copy", {"path": KEPT, "source": "scratch/mine.md"}))
        assert store.live_text(USER, KEPT) == "line 1\nline 2\n"

    async def test_restore_over_it_is_refused(self):
        svc, store, e = _world()
        await store.put(USER, KEPT, b"newer\n", _meta_of(ORIGIN, True), e.generation)
        _refused(await svc.run(_call(), "restore", {"path": KEPT, "generation": e.generation}))

    async def test_restore_of_a_deleted_read_only_version_is_refused(self):
        svc, store, e = _world()
        await store.delete(USER, KEPT, e.generation, WorkspaceDeleteMeta(deleted_by=ORIGIN))
        _refused(await svc.run(_call(), "restore", {"path": KEPT, "generation": e.generation}))
        assert store.live_text(USER, KEPT) is None


class TestWhatStaysOpen:
    async def test_view_and_grep_read_it_and_show_the_mark(self):
        svc, _, _ = _world()
        view = await svc.run(_call(), "view", {"path": KEPT})
        assert not view.failed and "· read-only ·" in view.text and "line 2" in view.text
        listing = await svc.run(_call(), "view", {"path": "references/money/"})
        assert f"journal.md" in listing.text and listing.text.splitlines()[-1].endswith(" · read-only")
        assert not (await svc.run(_call(), "grep", {"pattern": "line 2", "path": KEPT})).failed

    async def test_copy_from_it_is_allowed_and_the_copy_is_an_ordinary_file(self):
        svc, store, _ = _world()
        r = await svc.run(_call(), "copy", {"path": "scratch/copy.md", "source": KEPT})
        assert not r.failed and store.live_text(USER, "scratch/copy.md") == "line 1\nline 2\n"
        assert store.versions_of(USER, "scratch/copy.md")[-1].read_only is False
        edit = await svc.run(_call({"scratch/copy.md": r.generations["scratch/copy.md"]}), "str_replace",
                             {"path": "scratch/copy.md", "old_str": "line 1", "new_str": "mine"})
        assert not edit.failed

    async def test_an_ordinary_file_is_still_changed(self):
        svc, store, _ = _world()
        r = await svc.run(_call(), "create", {"path": "scratch/new.md", "content": "x"})
        assert not r.failed and store.live_text(USER, "scratch/new.md") == "x"


class TestAFlagTurnedOnMidRetry:
    async def test_str_replace_honours_a_mark_set_between_the_guard_and_the_write(self):
        store = InMemoryWorkspaceStore()
        p = "scratch/a.md"
        e = store.seed(USER, p, "one")
        svc = WorkspaceService(store)
        store.before_put.append(lambda: store.seed(USER, p, "one", origin=ORIGIN, read_only=True))
        r = await svc.run(_call({p: e.generation}), "str_replace", {"path": p, "old_str": "one", "new_str": "two"})
        assert r.failed and r.text == f"Tool note: {read_only_note(p)}."
        assert store.live_text(USER, p) == "one"

    async def test_insert_honours_a_mark_set_between_the_guard_and_the_write(self):
        store = InMemoryWorkspaceStore()
        p = "scratch/a.md"
        store.seed(USER, p, "one\n")
        svc = WorkspaceService(store)
        store.before_put.append(lambda: store.seed(USER, p, "one\n", origin=ORIGIN, read_only=True))
        r = await svc.run(_call(), "insert", {"path": p, "insert_line": -1, "insert_text": "two\n"})
        assert r.failed and r.text == f"Tool note: {read_only_note(p)}."
        assert store.live_text(USER, p) == "one\n"


def _meta_of(origin, read_only):
    from src.domain.workspace import WorkspaceWriteMeta
    return WorkspaceWriteMeta(origin=origin, read_only=read_only)


class TestCodeWrites:
    async def test_a_new_file_is_ordinary_and_write_background_can_mark_it(self):
        svc, store, _ = _world()
        await svc.write_background(USER, "references/plain.md", "a", origin=ORIGIN)
        await svc.write_background(USER, "references/marked.md", "a", origin=ORIGIN, read_only=True)
        assert store.versions_of(USER, "references/plain.md")[-1].read_only is False
        assert store.versions_of(USER, "references/marked.md")[-1].read_only is True

    async def test_an_append_keeps_the_flag_when_none_and_sets_or_clears_it_when_given(self):
        svc, store, _ = _world()
        kw = dict(origin=ORIGIN)
        await svc.append_background(USER, KEPT, "line 3\n", fold_id="f1", **kw)
        assert store.versions_of(USER, KEPT)[-1].read_only is True
        assert store.live_text(USER, KEPT) == "line 1\nline 2\nline 3\n"
        await svc.append_background(USER, KEPT, "line 4\n", fold_id="f2", read_only=False, **kw)
        assert store.versions_of(USER, KEPT)[-1].read_only is False
        await svc.append_background(USER, KEPT, "line 5\n", fold_id="f3", **kw)
        assert store.versions_of(USER, KEPT)[-1].read_only is False
        await svc.append_background(USER, KEPT, "line 6\n", fold_id="f4", read_only=True, **kw)
        assert store.versions_of(USER, KEPT)[-1].read_only is True

    async def test_replace_keeps_sets_and_a_new_file_is_marked_on_request(self):
        svc, store, _ = _world()
        await svc.replace_background(USER, KEPT, "rebuilt\n", origin=ORIGIN, fold_id="f1")
        assert store.versions_of(USER, KEPT)[-1].read_only is True
        e = await svc.replace_background(USER, "references/new.md", "x", origin=ORIGIN, fold_id="f1", read_only=True)
        assert e.read_only is True

    async def test_a_squatted_path_is_marked_by_the_first_code_write_with_true(self):
        svc, store, _ = _world()
        store.seed(USER, "references/squat.md", "the bot's own text", origin="chat")
        r = await svc.run(_call(), "view", {"path": "references/squat.md"})
        assert "read-only" not in r.text
        await svc.append_background(USER, "references/squat.md", "\ncode line\n", origin=ORIGIN, fold_id="f1",
                                    read_only=True)
        _refused_path = await svc.run(_call(), "insert", {"path": "references/squat.md", "insert_line": -1,
                                                          "insert_text": "x"})
        assert _refused_path.failed and "is read-only" in _refused_path.text
