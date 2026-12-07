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

# The shipped tree, exactly: the moments by name (their bodies are the owner-approved cards, pinned nowhere else), and
# the three event files with the bodies they were migrated with from the old playbook (new path -> old path).
SHIPPED_MOMENTS = (
    "asked-to-choose_by_owner-message",
    "bot-statement-wrong",
    "check-due_by_checkpoint-due_for_area-standard",
    "check-missed_by_checkpoint-due_for_area-standard",
    "check-reported_by_owner-message_for_area-standard",
    "closing_by_owner-message_for_area-standard",
    "closing_by_owner-message_for_area-topic",
    "closing_by_owner-message_for_goal",
    "date-near_for_area-topic",
    "date-near_for_goal",
    "deadline-missed",
    "decision-reopened_by_owner-message",
    "deferral-proposed_by_owner-message_for_area-standard",
    "errand-given_by_owner-message",
    "failed-again_for_area-standard",
    "failed-again_for_goal",
    "goal-in-doubt_for_goal",
    "harm-now",
    "hold-review-due_by_checkpoint-due",
    "mode-no-longer-fits_for_goal-dispatcher",
    "mode-no-longer-fits_for_goal-engineer",
    "mode-no-longer-fits_for_goal-mapping",
    "mode-no-longer-fits_for_goal-shaping",
    "notice-arrived",
    "outside-demand",
    "outside-overdue",
    "owner-about-to-commit_by_owner-message",
    "owner-already-acted",
    "owner-decision-overdue_by_checkpoint-due",
    "owner-disengaging_by_owner-message",
    "owner-step-overdue_by_checkpoint-due",
    "pausing_by_owner-message",
    "plan-failing_for_goal",
    "premise-changed_for_goal",
    "proposal-accepted_by_owner-message",
    "proposal-turned-back_by_owner-message",
    "question-answered",
    "quotes-to-compare",
    "ready-to-plan_by_owner-message_for_area-standard",
    "ready-to-plan_by_owner-message_for_area-topic",
    "ready-to-plan_by_owner-message_for_goal-dispatcher",
    "ready-to-plan_by_owner-message_for_goal-engineer",
    "ready-to-plan_by_owner-message_for_goal-mapping",
    "ready-to-plan_by_owner-message_for_goal-shaping",
    "repair-or-replace_for_area-standard",
    "requirements-conflict",
    "review-due_by_checkpoint-due_for_area-standard",
    "review-due_by_checkpoint-due_for_area-topic",
    "review-due_by_checkpoint-due_for_goal",
    "rule-changed_for_area-standard",
    "scope-changed_by_owner-message_for_area-standard",
    "scope-changed_by_owner-message_for_area-topic",
    "scope-changed_by_owner-message_for_goal-dispatcher-or-goal-engineer",
    "sources-disagree",
    "spin-off-needed",
    "standard-questioned_by_owner-message_for_area-standard",
    "status-asked_by_owner-message",
    "step-handed-over_by_owner-message",
    "step-reported_by_owner-message_for_goal",
    "step-seen-done_not-by_owner-message",
    "topic-news_for_area-topic",
    "unfamiliar-field",
    "watch-missed_by_owner-message_for_area-topic",
)
SHIPPED_EVENTS = {
    "events/worker-result.md": "common/events/worker-result.md",
    "events/specialist-answer.md": "common/events/delegated-result.md",
    "events/after-fold.md": "common/events/after-fold.md",
}
# The run-start event cards (owner 2026-12-07): new files with no old body, pinned by name.
SHIPPED_RUN_START_EVENTS = ("events/project-opened.md", "events/owner-returns.md", "events/many-items.md")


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


def test_the_shipped_tree_holds_exactly_its_moments_the_run_start_events_and_the_three_old_events_with_their_old_bodies():
    files, _ = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
    assert set(files) == (
        {f"moments/{name}.md" for name in SHIPPED_MOMENTS} | set(SHIPPED_EVENTS) | set(SHIPPED_RUN_START_EVENTS)
    )
    assert all(text.startswith("When: ") for text in files.values())
    for new, old in SHIPPED_EVENTS.items():
        assert files[new].split("\n\n", 1)[1] == (OLD / old).read_text(encoding="utf-8"), new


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
