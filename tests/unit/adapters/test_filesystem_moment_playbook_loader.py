"""The moment playbook's filesystem loader and the shipped tree (`src/skills/playbook_moments/`)."""
import os
from datetime import timezone

import pytest

from src.adapters.filesystem_moment_playbook_loader import MOMENT_PLAYBOOK_PACKAGE_ROOT, load_moment_files
from src.domain.exceptions import PlaybookError
from src.domain.moment_index import MOMENT_EVENT_POINTERS, moment_tree

ENTRY = "When: when a step is reported.\n\nRead the report against the plan.\n"

# The shipped tree, exactly: the moments and the events by name (their bodies are the owner-approved cards, rewritten
# as v2 on 2026-12-08 and pinned nowhere else; the format each card keeps is pinned below).
SHIPPED_MOMENTS = (
    "advice-missed_by_owner-message",
    "asked-to-choose_by_owner-message",
    "back-after-pause_by_owner-message_for_learning",   # the learning type's return card, also its owner-returns event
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
    "lesson-overload_by_owner-message_for_learning",    # the learning type's tutor card, raised by the learner's words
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
    "topic-asked_by_owner-message_for_learning",    # the learning type's card: the learner asks for a topic or to move on
    "topic-news_for_area-topic",
    "unfamiliar-field",
    "watch-missed_by_owner-message_for_area-topic",
    # the learning type's own card, raised by the learning clock's code signal
    "word-leech_by_code-signal_for_learning",
)
SHIPPED_EVENTS = (
    "events/worker-result.md", "events/specialist-answer.md", "events/after-fold.md",
    # the run-start event cards (owner 2026-12-07)
    "events/project-opened.md", "events/owner-returns.md", "events/many-items.md",
    # the learning type's own variants of two events (moment_index.MOMENT_EVENT_OVERRIDES)
    "events/project-opened_for_learning.md", "events/after-fold_for_learning.md",
    # the learning lesson's own events, with no general entry (owner 2026-12-17)
    "events/lesson-open_for_learning.md", "events/lesson-lapsed_for_learning.md",
)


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


def test_the_shipped_tree_holds_exactly_its_moments_and_events_each_in_the_card_format():
    files, _ = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
    assert set(files) == {f"moments/{name}.md" for name in SHIPPED_MOMENTS} | set(SHIPPED_EVENTS)
    for path, text in files.items():
        lines = text.split("\n")
        # Every moment is ranked, a code-signal card included (U3 rework: its card is an ordinary chain of the table).
        head = 2 if path.startswith("moments/") else 1   # When, then Rank (moments), blank
        assert lines[0].startswith("When: "), path
        assert head == 1 or lines[1].startswith("Rank: "), path
        assert lines[head] == "" and lines[head + 1].strip(), path
        assert not any(line.startswith("# ") for line in lines), path      # no title line


def test_every_event_pointer_is_in_the_shipped_tree():
    files, updated = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
    tree = moment_tree(files, updated, None)
    for paths in MOMENT_EVENT_POINTERS.values():
        assert all(tree.get(path) is not None for path in paths)


def test_every_type_variant_of_an_event_is_in_the_shipped_tree_and_in_its_types_slice():
    """`MOMENT_EVENT_OVERRIDES` names each type's own entries of an event (the Learning lesson cards among them): a
    missing file would fail the pilot at startup, and one the type's slice drops would never reach its runs."""
    from src.domain.moment_cut import Contour
    from src.domain.moment_index import MOMENT_EVENT_OVERRIDES
    from src.domain.moment_vocabulary import MODE_DIMENSION
    files, updated = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
    tree = moment_tree(files, updated, None)
    named = {(kind, path) for by_type in MOMENT_EVENT_OVERRIDES.values() for kind, paths in by_type.items()
             for path in paths}
    assert {"playbook/events/lesson-open_for_learning.md", "playbook/events/lesson-lapsed_for_learning.md"} <= {
        path for _, path in named}
    for kind, path in sorted(named):
        assert tree.get(path) is not None, path
        mode = next(iter(MODE_DIMENSION.groups.get(kind.value, ())), None)
        assert path in moment_tree(files, updated, [Contour(("Part",), kind, mode)]).files, (kind, path)


def test_the_whole_shipped_tree_loads_and_its_index_has_one_line_per_moment_without_how_to_doubling():
    files, updated = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
    moments = [p for p in files if p.startswith("moments/")]
    assert len(moments) == len(SHIPPED_MOMENTS)
    tree = moment_tree(files, updated)
    index = tree.files["playbook/moments/index.md"].text.splitlines()
    assert len(index) == len(moments)
    for line in index:
        assert "how to" not in line and "it applies when" not in line


def test_every_type_variant_of_an_event_is_in_the_shipped_tree():
    from src.domain.moment_index import MOMENT_EVENT_OVERRIDES
    files, updated = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
    tree = moment_tree(files, updated, None)
    paths = [p for by_type in MOMENT_EVENT_OVERRIDES.values() for entries in by_type.values() for p in entries]
    assert paths and all(tree.get(path) is not None for path in paths)


def test_a_learning_slice_serves_its_own_event_texts_and_not_the_managers():
    from src.domain.moment_cut import Contour
    from src.domain.moment_vocabulary import ContourType
    files, updated = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
    learning = moment_tree(files, updated, [Contour(("Lessons",), ContourType.LEARNING, "learning-words")]).files
    goal = moment_tree(files, updated, [Contour(("Garden shed",), ContourType.GOAL)]).files
    own = {"playbook/events/project-opened_for_learning.md", "playbook/events/after-fold_for_learning.md",
           "playbook/moments/back-after-pause_by_owner-message_for_learning.md"}
    general = {"playbook/events/project-opened.md", "playbook/events/after-fold.md", "playbook/events/owner-returns.md"}
    assert own <= learning.keys() and not general & learning.keys()
    assert "playbook/events/worker-result.md" in learning and "playbook/events/specialist-answer.md" in learning
    assert general <= goal.keys() and not own & goal.keys()


def test_the_learning_event_texts_speak_of_no_team_lead_or_brief():
    files, _ = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
    for path in ("events/project-opened_for_learning.md", "events/after-fold_for_learning.md",
                 "moments/back-after-pause_by_owner-message_for_learning.md"):
        text = files[path].lower()
        assert "the team" not in text and "the lead" not in text and "chase" not in text, path
        assert "brief or standard" not in text and "done when" not in text, path


def test_the_lesson_cards_reach_a_learning_slice_only_and_follow_the_lesson_skill():
    """The two lesson events (owner 2026-12-17) are Learning's own: no other slice holds them. Each loads the lesson
    skill and closes with the lesson's sheet, the one close the skill knows."""
    from src.domain.moment_cut import Contour
    from src.domain.moment_vocabulary import ContourType
    files, updated = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
    cards = {"playbook/events/lesson-open_for_learning.md", "playbook/events/lesson-lapsed_for_learning.md"}
    learning = moment_tree(files, updated, [Contour(("Lessons",), ContourType.LEARNING, "learning-words")]).files
    goal = moment_tree(files, updated, [Contour(("Garden shed",), ContourType.GOAL)]).files
    assert cards <= learning.keys() and not cards & goal.keys()
    for path in cards:
        text = " ".join(learning[path].text.split())
        assert "load the lang-lesson skill with use_skill" in text and "send_sheet scope lesson" in text, path
    assert "with the same phrases" in " ".join(learning["playbook/events/lesson-lapsed_for_learning.md"].text.split())
