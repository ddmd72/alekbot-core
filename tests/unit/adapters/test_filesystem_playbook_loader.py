"""The playbook loader (`adapters/filesystem_playbook_loader.py`): a valid tree loads with versions and a listing date;
every rule the tree must keep fails startup with `PlaybookError` naming the path. Over a tiny tree under `tmp_path`
and the validation harness's stub tree; no shipped text is read or pinned."""
import os
from pathlib import Path

import pytest

from src.adapters.filesystem_playbook_loader import load_playbook
from src.domain.exceptions import PlaybookError
from src.domain.skill import sha256_text

STUB = Path(__file__).resolve().parents[3] / "scripts" / "validation" / "playbook_pilot" / "stub_playbook"


def _write(root: Path, files: dict) -> Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def _valid(root: Path) -> Path:
    return _write(root, {
        "index.md": "- `goal/` — the goal group\n- `common/` — the common group\n",
        "goal/index.md": "- `step.md` — when a step is reported\n",
        "goal/step.md": "Read the step.",
        "common/index.md": "- `asked.md` — when asked\n- `events/` — code-placed\n",
        "common/asked.md": "Answer.",
        "common/events/index.md": "- `done.md` — when done\n",
        "common/events/done.md": "Done.",
    })


def test_a_valid_tree_loads_every_file_with_its_version(tmp_path):
    playbook = load_playbook(_valid(tmp_path))
    assert sorted(playbook.files) == [
        "playbook/common/asked.md", "playbook/common/events/done.md", "playbook/common/events/index.md",
        "playbook/common/index.md", "playbook/goal/index.md", "playbook/goal/step.md", "playbook/index.md"]
    step = playbook.get("playbook/goal/step.md")
    assert (step.text, step.sha256) == ("Read the step.", sha256_text("Read the step."))
    assert playbook.updated.tzinfo is not None


def test_updated_is_the_newest_file_time(tmp_path):
    _valid(tmp_path)
    os.utime(tmp_path / "goal" / "step.md", (2_000_000_000, 2_000_000_000))
    assert load_playbook(tmp_path).updated.timestamp() == 2_000_000_000


def test_the_stub_tree_loads():
    playbook = load_playbook(STUB)
    assert playbook.is_folder("playbook/common/events/") and playbook.get("playbook/area/stub-area.md")


def test_dot_files_and_dot_folders_are_skipped(tmp_path):
    _valid(tmp_path)
    (tmp_path / ".DS_Store").write_text("junk")
    _write(tmp_path, {".hidden/anything.txt": "x", "goal/.draft": "x"})
    assert ".DS_Store" not in "".join(load_playbook(tmp_path).files)


def _fails(root: Path, *words: str) -> None:
    with pytest.raises(PlaybookError) as e:
        load_playbook(root)
    for word in words:
        assert word in str(e.value)


def test_a_missing_root_is_refused(tmp_path):
    _fails(tmp_path / "nowhere", "nowhere", "not a directory")


def test_a_folder_without_an_index_is_refused(tmp_path):
    _valid(tmp_path)
    (tmp_path / "goal" / "index.md").unlink()
    _fails(tmp_path, "goal", "index.md")


def test_an_unlisted_child_is_refused(tmp_path):
    _valid(tmp_path)
    _write(tmp_path, {"goal/extra.md": "x"})
    _fails(tmp_path, "goal", "does not list", "extra.md")


def test_an_unlisted_folder_is_refused(tmp_path):
    _valid(tmp_path)
    _write(tmp_path, {"area/index.md": "", "area/other.md": "x"})
    _fails(tmp_path, "does not list", "area/")


def test_a_listed_child_that_does_not_exist_is_refused(tmp_path):
    _valid(tmp_path)
    _write(tmp_path, {"goal/index.md": "- `step.md` — a\n- `ghost.md` — gone\n"})
    _fails(tmp_path, "lists", "ghost.md", "not in the folder")


def test_a_path_deeper_than_the_limit_is_refused(tmp_path):
    _valid(tmp_path)
    _write(tmp_path, {"common/events/index.md": "- `done.md` — d\n- `deep/` — d\n",
                      "common/events/deep/index.md": "- `x.md` — x\n", "common/events/deep/x.md": "x"})
    _fails(tmp_path, "deep", "deeper than")


def test_a_non_markdown_file_is_refused(tmp_path):
    _valid(tmp_path)
    _write(tmp_path, {"goal/index.md": "- `step.md` — a\n- `notes.txt` — b\n", "goal/notes.txt": "x"})
    _fails(tmp_path, "notes.txt", ".md")


def test_a_name_outside_the_alphabet_is_refused(tmp_path):
    _valid(tmp_path)
    _write(tmp_path, {"goal/index.md": "- `step.md` — a\n- `Big Name.md` — b\n", "goal/Big Name.md": "x"})
    _fails(tmp_path, "Big Name.md", "lowercase")


def test_a_folder_name_outside_the_alphabet_is_refused(tmp_path):
    _valid(tmp_path)
    _write(tmp_path, {"index.md": "- `goal/` — g\n- `common/` — c\n- `Odd Dir/` — o\n",
                      "Odd Dir/index.md": "- `a.md` — a\n", "Odd Dir/a.md": "x"})
    _fails(tmp_path, "Odd Dir", "lowercase")


def test_a_symlinked_file_is_refused(tmp_path):
    _valid(tmp_path)
    (tmp_path / "goal" / "link.md").symlink_to(tmp_path / "goal" / "step.md")
    _write(tmp_path, {"goal/index.md": "- `step.md` — a\n- `link.md` — b\n"})
    _fails(tmp_path, "link.md", "symlink")


def test_a_symlinked_folder_is_refused(tmp_path):
    _valid(tmp_path)
    outside = _write(tmp_path.parent / f"{tmp_path.name}-outside", {"index.md": "- `a.md` — a\n", "a.md": "x"})
    (tmp_path / "linked").symlink_to(outside, target_is_directory=True)
    _write(tmp_path, {"index.md": "- `goal/` — g\n- `common/` — c\n- `linked/` — l\n"})
    _fails(tmp_path, "linked", "symlink")


def test_a_file_that_is_not_utf8_is_refused(tmp_path):
    _valid(tmp_path)
    (tmp_path / "goal" / "step.md").write_bytes(b"\xff\xfe\x00bad")
    _fails(tmp_path, "step.md", "UTF-8")


def test_a_duplicate_tag_is_refused_naming_both_paths(tmp_path):
    _valid(tmp_path)
    _write(tmp_path, {"goal/index.md": "- `step.md` — a\n", "common/index.md": "- `asked.md` — a\n- `step.md` — a\n- `events/` — e\n",
                      "common/step.md": "x"})
    _fails(tmp_path, "<step>", "already")
