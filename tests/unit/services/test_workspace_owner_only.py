"""A project's `rules.md` is the owner's own file (PROJECT_CHANNELS_RFC §5.3): no workspace command and no background
write creates, changes, moves, restores or deletes it; reading it stays open. One rule, in `parse_workspace_path`."""
import pytest

from src.domain.exceptions import WorkspaceConflict, WorkspaceRefused
from src.domain.project_archive import archive_paths
from src.domain.run_project import run_project_scope
from src.domain.workspace import WorkspaceCall, is_code_owned_path, is_fold_owned_path, is_owner_only_path
from src.services.workspace_service import WorkspaceService
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

USER = "u1"
RULES = "projects/demo-project/rules.md"
OTHER = "projects/demo-project/notes.md"


def _world():
    store = InMemoryWorkspaceStore()
    store.seed(USER, RULES, "Answer in short lines.")
    store.seed(USER, OTHER, "notes")
    return WorkspaceService(store), store


def _call():
    return WorkspaceCall(user_id=USER, origin="chat", fire_key=None, known={})


def test_only_a_projects_rules_file_is_owner_only():
    assert is_owner_only_path(RULES)
    assert not any(is_owner_only_path(p) for p in (
        OTHER, "projects/demo-project/sub/rules.md", "projects/rules.md", "references/demo-project/rules.md",
        "projects/demo-project/rules.md.bak"))


@pytest.mark.parametrize("command,args", [
    ("create", {"path": RULES, "content": "x"}),
    ("str_replace", {"path": RULES, "old_str": "short", "new_str": "long"}),
    ("insert", {"path": RULES, "insert_line": 0, "text": "x"}),
    ("delete", {"path": RULES}),
    ("rename", {"path": RULES, "new_path": "projects/demo-project/old.md"}),
    ("rename", {"path": OTHER, "new_path": RULES}),
    ("restore", {"path": RULES, "generation": 1}),
    ("copy", {"path": RULES, "source": OTHER}),
])
async def test_a_command_that_changes_the_rules_file_is_refused_with_a_tool_note(command, args):
    svc, store = _world()
    with run_project_scope("demo-project"):
        result = await svc.run(_call(), command, args)
    assert result.failed and result.text.startswith("Tool note: ") and "owner's file" in result.text
    assert store.live_text(USER, RULES) == "Answer in short lines." and len(store.versions_of(USER, RULES)) == 1
    assert store.live_text(USER, OTHER) == "notes" and len(store.versions_of(USER, OTHER)) == 1


async def test_the_rules_file_can_still_be_read_and_copied_from():
    svc, store = _world()
    with run_project_scope("demo-project"):
        viewed = await svc.run(_call(), "view", {"path": RULES})
        assert not viewed.failed and "Answer in short lines." in viewed.text
        copied = await svc.run(_call(), "copy", {"path": "projects/demo-project/copy.md", "source": f"workspace:{RULES}"})
    assert not copied.failed and store.live_text(USER, "projects/demo-project/copy.md") == "Answer in short lines."


@pytest.mark.parametrize("method", ["write_background", "replace_background", "append_background"])
async def test_a_background_write_never_targets_the_rules_file(method):
    svc, store = _world()
    kwargs = {"origin": "background:project_fold"} | ({} if method == "write_background" else {"fold_id": "f1"})
    with pytest.raises(WorkspaceRefused) as refused:
        await getattr(svc, method)(USER, RULES, "x", **kwargs)
    assert refused.value.reason == "owner_only"
    assert store.live_text(USER, RULES) == "Answer in short lines." and len(store.versions_of(USER, RULES)) == 1


# --- a project's `state.md` is the fold's (PROJECT_CHANNELS_RFC §5.5): no model command changes it; the fold and the
# other background writers still do.

STATE = "projects/demo-project/state.md"


def _state_world():
    svc, store = _world()
    store.seed(USER, STATE, "## Focus\nTopic alpha.")
    return svc, store


def test_only_a_projects_state_file_is_fold_owned():
    assert is_fold_owned_path(STATE)
    assert not any(is_fold_owned_path(p) for p in (
        OTHER, RULES, "projects/demo-project/sub/state.md", "projects/state.md", "references/demo-project/state.md",
        "projects/demo-project/state.md.bak"))


@pytest.mark.parametrize("command,args", [
    ("create", {"path": STATE, "content": "x"}),
    ("str_replace", {"path": STATE, "old_str": "alpha", "new_str": "beta"}),
    ("insert", {"path": STATE, "insert_line": 0, "text": "x"}),
    ("delete", {"path": STATE}),
    ("rename", {"path": STATE, "new_path": "projects/demo-project/old.md"}),
    ("rename", {"path": OTHER, "new_path": STATE}),
    ("restore", {"path": STATE, "generation": 1}),
    ("copy", {"path": STATE, "source": OTHER}),
])
async def test_a_command_that_changes_the_state_file_is_refused_with_a_tool_note_saying_why(command, args):
    svc, store = _state_world()
    with run_project_scope("demo-project"):
        result = await svc.run(_call(), command, args)
    assert result.failed and result.text.startswith("Tool note: ") and "fold" in result.text
    assert "registry files" in result.text and "view" in result.text
    assert store.live_text(USER, STATE) == "## Focus\nTopic alpha." and len(store.versions_of(USER, STATE)) == 1
    assert store.live_text(USER, OTHER) == "notes" and len(store.versions_of(USER, OTHER)) == 1


async def test_the_state_file_can_still_be_read_and_copied_from():
    svc, store = _state_world()
    with run_project_scope("demo-project"):
        viewed = await svc.run(_call(), "view", {"path": STATE})
        assert not viewed.failed and "Topic alpha." in viewed.text
        copied = await svc.run(_call(), "copy", {"path": "projects/demo-project/copy.md", "source": f"workspace:{STATE}"})
    assert not copied.failed and store.live_text(USER, "projects/demo-project/copy.md") == "## Focus\nTopic alpha."


async def test_background_writes_still_change_the_state_file():
    svc, store = _state_world()
    await svc.replace_background(USER, STATE, "## Focus\nTopic beta.", origin="background:project_fold", fold_id="f1")
    assert store.live_text(USER, STATE) == "## Focus\nTopic beta."
    await svc.append_background(USER, STATE, "\nTopic gamma.", origin="background:project_fold", fold_id="f2")
    assert store.live_text(USER, STATE) == "## Focus\nTopic beta.\nTopic gamma."
    fresh = "projects/demo-other/state.md"
    await svc.write_background(USER, fresh, "## Focus\nNot set yet.", origin="background:project_create")
    assert store.live_text(USER, fresh) == "## Focus\nNot set yet."


# --- a project's `log.md` and its transcript archive are the fold's too (PROJECT_CHANNELS_RFC §5.5): the fold appends the
# log and writes each archive part once; no model command writes either, reading stays open, background writes go on.

LOG = "projects/demo-project/log.md"
ARCHIVE = archive_paths("demo-project", "2026-11", 0, 1)[0]
ARCHIVE_PART = archive_paths("demo-project", "2026-11", 1, 2)[1]


def _log_world():
    svc, store = _world()
    store.seed(USER, LOG, "# Log\n- 2026-11-02 [decision] D1 the venue changed")
    store.seed(USER, ARCHIVE, "## Turn 1 · 2026-11-02 09:00 UTC · owner\n\nTopic alpha")
    return svc, store


def test_a_projects_log_and_its_archive_are_fold_owned_and_nothing_near_them():
    assert all(is_fold_owned_path(p) for p in (LOG, ARCHIVE, ARCHIVE_PART))
    assert not any(is_fold_owned_path(p) for p in (
        "projects/demo-project/sub/log.md", "projects/log.md", "references/demo-project/log.md",
        "projects/demo-project/log.md.bak", "projects/demo-project/archive.md", "projects/demo-project/topics/archive.md",
        "references/demo-project/archive/2026-11/0.md", "projects/demo-project/notes/archive/x.md"))


@pytest.mark.parametrize("path,kind", [(LOG, "log"), (ARCHIVE, "archive"), (ARCHIVE_PART, "archive")])
@pytest.mark.parametrize("command,args", [
    ("create", {"content": "x"}),
    ("str_replace", {"old_str": "alpha", "new_str": "beta"}),
    ("insert", {"insert_line": 0, "text": "x"}),
    ("delete", {}),
    ("rename", {"new_path": "projects/demo-project/old.md"}),
    ("restore", {"generation": 1}),
    ("copy", {"source": OTHER}),
])
async def test_a_command_that_changes_the_log_or_the_archive_is_refused_with_a_tool_note_saying_why(
        path, kind, command, args):
    svc, store = _log_world()
    before = {p: (store.live_text(USER, p), len(store.versions_of(USER, p))) for p in (LOG, ARCHIVE, OTHER)}
    with run_project_scope("demo-project"):
        result = await svc.run(_call(), command, {"path": path, **args})
    assert result.failed and result.text.startswith("Tool note: ") and "fold" in result.text and "view" in result.text
    assert ("transcript archive" in result.text) is (kind == "archive")
    assert {p: (store.live_text(USER, p), len(store.versions_of(USER, p))) for p in (LOG, ARCHIVE, OTHER)} == before
    assert store.live_text(USER, ARCHIVE_PART) is None


@pytest.mark.parametrize("target", [LOG, ARCHIVE_PART])
async def test_a_rename_onto_the_log_or_into_the_archive_is_refused(target):
    svc, store = _log_world()
    result = await svc.run(_call(), "rename", {"path": OTHER, "new_path": target})
    assert result.failed and result.text.startswith("Tool note: ") and "fold" in result.text
    assert store.live_text(USER, OTHER) == "notes" and len(store.versions_of(USER, OTHER)) == 1


@pytest.mark.parametrize("path,text", [(LOG, "D1 the venue changed"), (ARCHIVE, "Topic alpha")])
async def test_the_log_and_the_archive_can_still_be_read_and_copied_from(path, text):
    svc, store = _log_world()
    with run_project_scope("demo-project"):
        viewed = await svc.run(_call(), "view", {"path": path})
        assert not viewed.failed and text in viewed.text
        copied = await svc.run(_call(), "copy", {"path": "projects/demo-project/copy.md", "source": f"workspace:{path}"})
    assert not copied.failed and text in store.live_text(USER, "projects/demo-project/copy.md")


async def test_background_writes_still_append_the_log_and_write_the_archive():
    svc, store = _log_world()
    await svc.append_background(USER, LOG, "\n- 2026-11-02 [progress] Topic alpha went on",
                                origin="background:project_fold", fold_id="f1")
    assert store.live_text(USER, LOG).endswith("[progress] Topic alpha went on")
    await svc.write_background(USER, ARCHIVE_PART, "## Turn 2 · 2026-11-02 09:05 UTC · owner\n\nTopic beta",
                               origin="background:project_fold")
    assert store.live_text(USER, ARCHIVE_PART).endswith("Topic beta")


# --- the owner's save of a draft (decision project_owner_texts_by_draft.md): the one write an owner-only file takes,
# and only an owner-only file.

async def test_the_owner_write_replaces_the_rules_file_under_the_generation_read():
    svc, store = _world()
    generation = store.versions_of(USER, RULES)[-1].generation
    entry = await svc.replace_owner_file(USER, RULES, "Answer in full sentences.", origin="owner_text",
                                         expected_generation=generation)
    assert store.live_text(USER, RULES) == "Answer in full sentences."
    assert entry.origin == "owner_text" and len(store.versions_of(USER, RULES)) == 2


async def test_the_owner_write_creates_an_absent_rules_file_only_with_generation_zero():
    store = InMemoryWorkspaceStore()
    svc = WorkspaceService(store)
    await svc.replace_owner_file(USER, RULES, "First rule.", origin="owner_text", expected_generation=0)
    assert store.live_text(USER, RULES) == "First rule."
    with pytest.raises(WorkspaceConflict):
        await svc.replace_owner_file(USER, RULES, "Second.", origin="owner_text", expected_generation=0)
    assert store.live_text(USER, RULES) == "First rule."


async def test_the_owner_write_refuses_a_stale_generation_and_writes_nothing():
    svc, store = _world()
    with pytest.raises(WorkspaceConflict):
        await svc.replace_owner_file(USER, RULES, "x", origin="owner_text", expected_generation=999)
    assert store.live_text(USER, RULES) == "Answer in short lines." and len(store.versions_of(USER, RULES)) == 1


@pytest.mark.parametrize("path", [OTHER, "projects/demo-project/state.md", "projects/demo-project/log.md"])
async def test_the_owner_write_refuses_every_path_that_is_not_an_owner_file(path):
    svc, store = _world()
    with pytest.raises(WorkspaceRefused) as refused:
        await svc.replace_owner_file(USER, path, "x", origin="owner_text", expected_generation=0)
    assert refused.value.reason == "path"
    assert store.live_text(USER, OTHER) == "notes" and len(store.versions_of(USER, OTHER)) == 1


def test_only_the_project_text_service_calls_the_owner_write():
    """The owner write is reached only from the owner's save (`ProjectTextService.save`): no other module of `src/`
    calls it, and nothing but `replace_owner_file` passes `by_owner`."""
    import ast
    from pathlib import Path
    root = Path(__file__).resolve().parents[3] / "src"
    callers, by_owner = set(), set()
    for path in root.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "attr", getattr(node.func, "id", ""))
                if name == "replace_owner_file":
                    callers.add(path.relative_to(root).as_posix())
                if any(k.arg == "by_owner" for k in node.keywords):
                    by_owner.add(path.relative_to(root).as_posix())
    assert callers == {"services/project_text_service.py"}
    assert by_owner == {"services/workspace_service.py"}


def test_a_subprojects_state_file_and_the_closed_list_are_fold_owned_and_nothing_near_them():
    assert all(is_fold_owned_path(p) for p in ("projects/oak-street/subprojects/S1.md",
                                               "projects/oak-street/subprojects/closed.md"))
    assert not any(is_fold_owned_path(p) for p in (
        "projects/oak-street/subprojects", "projects/oak-street/subprojects/S1.txt",
        "projects/oak-street/subprojects/deep/S1.md", "projects/oak-street/subprojects.md",
        "projects/oak-street/notes/S1.md", "subprojects/S1.md"))


# --- the owner's voice notes are code-owned (VOICE_NOTES_RFC §10.2): a model command reads and copies them, never
# changes, moves or deletes one; the voice-note type's background write creates them.

NOTE = "references/voice-notes/2026-12/2026-12-14-0830-9f1c2a3b.md"
MONTH = "references/voice-notes/2026-12.md"           # a phase-1 month file: under the same rule
NOTE_TEXT = "Recorded: 2026-12-14 08:30 (UTC+00:00)\n\nCall dad, Peter Doe, on Sunday."
OWN = "cases/other.md"                                 # a file of the bot's own, which a run of no project may move


def _notes_world():
    svc, store = _world()
    store.seed(USER, NOTE, NOTE_TEXT, origin="background:voice_note")
    store.seed(USER, MONTH, "### 2026-12-01 09:00\n\nOrder the roofing felt.", origin="background:voice_note")
    store.seed(USER, OWN, "notes")
    return svc, store


@pytest.mark.parametrize("command,args", [
    ("create", {"path": "references/voice-notes/2026-12/new.md", "content": "x"}),
    ("str_replace", {"path": NOTE, "old_str": "Sunday", "new_str": "Monday"}),
    ("insert", {"path": NOTE, "insert_line": 0, "text": "x"}),
    ("delete", {"path": NOTE}),
    ("delete", {"path": MONTH}),
    ("rename", {"path": NOTE, "new_path": "scratch/note.md"}),
    ("rename", {"path": OWN, "new_path": "references/voice-notes/2026-12/other.md"}),
    ("restore", {"path": NOTE, "generation": 1}),
    ("copy", {"path": "references/voice-notes/2026-12/copy.md", "source": f"workspace:{NOTE}"}),
])
async def test_a_command_that_changes_a_voice_note_is_refused_with_a_tool_note(command, args):
    svc, store = _notes_world()
    result = await svc.run(_call(), command, args)
    assert result.failed and result.text.startswith("Tool note: ") and "voice notes" in result.text
    assert store.live_text(USER, NOTE) == NOTE_TEXT and len(store.versions_of(USER, NOTE)) == 1
    assert len(store.versions_of(USER, MONTH)) == 1 and store.live_text(USER, OTHER) == "notes"
    assert store.live_text(USER, OWN) == "notes" and len(store.versions_of(USER, OWN)) == 1
    assert [p for (u, p) in store.objects if p.startswith("references/voice-notes/")] == [NOTE, MONTH]


async def test_a_voice_note_can_be_viewed_searched_and_copied_out():
    svc, store = _notes_world()
    viewed = await svc.run(_call(), "view", {"path": NOTE})
    assert not viewed.failed and "Call dad, Peter Doe, on Sunday." in viewed.text
    found = await svc.run(_call(), "grep", {"pattern": "Peter Doe", "path": "references/voice-notes/"})
    assert not found.failed and NOTE in found.text
    copied = await svc.run(_call(), "copy", {"path": "scratch/call-dad.md", "source": f"workspace:{NOTE}"})
    assert not copied.failed and store.live_text(USER, "scratch/call-dad.md") == NOTE_TEXT


async def test_the_voice_note_types_background_write_creates_a_note_file():
    svc, store = _world()
    path = "references/voice-notes/2026-12/2026-12-14-0900-0a1b2c3d.md"
    assert (await svc.write_background(USER, path, NOTE_TEXT, origin="background:voice_note")).value == "written"
    assert store.live_text(USER, path) == NOTE_TEXT


def test_only_files_under_the_voice_notes_folder_are_code_owned():
    assert is_code_owned_path(NOTE) and is_code_owned_path(MONTH)
    assert not any(is_code_owned_path(p) for p in (
        "references/voice-notes/", "references/voice-notes.md", "references/notes/2026-12.md", "scratch/voice-notes/a.md"))
