"""The moment playbook's filesystem loader and the shipped tree (`src/skills/playbook_moments/`)."""
import os
from datetime import timezone
from pathlib import Path

import pytest

from src.adapters.filesystem_moment_playbook_loader import MOMENT_PLAYBOOK_PACKAGE_ROOT, load_moment_files
from src.domain.exceptions import PlaybookError
from src.domain.moment_index import MOMENT_EVENT_POINTERS, moment_tree

OLD = Path(__file__).resolve().parents[3] / "src" / "skills" / "playbook"
ENTRY = "When: when a step is reported.\n\nRead the report against the plan.\n"

SHIPPED = {
    "moments/new-work_by_owner-message.md": "common/new-work.md",
    "moments/asked-to-choose_by_owner-message.md": "common/asked-to-choose.md",
    "moments/step-reported_by_owner-message_for_goal.md": "common/step-reported.md",
    "moments/status-asked_by_owner-message.md": "common/status-asked.md",
    "moments/check-reported_by_owner-message_for_area.md": "area/check-reported.md",
    "events/worker-result.md": "common/events/worker-result.md",
    "events/specialist-answer.md": "common/events/delegated-result.md",
    "events/after-fold.md": "common/events/after-fold.md",
}


def _tree(root, files):
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def test_a_tree_loads_with_text_and_the_newest_mtime(tmp_path):
    root = _tree(tmp_path, {"moments/step-reported.md": ENTRY, "moments/.DS_Store": "x"})
    os.utime(root / "moments/step-reported.md", (1_700_000_000, 1_700_000_000))
    files, updated = load_moment_files(root)
    assert files == {"moments/step-reported.md": ENTRY}
    assert updated.timestamp() == 1_700_000_000 and updated.tzinfo == timezone.utc


def test_a_missing_root_is_refused(tmp_path):
    with pytest.raises(PlaybookError, match="not a directory"):
        load_moment_files(tmp_path / "none")


def test_a_symlink_is_refused(tmp_path):
    root = _tree(tmp_path, {"moments/step-reported.md": ENTRY})
    (root / "moments/link.md").symlink_to(root / "moments/step-reported.md")
    with pytest.raises(PlaybookError, match="link.md.*symlinks"):
        load_moment_files(root)


def test_non_utf8_is_refused(tmp_path):
    root = _tree(tmp_path, {"moments/step-reported.md": ENTRY})
    (root / "moments/bad.md").write_bytes(b"\xff\xfe")
    with pytest.raises(PlaybookError, match="bad.md.*UTF-8"):
        load_moment_files(root)


@pytest.mark.parametrize("files", [
    {"moments/index.md": ENTRY},
    {"stray.md": ENTRY},
    {"moments/Bad_Name.md": ENTRY},
    {"moments/step-reported.md": "no when line\n"},
])
def test_a_broken_tree_fails_the_load(tmp_path, files):
    with pytest.raises(PlaybookError):
        load_moment_files(_tree(tmp_path, files))


# The one body edited on review (status-asked: wording that holds for every project type): old text -> new text.
REVIEW_EDITS = {
    "moments/status-asked_by_owner-message.md": (
        ("whole project against its goal is", "whole project against what it is for is"),
        ("against the goal and its dates, or against the standard,", "against what the project is for and its dates,"),
    ),
}


def test_the_shipped_tree_holds_the_eight_files_with_their_old_bodies():
    files, _ = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
    assert set(files) == set(SHIPPED)
    for new, old in SHIPPED.items():
        assert files[new].startswith("When: ")
        expected = (OLD / old).read_text(encoding="utf-8")
        for before, after in REVIEW_EDITS.get(new, ()):
            assert expected.count(before) == 1
            expected = expected.replace(before, after)
        assert files[new].split("\n\n", 1)[1] == expected, new


def test_every_event_pointer_is_in_the_shipped_tree():
    files, updated = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
    tree = moment_tree(files, updated, None)
    for paths in MOMENT_EVENT_POINTERS.values():
        assert all(tree.get(path) is not None for path in paths)


def test_the_whole_shipped_tree_loads_and_its_index_has_one_line_per_moment_without_how_to_doubling():
    files, updated = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
    moments = [p for p in files if p.startswith("moments/")]
    assert len(moments) == 63
    tree = moment_tree(files, updated)
    index = tree.files["playbook/moments/index.md"].text.splitlines()
    assert len(index) == len(moments)
    for line in index:
        assert "how to" not in line and "it applies when" not in line
