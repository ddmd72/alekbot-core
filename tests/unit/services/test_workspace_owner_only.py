"""A project's `rules.md` is the owner's own file (PROJECT_CHANNELS_RFC §5.3): no workspace command and no background
write creates, changes, moves, restores or deletes it; reading it stays open. One rule, in `parse_workspace_path`."""
import pytest

from src.domain.exceptions import WorkspaceRefused
from src.domain.workspace import WorkspaceCall, is_fold_owned_path, is_owner_only_path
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
    result = await svc.run(_call(), command, args)
    assert result.failed and result.text.startswith("Tool note: ") and "owner's file" in result.text
    assert store.live_text(USER, RULES) == "Answer in short lines." and len(store.versions_of(USER, RULES)) == 1
    assert store.live_text(USER, OTHER) == "notes" and len(store.versions_of(USER, OTHER)) == 1


async def test_the_rules_file_can_still_be_read_and_copied_from():
    svc, store = _world()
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
    result = await svc.run(_call(), command, args)
    assert result.failed and result.text.startswith("Tool note: ") and "fold" in result.text
    assert "registry files" in result.text and "view" in result.text
    assert store.live_text(USER, STATE) == "## Focus\nTopic alpha." and len(store.versions_of(USER, STATE)) == 1
    assert store.live_text(USER, OTHER) == "notes" and len(store.versions_of(USER, OTHER)) == 1


async def test_the_state_file_can_still_be_read_and_copied_from():
    svc, store = _state_world()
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
