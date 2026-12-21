"""The read-only `playbook/` root of the workspace service: `view` of an entry reads `<tag>…</tag>`, of a folder its
listing and its index, `grep` searches, every other command is refused; a call that does not opt in (or a service
without a tree) refuses a `playbook/` path as before. Over the harness's stub tree and a tiny tree of its own."""
from datetime import datetime, timezone
from pathlib import Path

import pytest

from src.adapters.filesystem_playbook_loader import load_playbook
from src.domain.coaching_hooks import ReadRoot
from src.domain.playbook import Playbook, PlaybookFile
from src.domain.skill import sha256_text
from src.domain.workspace import GREP_MAX_PATTERN_CHARS, WorkspaceCall
from src.services.workspace_service import WorkspaceService
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

STUB = Path(__file__).resolve().parents[3] / "scripts" / "validation" / "playbook_pilot" / "stub_playbook"
PLAYBOOK = load_playbook(STUB)
USER = "usr-1"
GOAL = "playbook/goal/stub-goal.md"


def _service(playbook=PLAYBOOK):
    store = InMemoryWorkspaceStore()
    return WorkspaceService(store).with_playbook(playbook) if playbook else WorkspaceService(store), store


def _call(playbook=True):
    return WorkspaceCall(user_id=USER, origin="chat", fire_key=None, playbook=playbook)


async def _run(command, playbook=True, service=None, **args):
    return await (service or _service()[0]).run(_call(playbook), command, args)


class TestView:
    async def test_an_entry_reads_as_its_tag_around_its_text(self):
        result = await _run("view", path=GOAL)
        assert result.text == f"<stub-goal>\n{PLAYBOOK.get(GOAL).text.rstrip(chr(10))}\n</stub-goal>" and not result.failed

    async def test_the_workspace_prefix_is_accepted(self):
        assert (await _run("view", path=f"workspace:{GOAL}")).text.startswith("<stub-goal>")

    async def test_a_folder_lists_its_files_and_shows_its_index(self):
        result = await _run("view", path="playbook/goal/")
        assert "stub-goal.md" in result.text and "index.md" in result.text
        index = PLAYBOOK.index_of("playbook/goal/")
        assert f"version {index.version}" in result.text and "read-only" in result.text
        assert index.text.strip().splitlines()[0] in result.text

    @pytest.mark.parametrize("path", ["playbook", "playbook/", "playbook/goal"])
    async def test_the_root_and_a_folder_without_a_slash_read_as_folders(self, path):
        assert "index.md" in (await _run("view", path=path)).text

    async def test_a_folder_without_an_index_lists_only(self):
        tree = Playbook(files={"playbook/goal/a.md": PlaybookFile("playbook/goal/a.md", "a", sha256_text("a"))},
                        updated=datetime(2026, 12, 5, tzinfo=timezone.utc))
        result = await _run("view", service=_service(tree)[0], path="playbook/goal/")
        assert "a.md" in result.text and "version" not in result.text

    @pytest.mark.parametrize("path", ["playbook/none/", "playbook/goal/none.md"])
    async def test_a_missing_path_is_a_not_found_note(self, path):
        result = await _run("view", path=path)
        assert result.failed and "not" in result.text and "playbook" in result.text


class TestGrep:
    async def test_it_finds_text_in_the_playbook(self):
        result = await _run("grep", path="playbook/", pattern="stub entry for playbook/goal")
        assert "stub-goal.md" in result.text and "stub-area.md" not in result.text

    async def test_one_file_can_be_the_scope(self):
        assert "stub-goal.md" in (await _run("grep", path=GOAL, pattern="stub")).text

    async def test_regex_and_ignore_case_and_files_only(self):
        result = await _run("grep", path="playbook/", pattern="STUB ENTRY.*area", regex=True, ignore_case=True,
                            files_only=True)
        assert "stub-area.md" in result.text and "stub-goal.md" not in result.text

    async def test_a_missing_pattern_is_refused(self):
        assert (await _run("grep", path="playbook/")).failed

    async def test_a_too_long_pattern_is_refused(self):
        assert (await _run("grep", path="playbook/", pattern="x" * (GREP_MAX_PATTERN_CHARS + 1))).failed

    async def test_an_invalid_regex_is_refused(self):
        assert (await _run("grep", path="playbook/", pattern="(", regex=True)).failed

    async def test_an_unknown_scope_is_not_found(self):
        result = await _run("grep", path="playbook/area/none.md", pattern="x")
        assert result.failed and "not in the playbook" in result.text


class TestWritesAreRefused:
    @pytest.mark.parametrize("command, args", [
        ("create", {"path": GOAL, "content": "x"}), ("str_replace", {"path": GOAL, "old_str": "a", "new_str": "b"}),
        ("insert", {"path": GOAL, "insert_line": 1, "insert_text": "x"}), ("delete", {"path": GOAL}),
        ("rename", {"path": "projects/a.md", "new_path": "playbook/goal/x.md"}),
        ("copy", {"path": "projects/a.md", "new_path": "playbook/goal/x.md"}),
        ("rename", {"path": GOAL, "new_path": "projects/a.md"}),
    ])
    async def test_every_other_command_naming_the_root_is_refused_and_nothing_is_written(self, command, args):
        service, store = _service()
        store.seed(USER, "projects/a.md", "mine")
        result = await service.run(_call(), command, args)
        assert result.failed and "read-only" in result.text
        assert store.live_text(USER, "projects/a.md") == "mine" and store.live_text(USER, "playbook/goal/x.md") is None

    async def test_history_says_the_playbook_keeps_no_versions(self):
        result = await _run("history", path=GOAL)
        assert result.failed and "no versions" in result.text


class TestNotOptedIn:
    async def test_a_call_that_does_not_opt_in_refuses_the_path_as_any_unknown_root(self):
        result = await _run("view", playbook=False, path=GOAL)
        assert result.failed and "<stub-goal>" not in result.text

    async def test_a_service_without_a_tree_refuses_it_too(self):
        result = await _run("view", service=_service(None)[0], path=GOAL)
        assert result.failed

    async def test_ordinary_commands_run_on_a_playbook_service(self):
        service, store = _service()
        store.seed(USER, "projects/a.md", "mine")
        assert "mine" in (await service.run(_call(), "view", {"path": "projects/a.md"})).text

    async def test_with_playbook_keeps_the_store(self):
        service, store = _service()
        store.seed(USER, "projects/a.md", "mine")
        assert (await service.run(_call(), "view", {"path": "projects/"})).text.count("a.md") >= 1


class TestCallTree:
    """A call's own `playbook_tree` (a project's slice) is served instead of the service's tree."""

    FILE = "playbook/moments/step-reported.md"

    @staticmethod
    def _slice():
        text = "When: when a step is reported.\n\nRead the report against the plan.\n"
        index = "- `step-reported.md` — when a step is reported.\n"
        files = {
            TestCallTree.FILE: PlaybookFile(TestCallTree.FILE, text, sha256_text(text)),
            "playbook/moments/index.md": PlaybookFile("playbook/moments/index.md", index, sha256_text(index)),
        }
        return Playbook(files=files, updated=datetime(2026, 12, 1, tzinfo=timezone.utc))

    async def _go(self, command, playbook=True, **args):
        call = WorkspaceCall(user_id=USER, origin="chat", playbook=playbook, playbook_tree=self._slice())
        return await _service()[0].run(call, command, args)

    async def test_a_slice_file_is_viewed(self):
        result = await self._go("view", path=self.FILE)
        assert result.text.startswith("<step-reported>") and not result.failed

    async def test_a_path_outside_the_slice_is_not_in_the_playbook(self):
        result = await self._go("view", path=GOAL)
        assert result.failed and "not" in result.text and "playbook" in result.text

    async def test_grep_searches_only_the_slice(self):
        assert "step-reported.md" in (await self._go("grep", path="playbook/", pattern="Read the report")).text
        other = await self._go("grep", path="playbook/", pattern="stub entry for playbook/goal")
        assert "stub-goal.md" not in other.text

    async def test_the_folder_view_lists_the_generated_index(self):
        result = await self._go("view", path="playbook/moments/")
        assert "index.md" in result.text and "- `step-reported.md` — when a step is reported." in result.text

    async def test_without_the_flag_the_path_rule_applies_as_before(self):
        result = await self._go("view", playbook=False, path=self.FILE)
        assert result.failed and "<step-reported>" not in result.text


class TestReadRoots:
    """The playbook is one of the service's read roots (COACHING_PLATFORM_RFC §5.7 hook 3): a service given the
    `playbook/` root by `read_roots` serves it exactly as one built `with_playbook`, and `with_playbook` keeps the
    service's other roots."""

    @staticmethod
    def _rooted(*roots):
        return WorkspaceService(InMemoryWorkspaceStore(), read_roots=lambda: roots)

    @pytest.mark.parametrize("command, args", [
        ("view", {"path": GOAL}),
        ("view", {"path": "playbook/"}),
        ("grep", {"path": "playbook/", "pattern": "stub"}),
        ("history", {"path": GOAL}),
        ("create", {"path": "playbook/goal/x.md", "file_text": "x"}),
        ("view", {"path": "playbook/goal/missing.md"}),
    ])
    async def test_a_playbook_root_answers_every_command_as_with_playbook(self, command, args):
        rooted = self._rooted(ReadRoot("playbook/", PLAYBOOK))
        assert await rooted.run(_call(), command, args) == await _service()[0].run(_call(), command, args)

    async def test_a_service_built_without_roots_serves_no_playbook_path(self):
        bare = WorkspaceService(InMemoryWorkspaceStore())
        assert await bare.run(_call(), "view", {"path": GOAL}) == await _run("view", service=_service(None)[0],
                                                                             path=GOAL)
        assert (await bare.run(_call(), "view", {"path": GOAL})).failed

    async def test_a_root_under_another_folder_serves_no_playbook_path(self):
        other = self._rooted(ReadRoot("client/", PLAYBOOK))
        result = await other.run(_call(), "view", {"path": GOAL})
        assert result.failed and "<stub-goal>" not in result.text

    async def test_with_playbook_keeps_the_other_roots_and_replaces_the_playbook_root(self):
        client = ReadRoot("client/", TestCallTree._slice())
        served = self._rooted(client, ReadRoot("playbook/", TestCallTree._slice())).with_playbook(PLAYBOOK)
        assert served._read_roots() == (ReadRoot("playbook/", PLAYBOOK), client)
        assert (await served.run(_call(), "view", {"path": GOAL})).text.startswith("<stub-goal>")
