"""Final whole-branch review fixes for the Agent Workspace (AGENT_WORKSPACE_RFC §0.2, §6, §10, §16)."""
import logging
from unittest.mock import AsyncMock

import pytest

import src.domain.workspace as ws
from src.domain.llm import ToolCall
from src.domain.run_project import run_project_scope
from src.domain.user_drive import DriveRefRefused
from src.domain.workspace import WorkspaceCall, WorkspaceRefused, WorkspaceReferences, parse_generation
from src.infrastructure.workspace_tools import build_workspace_tool_declaration, make_workspace_handler
from scripts.validation.dry_run_workspace import DRY_RUN_ACCEPTED, DryRunWorkspace
from src.services.workspace_service import WorkspaceService
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

USER = "u1"


def _call(known=None):
    return WorkspaceCall(user_id=USER, origin="chat", known=dict(known or {}))


def _svc(conversion=None):
    store = InMemoryWorkspaceStore()
    return WorkspaceService(store, conversion), store


def _conversion(data: bytes):
    conversion = AsyncMock()
    conversion.resolve_bytes = AsyncMock(return_value=data)
    return conversion


class TestCopySteer:
    def test_the_source_text_says_what_a_copy_is(self):
        text = build_workspace_tool_declaration()["parameters"]["properties"]["source"]["description"]
        assert text == ("copy: a chat file name from a [File: …] label, a delivered-document key, a drive file ref "
                        "exactly as the drive tool returned it, or a workspace path. A copy is a new file of its own: a "
                        "project never sees your copy of its file, and what it should get goes to its inbox.")

    # Where a text file and a binary file may go is said where a copy lands in the wrong folder (the kind refusal),
    # for the run that copies: a run of no project keeps text in cases/, references/ or scratch/ and binaries in
    # binary_files/; a project's run keeps both in its own folder.
    @pytest.mark.parametrize("room,data,path,expected", [
        (None, b"plain notes", "binary_files/a.md",
         "Tool note: invalid workspace path 'binary_files/a.md': binary_files/ holds binary files only; copy a text "
         "file into cases/, references/ or scratch/."),
        (None, b"%PDF-1.4 \xff\xfe", "cases/a.pdf",
         "Tool note: invalid workspace path 'cases/a.pdf': binary files go only under binary_files/."),
        ("garden-shed", b"plain notes", "projects/garden-shed/files/a.md",
         "Tool note: invalid workspace path 'projects/garden-shed/files/a.md': projects/garden-shed/files/ holds "
         "binary files only; copy a text file into projects/garden-shed/."),
        ("garden-shed", b"%PDF-1.4 \xff\xfe", "projects/garden-shed/notes/a.pdf",
         "Tool note: invalid workspace path 'projects/garden-shed/notes/a.pdf': binary files go only under "
         "projects/garden-shed/files/."),
    ])
    async def test_a_copy_into_the_wrong_kind_of_folder_says_where_it_goes_in_this_run(self, room, data, path,
                                                                                        expected):
        svc, store = _svc(_conversion(data))
        with run_project_scope(room):
            r = await svc.run(_call(), "copy", {"source": path.rsplit("/", 1)[-1], "path": path})
        assert r.failed and r.text == expected
        assert store.versions_of(USER, path) == []

    def test_wrong_store_message_points_to_copy_with_both_rules(self):
        with pytest.raises(WorkspaceRefused) as e:
            ws.parse_workspace_path("briefing.txt")
        assert str(e.value).endswith(
            'use copy with source "briefing.txt" and a destination path '
            "(a text file: cases/, references/ or scratch/; a binary file: under binary_files/)"
        )


class TestCopyGuards:
    async def test_drive_ref_anywhere_in_the_source_goes_to_drive_resolution(self):
        """Drive sources are now accepted (D10); a ref embedded in other words is still recognised as a drive ref, so it
        goes to the drive resolution (whose refusal line is shown), never to the chat-file lookup."""
        conversion = AsyncMock()
        conversion.resolve_bytes = AsyncMock(side_effect=DriveRefRefused("That drive link is not a file ref"))
        svc, store = _svc(conversion)
        r = await svc.run(_call(), "copy", {"source": "see drive:abc123", "path": "binary_files/a.pdf"})
        assert r.failed and r.text == "Tool note: That drive link is not a file ref."
        conversion.resolve_bytes.assert_awaited_once_with("see drive:abc123", USER)
        assert store.versions_of(USER, "binary_files/a.pdf") == []

    async def test_text_upload_over_3mb_into_projects_is_refused(self):
        svc, store = _svc(_conversion(b"a" * (ws.MAX_TEXT_FILE_BYTES + 1)))
        r = await svc.run(_call(), "copy", {"source": "big.txt", "path": "cases/big.md"})
        assert r.failed and "text file over 3 MB" in r.text
        assert store.live_text(USER, "cases/big.md") is None

    async def test_overwrite_with_a_stale_known_generation_is_a_conflict(self):
        svc, store = _svc(_conversion(b"new"))
        stale = store.seed(USER, "cases/a.md", "old")
        store.seed(USER, "cases/a.md", "theirs")
        r = await svc.run(_call({"cases/a.md": stale.generation}), "copy",
                          {"source": "a.txt", "path": "cases/a.md"})
        assert r.failed and "changed since you read it" in r.text
        assert store.live_text(USER, "cases/a.md") == "theirs"


class TestByteCapOnOverwrite:
    async def test_copy_overwrite_refused_when_it_would_pass_the_cap(self, monkeypatch):
        monkeypatch.setattr(ws, "MAX_BYTES_PER_USER", 100)
        svc, store = _svc(_conversion(b"x" * 60))
        a = store.seed(USER, "cases/a.md", "a" * 50)
        store.seed(USER, "cases/b.md", "b" * 45)
        r = await svc.run(_call({"cases/a.md": a.generation}), "copy",
                          {"source": "u.txt", "path": "cases/a.md"})
        assert r.failed and r.text.startswith("Tool note: workspace full (")
        assert store.live_text(USER, "cases/a.md") == "a" * 50

    async def test_copy_overwrite_within_the_cap_is_allowed(self, monkeypatch):
        monkeypatch.setattr(ws, "MAX_BYTES_PER_USER", 100)
        svc, store = _svc(_conversion(b"x" * 60))
        a = store.seed(USER, "cases/a.md", "a" * 50)
        store.seed(USER, "cases/b.md", "b" * 30)
        r = await svc.run(_call({"cases/a.md": a.generation}), "copy",
                          {"source": "u.txt", "path": "cases/a.md"})
        assert not r.failed

    async def test_restore_over_a_live_file_refused_when_it_would_pass_the_cap(self, monkeypatch):
        monkeypatch.setattr(ws, "MAX_BYTES_PER_USER", 100)
        svc, store = _svc()
        old = store.seed(USER, "cases/a.md", "o" * 80)
        store.seed(USER, "cases/a.md", "n" * 10)
        store.seed(USER, "cases/b.md", "b" * 30)
        r = await svc.run(_call(), "restore", {"path": "cases/a.md", "generation": str(old.generation)})
        assert r.failed and r.text.startswith("Tool note: workspace full (")
        assert store.live_text(USER, "cases/a.md") == "n" * 10


class TestAsciiDigits:
    @pytest.mark.parametrize("raw", ["²", "①"])
    def test_parse_generation_rejects_non_ascii_digits(self, raw):
        with pytest.raises(WorkspaceRefused):
            parse_generation(raw)

    @pytest.mark.parametrize("raw", ["²", "①"])
    def test_view_window_treats_non_ascii_digits_as_default(self, raw):
        assert ws.view_window(raw, raw) == ws.view_window("", "")


class TestRefusalLogLevel:
    def _handler(self):
        return make_workspace_handler(WorkspaceService(InMemoryWorkspaceStore()), USER, "chat", None,
                                      WorkspaceReferences())

    async def test_truncated_logs_a_warning(self, caplog):
        with caplog.at_level(logging.INFO):
            await self._handler()(ToolCall(name="workspace", args={"_parse_error": "truncated_json"}))
        recs = [r for r in caplog.records if "refused:truncated" in r.getMessage()]
        assert recs and recs[0].levelno == logging.WARNING

    async def test_unknown_command_logs_info(self, caplog):
        with caplog.at_level(logging.INFO):
            await self._handler()(ToolCall(name="workspace", args={"command": "teleport"}))
        recs = [r for r in caplog.records if "refused:command" in r.getMessage()]
        assert recs and recs[0].levelno == logging.INFO


class TestDryRunWorkspace:
    async def test_reads_pass_through_and_mutations_are_accepted_unwritten(self):
        svc, store = _svc()
        store.seed(USER, "cases/a.md", "hello")
        dry = DryRunWorkspace(svc)
        assert "hello" in (await dry.run(_call(), "view", {"path": "cases/a.md"})).text
        for command, args in [("create", {"path": "cases/n.md", "content": "x"}),
                              ("delete", {"path": "cases/a.md"}),
                              ("copy", {"source": "a.txt", "path": "cases/c.md"})]:
            assert (await dry.run(_call(), command, args)).text == DRY_RUN_ACCEPTED
        assert store.live_text(USER, "cases/n.md") is None
        assert store.live_text(USER, "cases/a.md") == "hello"

    def test_both_dry_run_scripts_install_the_wrapper(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[3] / "scripts" / "validation"
        for rel in ("ab_agent_models.py", "drive_eval/smart_dry_run.py"):
            src = (root / rel).read_text(encoding="utf-8")
            assert "DryRunWorkspace(" in src and "import DryRunWorkspace" in src, rel
