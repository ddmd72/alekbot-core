"""The read-only `client/` root of the workspace service (COACHING_PLATFORM_RFC §5.3.3): served from the root's pages
for the run's own project alone. `view` of a page shows it, of a folder its listing, `grep` searches the pages a path
names, `history client/<page>` asks the pages; every other command is refused, and so is any `client/` path in a run
of no project. A service without the root answers a `client/` path as any workspace path. Over a page set of its own
with invented "toy …" text."""
from typing import Tuple

import pytest

from src.domain.coaching_hooks import CLIENT_ROOT, ClientPages, ReadRoot
from src.domain.exceptions import WorkspaceRefused
from src.domain.run_project import run_project_scope
from src.domain.workspace import WorkspaceCall
from src.services.workspace_service import WorkspaceService
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

USER, ROOM = "usr-1", "toy-room"
PAGES = {"index.md": "index line\n", "now.md": "toy summary line\ntoy second line\n",
         "evidence/2027-03.md": "ev-1 evidence toy:drill · toy answer\n"}


class _Pages:
    """A programme's pages for (USER, ROOM) only, recording what each call asked."""

    def __init__(self) -> None:
        self.asked: list = []

    def _check(self, user_id: str, slug: str) -> None:
        if (user_id, slug) != (USER, ROOM):
            raise WorkspaceRefused("no programme here", reason="not_found")

    async def read(self, user_id: str, slug: str, path: str) -> str:
        self._check(user_id, slug)
        self.asked.append(("read", slug, path))
        if path not in PAGES:
            raise WorkspaceRefused(f"client/{path} is no page", reason="not_found")
        return PAGES[path]

    async def texts(self, user_id: str, slug: str, path: str) -> Tuple[Tuple[str, str], ...]:
        names = await self.listing(user_id, slug, path) if path == "" or path.endswith("/") else (path,)
        return tuple([(name, await self.read(user_id, slug, name)) for name in names if not name.endswith("/")])

    async def listing(self, user_id: str, slug: str, folder: str) -> Tuple[str, ...]:
        self._check(user_id, slug)
        return tuple(p for p in PAGES if p.startswith(folder) and "/" not in p[len(folder):])

    async def history(self, user_id: str, slug: str, path: str, pattern: str) -> str:
        self._check(user_id, slug)
        self.asked.append(("history", slug, path, pattern))
        return f"history of {path} for {pattern}\n"


def _service() -> Tuple[WorkspaceService, _Pages]:
    pages = _Pages()
    root = ReadRoot(CLIENT_ROOT, pages=ClientPages(
        read=pages.read, texts=pages.texts, listing=pages.listing, history=pages.history))
    return WorkspaceService(InMemoryWorkspaceStore()).with_root(root), pages


async def _run(service: WorkspaceService, command: str, room=ROOM, **args: object):
    with run_project_scope(room):
        return await service.run(WorkspaceCall(user_id=USER, origin="chat", fire_key=None), command, dict(args))


async def test_a_page_is_shown_for_the_runs_project():
    service, pages = _service()
    result = await _run(service, "view", path="client/now.md")
    assert "toy summary line" in result.text and not result.failed
    assert pages.asked == [("read", ROOM, "now.md")]


@pytest.mark.parametrize("path", ["client", "client/"])
async def test_the_root_lists_its_pages(path):
    result = await _run(_service()[0], "view", path=path)
    assert "client/index.md" in result.text and "client/now.md" in result.text and "read-only" in result.text


async def test_grep_searches_the_named_pages_and_history_asks_the_pages():
    service, pages = _service()
    found = await _run(service, "grep", path="client/evidence/", pattern="toy:drill")
    assert "client/evidence/2027-03.md" in found.text and "ev-1" in found.text
    history = await _run(service, "history", path="client/about.md", pattern="toy")
    assert history.text == "history of about.md for toy\n" and pages.asked[-1] == ("history", ROOM, "about.md", "toy")


@pytest.mark.parametrize("command,args", [
    ("create", {"path": "client/new.md", "file_text": "x"}),
    ("str_replace", {"path": "client/now.md", "old_str": "toy", "new_str": "y"}),
    ("delete", {"path": "client/now.md"}),
    ("move", {"path": "notes/a.md", "new_path": "client/a.md"}),
])
async def test_every_other_command_is_refused_as_read_only(command, args):
    result = await _run(_service()[0], command, **args)
    assert result.failed and "nothing changes it" in result.text


@pytest.mark.parametrize("prefix", ["projects/toy-room/", "/projects/toy-room/", "workspace:projects/toy-room/", "workspace:"])
async def test_the_pages_are_found_inside_the_runs_own_folder_and_the_answer_shows_where_they_are(prefix):
    for command, args in (("view", {"path": "client/now.md"}), ("view", {"path": "client/"}), ("view", {"path": "client"}),
                          ("grep", {"path": "client/evidence/", "pattern": "toy:drill"}),
                          ("history", {"path": "client/about.md", "pattern": "toy"})):
        true = await _run(_service()[0], command, **args)
        meant = await _run(_service()[0], command, **{**args, "path": prefix + args["path"]})
        assert meant.text == true.text and not meant.failed
        assert "projects/" not in meant.text


@pytest.mark.parametrize("command,args", [
    ("create", {"path": "projects/toy-room/client/new.md", "content": "x"}),
    ("str_replace", {"path": "projects/toy-room/client/now.md", "old_str": "toy", "new_str": "y"}),
    ("rename", {"path": "projects/toy-room/a.md", "new_path": "projects/toy-room/client/a.md"}),
    ("rename", {"path": "projects/toy-room/client/now.md", "new_path": "projects/toy-room/now.md"}),
    ("insert", {"path": "workspace:projects/toy-room/client/now.md", "insert_line": "end", "insert_text": "x"}),
    ("delete", {"path": "/projects/toy-room/client/now.md"}),
    ("restore", {"path": "projects/toy-room/client/now.md", "generation": "1"}),
    ("copy", {"path": "projects/toy-room/client/Toy Plan (1).md", "source": "projects/toy-room/a.md"}),
    ("create", {"path": "projects/toy-room/client", "content": "x"}),
])
async def test_a_write_to_the_pages_inside_the_runs_own_folder_is_refused_as_read_only(command, args):
    service, _ = _service()
    result = await _run(service, command, **args)
    assert result.failed and "client/" in result.text and "nothing changes it" in result.text
    assert await service._store.list(USER, "projects/") == []


async def test_a_live_file_at_that_very_path_is_the_file_for_every_command_and_the_page_beside_it_a_page():
    service, pages = _service()
    path = "projects/toy-room/client/now.md"                    # a page has this name too: the file is what stands there
    service._store.seed(USER, path, "toy file line\n")
    for prefix in ("", "workspace:"):
        shown = await _run(service, "view", path=prefix + path)
        assert "toy file line" in shown.text and f"[workspace:{path}" in shown.text and pages.asked == []
    assert not (await _run(service, "str_replace", path=path, old_str="file line", new_str="new line")).failed
    assert "toy new line" in (await _run(service, "grep", path=path, pattern="toy")).text
    assert "toy summary line" in (await _run(service, "view", path="client/now.md")).text
    beside = await _run(service, "view", path="projects/toy-room/client/index.md")
    assert "index line" in beside.text and "projects/" not in beside.text


async def test_a_live_file_there_is_moved_out_or_deleted_and_the_path_is_the_pages_again():
    service, _ = _service()
    for name in ("old.md", "now.md"):
        service._store.seed(USER, f"projects/toy-room/client/{name}", "toy file line\n")
    moved = await _run(service, "rename", path="projects/toy-room/client/old.md", new_path="projects/toy-room/old.md")
    assert not moved.failed, moved.text
    deleted = await _run(service, "delete", path="projects/toy-room/client/now.md")
    assert not deleted.failed, deleted.text
    assert [e.path for e in await service._store.list(USER, "projects/")] == ["projects/toy-room/old.md"]
    assert "toy summary line" in (await _run(service, "view", path="projects/toy-room/client/now.md")).text
    back = await _run(service, "rename", path="projects/toy-room/old.md", new_path="projects/toy-room/client/old.md")
    assert back.failed and "nothing changes it" in back.text


async def test_only_a_path_of_that_form_costs_the_look_for_a_file(monkeypatch):
    service, _ = _service()
    looked, real = [], service._store.list

    async def spy(user_id, prefix, include_versions=False):
        looked.append(prefix)
        return await real(user_id, prefix, include_versions)

    monkeypatch.setattr(service._store, "list", spy)
    await _run(service, "view", path="client/now.md")
    await _run(service, "view", path="projects/toy-room/client/")
    assert looked == []
    await _run(service, "view", path="projects/toy-room/client/now.md")
    assert looked == ["projects/toy-room/client/now.md"]


async def test_a_project_without_pages_keeps_a_folder_of_that_name():
    service, pages = _service()
    path = "projects/plain-room/client/notes.md"
    assert not (await _run(service, "create", room="plain-room", path=path, content="toy note\n")).failed
    shown = await _run(service, "view", room="plain-room", path=path)
    assert "toy note" in shown.text and path in shown.text
    found = await _run(service, "grep", room="plain-room", path="projects/plain-room/client/", pattern="toy note")
    assert path in found.text and pages.asked == []


async def test_another_projects_pages_and_a_like_named_folder_are_not_the_runs_pages():
    service, pages = _service()
    other = await _run(service, "view", path="projects/plain-room/client/now.md")
    alike = await _run(service, "view", path="projects/toy-room/clients/now.md")
    assert other.failed and "toy summary line" not in other.text + alike.text and pages.asked == []


@pytest.mark.parametrize("path", [
    "projects/toy-room/client/../a.md", "projects/toy-room/client/../../plain-room/a.md", "projects/toy-room/client//now.md",
    "projects/toy-room/./client/now.md", "projects/toy-room/../toy-room/client/now.md", "projects/toy-room/Client/now.md"])
async def test_no_spelling_of_a_page_leads_out_of_the_pages(path):
    service, _ = _service()
    for slug in (ROOM, "plain-room"):
        service._store.seed(USER, f"projects/{slug}/a.md", "toy secret")
    for command, args in (("view", {}), ("grep", {"pattern": "toy"})):
        result = await _run(service, command, path=path, **args)
        assert result.failed and "toy secret" not in result.text


async def test_a_path_that_names_no_pages_costs_no_read_of_the_programme(monkeypatch):
    service, pages = _service()
    checked = []
    monkeypatch.setattr(pages, "_check", lambda user_id, slug: checked.append(slug))
    assert not (await _run(service, "create", path="projects/toy-room/a.md", content="toy note")).failed
    await _run(service, "view", path="projects/toy-room/")
    await _run(service, "grep", path="projects/toy-room/", pattern="toy")
    assert checked == []
    await _run(service, "view", path="projects/toy-room/client/now.md")
    assert set(checked) == {ROOM}


async def test_the_ordinary_chat_reads_a_projects_own_folder_as_it_is():
    service, pages = _service()
    service._store.seed(USER, "projects/toy-room/client/offer.md", "toy offer")
    shown = await _run(service, "view", room=None, path="projects/toy-room/client/offer.md")
    assert "toy offer" in shown.text and not shown.failed and pages.asked == []


async def test_a_run_of_no_project_and_a_missing_page_are_refused():
    service, _ = _service()
    alone = await _run(service, "view", room=None, path="client/now.md")
    assert alone.failed and "its own project's runs" in alone.text
    missing = await _run(service, "view", path="client/none.md")
    assert missing.failed and "is no page" in missing.text


async def test_a_service_without_the_root_answers_a_client_path_as_any_path():
    plain = WorkspaceService(InMemoryWorkspaceStore())
    result = await _run(plain, "view", path="client/now.md")
    assert result.failed and "toy summary line" not in result.text
