"""The moment playbook's filesystem loader and the shipped tree (`src/skills/playbook_moments/`)."""
import os
from collections import Counter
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
    # the learning type's cards whose moment code counts
    "check-came-out-worse_by_code-signal_for_learning-or-learning-assessment",
    "choosing-the-last-task_by_code-signal_for_learning",
    "choosing-the-theme_by_code-signal_for_learning",
    "daily-words-in-a-new-dress_by_code-signal_for_learning",
    "day-passed-no-word_by_code-signal_for_learning",
    "first-weeks-over_by_code-signal_for_learning",
    "form-does-not-come_by_code-signal_for_learning",
    "homework-waits_by_code-signal_for_learning",
    "knows-it-only-there_by_code-signal_for_learning",
    "homework-not-set_by_lesson-state_for_learning",
    "lesson-begins_by_code-signal_for_learning",
    "lesson-ends_by_code-signal_for_learning",
    "lesson-offer_by_code-signal_for_learning",
    "life-goes-quiet_by_code-signal_for_learning",
    "long-unseen_by_code-signal_for_learning",
    "looking-back-together_by_code-signal_for_learning",
    "main-thing-untried_by_lesson-state_for_learning",
    "message-lands-in-unfinished-talk_by_day-message_for_learning",
    "mistake-only-in-the-transcript_by_code-signal_for_learning-or-learning-assessment",
    "more-plan-than-lesson_by_lesson-state_for_learning",
    "needs-less-help-than-before_by_code-signal_for_learning",
    "new-form-begins_by_code-signal_for_learning",
    "new-words-begin_by_code-signal_for_learning",
    "no-gain-for-weeks_by_code-signal_for_learning-or-learning-assessment",
    "nothing-due-today_by_code-signal_for_learning",
    "now-right-now-wrong_by_code-signal_for_learning",
    "nudge-unanswered_by_code-signal_for_learning",
    "part-over-its-turns_by_lesson-state_for_learning",
    "plans-question-open_by_lesson-state_for_learning",
    "put-off-has-its-place_by_lesson-state_for_learning",
    "real-talk-ahead_by_code-signal_for_learning",
    "rhythm-not-agreed_by_code-signal_for_learning",
    "right-on-paper-not-in-speech_by_code-signal_for_learning",
    "scene-has-given_by_lesson-state_for_learning",
    "shown-and-not-needed_by_lesson-state_for_learning",
    "sound-stays-wrong_by_code-signal_for_learning",
    "stuck-at-getting-by_by_code-signal_for_learning",
    "time-to-judge_by_code-signal_for_learning-or-learning-assessment",
    "unit-managed_by_code-signal_for_learning",
    "unit-opens_by_code-signal_for_learning",
    "unit-task-failed_by_code-signal_for_learning",
    "word-keeps-failing_by_code-signal_for_learning",
    "words-but-no-lessons_by_code-signal_for_learning",
    "writes-but-does-not-speak_by_code-signal_for_learning",
)
# Learning's cards on the learner's message (each named `<moment>_by_owner-message_for_learning`), by the list each names.
LISTED_MOMENTS = {
    "learner": """
        afraid-of-mistakes announces-break another-course-beside another-language-around-them answers-shrink
        asks-about-language asks-for-a-list asks-for-an-area asks-if-right-during-a-check asks-progress
        asks-something-else asks-their-level asks-what-a-word-means asks-what-to-watch asks-what-you-are
        avoids-people back-after-days back-after-weeks bad-at-languages brings-material call-overtakes-a-question
        call-went-badly cannot-follow-natives cannot-keep-up comes-for-company compares-with-others curt-or-blunt
        disputes does-not-follow does-not-want-to-be-tested everything-is-fine exam-asked expects-too-fast
        explain-first-or-try-first far-above-their-level first-call-after-a-pause first-message
        freezes-at-the-samples glad goal-changed goal-reached goal-too-vague halting-speech heap-of-words
        heavy-life-event homework-not-done hurt i-knew-that-one irritated just-wants-to-talk
        knows-the-rule-does-not-use-it leans-on-you leaves-choice-to-you leaving-for-good letter-to-understand
        little-of-the-language-around little-time lost-the-spark not-understood-by-people nothing-of-their-own
        one-skill-lags-behind outside-result-differs papers-ask-for-a-level paperwork-to-do
        people-here-speak-differently picks-up-after-breaking-off practice-feels-like-failing prepared-words-unused
        puts-off-speaking refuses-task reminders-annoy run-of-days-broken same-situation-comes-round
        says-all-is-forgotten says-and-shows-differ says-impossible says-too-much-new situation-ahead situation-eve
        situation-went-badly situation-went-well some-day-soon spoke-a-lot-meanwhile started-before sudden-leap
        sure-of-it-tonight teases-or-rude tells-news text-to-send they-switched-language time-changes tired-goes-on
        turns-down-your-language unsure wants-a-script wants-another-method wants-every-mistake
        wants-fewer-corrections wants-much-more wants-no-accent wants-to-learn-now wants-to-start-at-once
        wants-to-stop word-from-life words-piled-up write-it-for-me you-forgot your-voice-is-tiresome
    """,
    "answer": """
        already-theirs answers-by-voice first-corrections first-lessons-back first-time-on-its-own form-wrong
        half-right hole-far-below-their-level hole-in-the-sentence looks-like-their-own-word many-mistakes
        means-something-else mends-it-alone misread missed-again mistake-in-live-talk mixes-two-words
        new-form-spreads no-way-in part-left-out reached-too-far ready-made-phrase right-but-nobody-says-it
        right-elsewhere-not-here right-where-two-answers-were-possible round-answers-in said-by-heart
        same-mistake-days-later scene-is-over slip slips-of-typing-and-accents stays-in-own-language
        text-above-their-level thanks-no-retry their-language-shows-through unclear-meaning went-round
        wrong-one-of-two wrong-partner-again wrong-tone
    """,
    "tutor": """
        broke-down-on-something-harder claims-more-than-shown dictates gave-it-away needed-what-was-not-given
        one-kind-too-long passed-over praise-on-everything same-help-again third-try too-easy too-much-at-once
        you-do-the-talking your-own-mistake
    """,
    "lesson": """
        most-new-words-gone old-topic-returns placed-wrong talk-has-wandered their-language-helps-here
    """,
}
# Learning's cards that only the day's message can make true: no title, so no learner's message asks about them. The
# first is no fact of code either, so it has no list.
UNFINISHED_TALK = "message-lands-in-unfinished-talk_by_day-message_for_learning"
OF_THE_DAY = {UNFINISHED_TALK, *(f"{kind}_by_code-signal_for_learning" for kind in (
    "nudge-unanswered", "daily-words-in-a-new-dress", "nothing-due-today", "lesson-offer"))}
# How the name of a card goes on that serves an assessment too, and those of the learner's message that do.
ALSO = "-or-learning-assessment"
SAID_IN_ASSESSMENT = frozenset("""
    freezes-at-the-samples asks-if-right-during-a-check does-not-want-to-be-tested first-message wants-to-start-at-once
    started-before says-and-shows-differ goal-too-vague asks-their-level outside-result-differs puts-off-speaking
    spoke-a-lot-meanwhile sudden-leap unclear-meaning misread part-left-out went-round ready-made-phrase
    right-where-two-answers-were-possible answers-by-voice slips-of-typing-and-accents broke-down-on-something-harder
    claims-more-than-shown placed-wrong
""".split())
SHIPPED_EVENTS = (
    "events/worker-result.md", "events/specialist-answer.md", "events/after-fold.md",
    # the run-start event cards (owner 2026-12-07)
    "events/project-opened.md", "events/owner-returns.md", "events/many-items.md",
    # Learning's own, one for each run a course starts for one moment
    "events/week-of-silence_for_learning-or-learning-assessment.md", "events/long-pause-note_for_learning-or-learning-assessment.md",
    "events/the-agreed-day-back_for_learning-or-learning-assessment.md", "events/call-report-in_for_learning-or-learning-assessment.md",
)


def _shipped_lists():
    """The list of each listed card the shipped tree must hold: file path -> list. Learning's cards that no message of the
    learner's names stand in `SHIPPED_MOMENTS` by name, and each names `lesson`, but for `UNFINISHED_TALK`."""
    said = {f"moments/{name}_by_owner-message_for_learning{ALSO if name in SAID_IN_ASSESSMENT else ''}.md": card_list
            for card_list, names in LISTED_MOMENTS.items() for name in names.split()}
    lesson = {f"moments/{name}.md": "lesson" for name in SHIPPED_MOMENTS if name.removesuffix(ALSO).endswith("_for_learning")
              and name != UNFINISHED_TALK}
    return {**said, **lesson}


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
    lists = _shipped_lists()
    assert set(files) == {f"moments/{name}.md" for name in SHIPPED_MOMENTS} | set(lists) | set(SHIPPED_EVENTS)
    for path, text in files.items():
        lines = text.split("\n")
        # Every moment is ranked, a code-signal card included (U3 rework: its card is an ordinary chain of the table).
        # Title (the listed cards but those of the day), then When, then Rank (moments), then List (the listed cards, each its own), then Added
        # (the added cards, named in a test of their own), blank. A card that only a ranking by titles reaches may have no Rank.
        head = lines.index("")
        by_title_alone = path in lists and path.replace(ALSO, "").endswith(("_by_owner-message_for_learning.md", "_by_lesson-state_for_learning.md"))
        ranked = path.startswith("moments/") and (not by_title_alone or lines[2].startswith("Rank: "))
        assert [line.split(": ")[0] for line in lines[:head]] == [
            *(["Title"] if path in lists and path[len("moments/"):-len(".md")] not in OF_THE_DAY else []), "When", *(["Rank"] if ranked else []), *(["List"] if path in lists else []),
            *(["Added"] if lines[head - 1].startswith("Added: ") else [])], path
        assert [line for line in lines if line.startswith("List:")] == (
            [f"List: {lists[path]}"] if path in lists else []), path
        assert lines[head] == "" and lines[head + 1].strip(), path
        assert not any(line.startswith("# ") for line in lines), path      # no title line


def test_every_event_pointer_is_in_the_shipped_tree():
    files, updated = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
    tree = moment_tree(files, updated, None)
    for paths in MOMENT_EVENT_POINTERS.values():
        assert all(tree.get(path) is not None for path in paths)


def test_every_type_variant_of_an_event_is_in_the_shipped_tree_and_in_its_types_slice():
    """`MOMENT_EVENT_OVERRIDES` names each type's own entries of an event (none since P5b1): a missing file would fail
    the pilot at startup, and one the type's slice drops would never reach its runs."""
    from src.domain.moment_cut import Contour
    from src.domain.moment_index import MOMENT_EVENT_OVERRIDES
    from src.domain.moment_vocabulary import MODE_DIMENSION
    files, updated = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
    tree = moment_tree(files, updated, None)
    named = {(kind, path) for by_type in MOMENT_EVENT_OVERRIDES.values() for kind, paths in by_type.items()
             for path in paths}
    for kind, path in sorted(named):
        assert tree.get(path) is not None, path
        mode = next(iter(MODE_DIMENSION.groups.get(kind.value, ())), None)
        assert path in moment_tree(files, updated, [Contour(("Part",), kind, mode)]).files, (kind, path)


def test_the_whole_shipped_tree_loads_and_its_index_has_one_line_per_moment_without_how_to_doubling():
    files, updated = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
    moments = [p for p in files if p.startswith("moments/")]
    assert len(moments) == len(SHIPPED_MOMENTS) + sum(len(names.split()) for names in LISTED_MOMENTS.values())
    tree = moment_tree(files, updated)
    index = tree.files["playbook/moments/index.md"].text.splitlines()
    assert len(index) == len(moments)
    for line in index:
        assert "how to" not in line and "it applies when" not in line


def test_a_learning_slice_serves_its_own_event_texts_without_a_managers_and_a_goals_slice_the_general_ones_alone():
    from src.domain.moment_cut import Contour
    from src.domain.moment_vocabulary import ContourType
    files, updated = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
    learning = moment_tree(files, updated, [Contour(("Lessons",), ContourType.LEARNING, "learning-words")]).files
    goal = moment_tree(files, updated, [Contour(("Garden shed",), ContourType.GOAL)]).files
    general, own = ({f"playbook/{p}" for p in SHIPPED_EVENTS if ("_for_" in p) is typed} for typed in (False, True))
    silenced = {f"playbook/events/{name}.md" for name in ("project-opened", "owner-returns", "worker-result", "after-fold")}

    def events(served):
        return {p for p in served if p.startswith("playbook/events/")} - {"playbook/events/index.md"}
    assert events(goal) == general and events(learning) == (general - silenced) | own


# --- Learning's cards: the listed ones, and every other project without them ------------------------------------------

def test_every_shipped_learning_card_but_the_days_has_a_title_and_names_the_list_of_what_it_is_about():
    from src.domain.moment_playbook import MOMENT_LISTS, load_moment_playbook
    files, _ = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
    learning = [m for m in load_moment_playbook(files).tables["moments"] if m.tag.removesuffix(ALSO).endswith("_for_learning")]
    listed = [m for m in learning if m.card_list is not None]
    assert {m.card_list for m in listed} == set(MOMENT_LISTS)
    # Every card has its list, and what is not told by the learner's message is about where the lesson and the course stand.
    assert {m.tag for m in learning if m.title is None} == OF_THE_DAY
    assert {m.tag for m in learning if m.card_list is None} == {UNFINISHED_TALK}
    assert {m.card_list for m in listed if m.name.input.values != {"owner-message"}} == {"lesson"}
    assert {value for m in learning for value in m.name.input.values} == {
        "owner-message", "code-signal", "lesson-state", "day-message"}
    # What a run without the learner's message brings is ranked by its long condition.
    assert all(m.rank for m in learning if m.name.input.values & {"code-signal", "day-message"})
    # No header line is for the bot: what it is served starts with When and goes straight on to the text.
    assert not [m.tag for m in learning if any(line.startswith(("Title:", "List:", "Rank:", "Added:"))
                                             for line in m.text.splitlines())]


def test_no_other_type_of_project_can_meet_a_listed_card():
    from src.domain.moment_cut import Contour, cut
    from src.domain.moment_playbook import load_moment_playbook as parse
    from src.domain.moment_vocabulary import ContourType
    files, updated = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
    whole = parse(files)
    listed = {m.path for m in whole.tables["moments"] if m.card_list is not None}
    without = {path: text for path, text in files.items() if f"playbook/{path}" not in listed}
    assert len(files) - len(without) == len(listed) > 0
    contours = [Contour(("House repairs",), ContourType.GOAL, "goal-dispatcher"),
                Contour(("Household",), ContourType.AREA, "area-standard")]
    for value in ("owner-message", "checkpoint-due", "web-search", "code-signal"):
        assert cut(whole, "moments", contours, value) == cut(parse(without), "moments", contours, value)
    assert moment_tree(files, updated, contours).files == moment_tree(without, updated, contours).files


def test_the_cards_of_where_the_lesson_and_the_course_stand_name_the_list_placed_beside_the_others():
    from src.composition.playbook_pilot_setup import _FALLBACK_LIST_CUTOFF, _LIST_CUTOFF
    from src.domain.moment_playbook import load_moment_playbook
    files, _ = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
    moments = load_moment_playbook(files).tables["moments"]
    lesson = [m for m in moments if m.card_list == "lesson"]
    assert all(m.tag.removesuffix(ALSO).endswith("_for_learning") for m in lesson)
    assert Counter(value for m in lesson for value in m.name.input.values) == {
        "code-signal": 35, "lesson-state": 8, "owner-message": len(LISTED_MOMENTS["lesson"].split())}
    assert {m.tag for m in moments if m.name.input.values == {"code-signal"}} <= {m.tag for m in lesson}
    assert _LIST_CUTOFF.beside == _FALLBACK_LIST_CUTOFF.beside == {"lesson"}


def test_the_shipped_added_cards_and_what_the_bot_is_told_of_each():
    from src.domain.moment_playbook import load_moment_playbook as parse
    files, updated = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
    added = {m.tag: (m.card_list, m.added) for m in parse(files).tables["moments"] if m.added is not None}
    assert added == {"slips-of-typing-and-accents_by_owner-message_for_learning-or-learning-assessment": ("answer", "There were typing slips.")}
    assert not [f.path for f in moment_tree(files, updated).files.values()
                if any(line.startswith(("Title:", "Added:")) for line in f.text.splitlines())]
