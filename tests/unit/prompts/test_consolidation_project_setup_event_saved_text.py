"""The consolidator's `project_setup_event` rule covers the frame of a saved project text too: the frame goes on past
the press line with the saved text quoted in full (`draft_event_frame` with `saved_text`), and the rule says that text
is part of the same discarded event, not the owner's words (it reaches a main-chat pair when the project lost its
channel between the save and its turn)."""
from src.domain.project_draft import ProjectDraftKind
from src.domain.project_draft_event import DraftEventResult, draft_event_frame
from tests.unit.prompts.test_consolidation_project_setup_event import _rule


def test_the_rule_names_the_saved_text_that_follows_a_project_texts_press_line():
    rule = _rule()
    assert ("When the proposal was a project text (<kind> rules or brief) and it was saved, or a module added or removed "
            "(<kind> attach or detach) and it was done, that USER part goes on inside its brackets after <result>") in rule
    assert "the text itself, quoted in full (the saved text, or the module's procedure)" in rule
    assert "not the owner speaking" in rule
    assert rule.index("goes on inside its brackets") < rule.index("DISCARD both")


def test_the_frame_it_describes_goes_on_inside_the_brackets_after_the_result():
    frame = draft_event_frame("slug0", "code0", ProjectDraftKind.RULES, DraftEventResult.DONE, "Keep it short.")
    head = "[System: project slug0 — the owner pressed Save on proposal code0 (rules): done\n"
    assert frame.startswith(head) and frame.endswith("\n'''\nKeep it short.\n''']")
