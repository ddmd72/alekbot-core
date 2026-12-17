"""A project's `files/` folder holds binary files under the rules of binary_files/ (AGENT_WORKSPACE_RFC §6, delta
2026-12-02; design H13 option A)."""
from unittest.mock import AsyncMock

import pytest

from src.domain.run_project import run_project_scope
from src.domain.workspace import WorkspaceCall, is_binary_path
from src.services.workspace_service import WorkspaceService
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

USER = "u1"
PDF = b"%PDF-1.4 \xff\xfe"
FILES = "projects/garden-shed/files"


def _svc(data=PDF):
    conversion = AsyncMock()
    conversion.resolve_bytes = AsyncMock(return_value=data)
    store = InMemoryWorkspaceStore()
    return WorkspaceService(store, conversion), store


def _call():
    return WorkspaceCall(user_id=USER, origin="chat", known={})


@pytest.mark.parametrize("path,expected", [
    ("binary_files/a.pdf", True),
    ("projects/garden-shed/files/a.pdf", True),
    ("projects/garden-shed/files/sub/a.pdf", False),
    ("projects/garden-shed/notes/a.pdf", False),
    ("projects/garden-shed/state.md", False),
    ("projects/garden-shed/log.md", False),
    ("projects/garden-shed/archive/2026-11/1.md", False),
    ("projects/files/a.pdf", False),
    ("references/files/a.pdf", False),
])
def test_the_one_predicate(path, expected):
    assert is_binary_path(path) is expected


async def test_a_binary_copies_into_a_projects_files_folder():
    svc, store = _svc()
    with run_project_scope("garden-shed"):
        r = await svc.run(_call(), "copy", {"source": "plan.pdf", "path": f"{FILES}/plan.pdf"})
    assert not r.failed and store.objects[(USER, f"{FILES}/plan.pdf")][-1][1] == PDF


async def test_a_binary_is_refused_elsewhere_under_the_project_and_the_hint_names_files():
    svc, store = _svc()
    with run_project_scope("garden-shed"):
        r = await svc.run(_call(), "copy", {"source": "plan.pdf", "path": "projects/garden-shed/plan.pdf"})
    assert r.text == ("Tool note: invalid workspace path 'projects/garden-shed/plan.pdf': binary files go only under "
                      "binary_files/ or projects/garden-shed/files/.")
    assert store.versions_of(USER, "projects/garden-shed/plan.pdf") == []


async def test_a_text_file_is_refused_in_a_projects_files_folder():
    svc, store = _svc(b"plain notes")
    with run_project_scope("garden-shed"):
        r = await svc.run(_call(), "copy", {"source": "a.md", "path": f"{FILES}/a.md"})
    assert r.failed and f"{FILES}/ holds binary files only" in r.text
    assert store.versions_of(USER, f"{FILES}/a.md") == []


async def test_create_str_replace_and_insert_are_refused_there():
    svc, store = _svc()
    store.seed(USER, f"{FILES}/plan.pdf", PDF)
    for command, args in [("create", {"content": "x"}), ("str_replace", {"old_str": "x", "new_str": "y"}),
                          ("insert", {"insert_line": -1, "insert_text": "x"})]:
        with run_project_scope("garden-shed"):
            r = await svc.run(_call(), command, {"path": f"{FILES}/a.md", **args})
        assert r.failed and "holds binary files only; use copy" in r.text, command
    assert store.versions_of(USER, f"{FILES}/a.md") == []


async def test_a_binary_renames_within_the_files_folder_and_cannot_leave_it():
    svc, store = _svc()
    store.seed(USER, f"{FILES}/plan.pdf", PDF)
    with run_project_scope("garden-shed"):
        assert not (await svc.run(_call(), "rename", {"path": f"{FILES}/plan.pdf", "new_path": f"{FILES}/plan2.pdf"})).failed
        r = await svc.run(_call(), "rename", {"path": f"{FILES}/plan2.pdf", "new_path": "projects/garden-shed/plan2.pdf"})
    assert r.failed and "stays in" in r.text


async def test_a_text_note_cannot_move_into_the_files_folder():
    svc, store = _svc()
    store.seed(USER, "projects/garden-shed/notes.md", "text")
    with run_project_scope("garden-shed"):
        r = await svc.run(_call(), "rename", {"path": "projects/garden-shed/notes.md", "new_path": f"{FILES}/notes.md"})
    assert r.failed and "may not move into" in r.text


async def test_grep_skips_the_files_folder():
    svc, store = _svc()
    store.seed(USER, f"{FILES}/plan.pdf", b"%PDF needle \xff")
    store.seed(USER, "projects/garden-shed/notes.md", "a needle here")
    r = await svc.run(_call(), "grep", {"pattern": "needle", "path": "projects/"})
    assert "notes.md" in r.text and "plan.pdf" not in r.text


async def test_the_fold_owned_files_stay_refused():
    svc, store = _svc()
    for name in ("state.md", "log.md"):
        r = await svc.run(_call(), "create", {"path": f"projects/garden-shed/{name}", "content": "x"})
        assert r.failed
