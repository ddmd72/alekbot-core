"""WorkspaceService — copy (AGENT_WORKSPACE_RFC §7.3 copy, D10): chat uploads and delivered documents through
FileConversionService.resolve_bytes, workspace to workspace through the port."""
from unittest.mock import AsyncMock

import src.domain.workspace as ws
from src.domain.run_project import run_project_scope
from src.domain.workspace import MAX_FILE_BYTES, WorkspaceCall
from src.services.workspace_service import WorkspaceService
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

USER = "u1"


def _conversion(result=b"%PDF-1.4 lease"):
    conversion = AsyncMock()
    if isinstance(result, Exception) or isinstance(result, list):
        conversion.resolve_bytes = AsyncMock(side_effect=result)
    else:
        conversion.resolve_bytes = AsyncMock(return_value=result)
    return conversion


def _svc(conversion=None):
    store = InMemoryWorkspaceStore()
    return WorkspaceService(store, conversion), store


def _call(known=None):
    return WorkspaceCall(user_id=USER, origin="chat", known=dict(known or {}))


class TestCopyFromChat:
    async def test_upload_into_binary_files(self):
        conversion = _conversion()
        svc, store = _svc(conversion)
        r = await svc.run(_call(), "copy", {"source": '"lease (1).pdf"', "path": "binary_files/lease.pdf"})
        [e] = store.versions_of(USER, "binary_files/lease.pdf")
        assert r.text == f"copied lease (1).pdf to workspace:binary_files/lease.pdf · 14 B · generation {e.generation}"
        assert dict(r.generations) == {"binary_files/lease.pdf": e.generation}
        conversion.resolve_bytes.assert_awaited_once_with("lease (1).pdf", USER)
        assert store.calls == [("list", "binary_files/lease.pdf"), ("list", ""), ("put", "binary_files/lease.pdf")]

    async def test_delivered_document_key(self):
        conversion = _conversion(b"<html></html>")
        svc, store = _svc(conversion)
        r = await svc.run(_call(), "copy", {"source": "docs/u1/report.html", "path": "binary_files/report.html"})
        assert not r.failed
        conversion.resolve_bytes.assert_awaited_once_with("docs/u1/report.html", USER)

    async def test_a_text_upload_may_go_into_cases(self):
        """A1: the owner's long instruction lands in cases/ byte for byte, an ordinary editable file (§0.2)."""
        conversion = _conversion("Morning briefing\n1. Read the news.".encode("utf-8"))
        svc, store = _svc(conversion)
        r = await svc.run(_call(), "copy", {"source": "briefing.txt", "path": "cases/morning-briefing.md"})
        assert not r.failed
        assert store.live_text(USER, "cases/morning-briefing.md") == "Morning briefing\n1. Read the news."

    async def test_a_binary_upload_goes_only_into_binary_files(self):
        svc, store = _svc(_conversion(b"%PDF-1.4 \xff\xfe"))
        r = await svc.run(_call(), "copy", {"source": "lease.pdf", "path": "cases/lease.pdf"})
        assert r.text == ("Tool note: invalid workspace path 'cases/lease.pdf': "
                          "binary files go only under binary_files/.")
        assert store.versions_of(USER, "cases/lease.pdf") == []

    async def test_a_drive_source_is_read_and_a_skill_source_is_refused(self):
        conversion = _conversion()
        svc, _ = _svc(conversion)
        r = await svc.run(_call(), "copy", {"source": "drive:01ABC", "path": "binary_files/x.pdf"})
        assert not r.failed
        conversion.resolve_bytes.assert_awaited_once_with("drive:01ABC", USER)
        r = await svc.run(_call(), "copy", {"source": "skill:x/r.md", "path": "binary_files/x.pdf"})
        assert r.failed and "open_file" in r.text
        conversion.resolve_bytes.assert_awaited_once()  # the skill source never reached the conversion

    async def test_missing_and_foreign_sources(self):
        svc, _ = _svc(_conversion([FileNotFoundError("x"), PermissionError("y")]))
        r = await svc.run(_call(), "copy", {"source": "x.pdf", "path": "binary_files/x.pdf"})
        assert r.text == ("Tool note: 'x.pdf' not found — pass the file name from its [File: …] label, or the "
                          "delivered-document key.")
        r = await svc.run(_call(), "copy", {"source": "docs/u2/x.pdf", "path": "binary_files/x.pdf"})
        assert r.text == "Tool note: 'docs/u2/x.pdf' does not belong to this user."

    async def test_without_file_conversion(self):
        svc, _ = _svc(None)
        r = await svc.run(_call(), "copy", {"source": "x.pdf", "path": "binary_files/x.pdf"})
        assert r.text == "Tool note: copying chat files and delivered documents is unavailable here."

    async def test_needs_a_source(self):
        svc, _ = _svc(_conversion())
        r = await svc.run(_call(), "copy", {"source": "", "path": "binary_files/x.pdf"})
        assert r.failed and "copy needs a source" in r.text

    async def test_size_cap(self):
        svc, _ = _svc(_conversion(b"x" * (MAX_FILE_BYTES + 1)))
        r = await svc.run(_call(), "copy", {"source": "big.pdf", "path": "binary_files/big.pdf"})
        assert r.text == "Tool note: binary_files/big.pdf: file over 10 MB."


class TestCopyWithinTheWorkspace:
    async def test_text_copy_into_a_text_folder(self):
        svc, store = _svc()
        store.seed(USER, "scratch/sources.md", "a\nb")
        r = await svc.run(_call(), "copy", {"source": "workspace:scratch/sources.md", "path": "references/sources.md"})
        assert not r.failed and store.live_text(USER, "references/sources.md") == "a\nb"

    async def test_bare_workspace_path_source(self):
        svc, store = _svc()
        store.seed(USER, "scratch/sources.md", "a")
        r = await svc.run(_call(), "copy", {"source": "scratch/sources.md", "path": "cases/sources.md"})
        assert not r.failed

    async def test_binary_cannot_go_to_a_text_folder(self):
        svc, store = _svc()
        store.seed(USER, "binary_files/a.png", b"\x89PNG\xff\xfe")  # not UTF-8: binary, whatever the new extension says
        r = await svc.run(_call(), "copy", {"source": "binary_files/a.png", "path": "cases/a.md"})
        assert r.failed and "binary files go only under binary_files/" in r.text

    async def test_missing_workspace_source(self):
        svc, _ = _svc()
        r = await svc.run(_call(), "copy", {"source": "scratch/nope.md", "path": "cases/nope.md"})
        assert r.text == "Tool note: workspace:scratch/nope.md does not exist; view it to see its history."


class TestCopyDestination:
    async def test_existing_destination_without_a_view(self):
        svc, store = _svc(_conversion())
        store.seed(USER, "binary_files/lease.pdf", b"old")
        r = await svc.run(_call(), "copy", {"source": "lease.pdf", "path": "binary_files/lease.pdf"})
        assert r.text == ("Tool note: binary_files/lease.pdf exists. View it first to overwrite it with copy, or pick another "
                          "path.")

    async def test_overwrite_after_a_view(self):
        svc, store = _svc(_conversion(b"new"))
        e = store.seed(USER, "binary_files/lease.pdf", b"old")
        store.calls.clear()
        r = await svc.run(_call(known={"binary_files/lease.pdf": e.generation}), "copy",
                          {"source": "lease.pdf", "path": "binary_files/lease.pdf"})
        assert not r.failed and store.live_text(USER, "binary_files/lease.pdf") == "new"
        # the read-only guard on the destination, then the byte cap on an overwrite
        assert store.calls == [("list", "binary_files/lease.pdf"), ("list", ""), ("put", "binary_files/lease.pdf")]

    async def test_cap(self, monkeypatch):
        monkeypatch.setattr(ws, "MAX_FILES_PER_USER", 100)  # the real cap is pinned in the domain test; seeding it is slow
        svc, store = _svc(_conversion())
        for i in range(ws.MAX_FILES_PER_USER):
            store.seed(USER, f"projects/f{i}.md", "x")
        r = await svc.run(_call(), "copy", {"source": "lease.pdf", "path": "binary_files/lease.pdf"})
        assert r.text == f"Tool note: workspace full ({ws.MAX_FILES_PER_USER} files); delete or merge first."


class TestCopyNormalisesTheFileName:
    """The owner's attachment name is turned into what the path rule accepts; the result names the path written."""

    async def test_spaces_brackets_and_capitals_land_at_the_normalised_name(self):
        svc, store = _svc(_conversion(b"%PDF-1.4 plan"))
        with run_project_scope("shed"):        # a project's files/ folder is written by that project's own run
            r = await svc.run(_call(), "copy", {"source": "Shed Plan (1).pdf",
                                                "path": "projects/shed/files/Shed Plan (1).pdf"})
        [e] = store.versions_of(USER, "projects/shed/files/shed-plan-1.pdf")
        assert not r.failed
        assert r.text.startswith("copied Shed Plan (1).pdf to workspace:projects/shed/files/shed-plan-1.pdf")
        assert "adjusted" in r.text
        assert dict(r.generations) == {"projects/shed/files/shed-plan-1.pdf": e.generation}

    async def test_an_upper_case_extension_is_lowercased(self):
        svc, store = _svc(_conversion(b"\xff\xd8\xff photo"))
        r = await svc.run(_call(), "copy", {"source": "Roof Photo.JPG", "path": "binary_files/Roof Photo.JPG"})
        assert not r.failed
        assert dict(r.generations).keys() == {"binary_files/roof-photo.jpg"}

    async def test_a_valid_name_is_unchanged_and_not_flagged(self):
        svc, store = _svc(_conversion(b"%PDF-1.4 plan"))
        r = await svc.run(_call(), "copy", {"source": "plan.pdf", "path": "workspace:binary_files/shed_plan-2.pdf"})
        assert not r.failed
        assert "adjusted" not in r.text
        assert dict(r.generations).keys() == {"binary_files/shed_plan-2.pdf"}

    async def test_a_bad_directory_segment_is_still_refused(self):
        svc, store = _svc(_conversion(b"%PDF-1.4 plan"))
        r = await svc.run(_call(), "copy", {"source": "plan.pdf", "path": "projects/Shed Plan/files/Shed Plan (1).pdf"})
        assert r.failed
        assert "invalid workspace path" in r.text
        assert store.calls == []

    async def test_an_existing_normalised_name_follows_the_exists_rule(self):
        svc, store = _svc(_conversion(b"%PDF-1.4 plan"))
        await svc.run(_call(), "copy", {"source": "a.pdf", "path": "binary_files/shed-plan-1.pdf"})
        r = await svc.run(_call(), "copy", {"source": "b.pdf", "path": "binary_files/Shed Plan (1).pdf"})
        assert r.failed
        assert "binary_files/shed-plan-1.pdf exists" in r.text
