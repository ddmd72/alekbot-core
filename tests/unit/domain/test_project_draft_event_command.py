"""A module the owner attaches with `$project add` gets the same turn as a saved attach proposal
(`domain.project_draft_event.command_event`): the command and its reply never enter the conversation, and the block's
procedure takes the module's agent text only at the next fold, so the frame quotes that text as in force for the rest of
the session. The frame and the turn's header name the command the owner typed, never a press of a proposal."""
from src.domain.project import AttachedModule
from src.domain.project_draft import ProjectDraftKind
from src.domain.project_draft_event import COMMAND_OUTCOME, DraftEventResult, command_event
from src.domain.project_draft_event_texts import render_event_header
from src.domain.project_prompt import own_text
from tests.support.project_draft_events import HERE, SLUG, USER
from tests.support.project_text_world import PACKAGES

LEARNING = AttachedModule(name="learning")
TOOLS = AttachedModule(name="catalogue", params={"kind": "tools"})
SOURCES = AttachedModule(name="catalogue", params={"kind": "sources"})
LEARNING_TEXT = PACKAGES.module_package("learning").agent_text
COMMAND = "`$project add learning`"


def _added(module: AttachedModule, before, code: str = "n1", command: str = COMMAND):
    return command_event(USER, code, SLUG, HERE, module, before, command, "Module `learning` is attached.", PACKAGES)


def test_an_added_module_quotes_its_procedure_under_a_line_that_names_the_command():
    event = _added(LEARNING, [TOOLS])
    assert (event.kind, event.result, event.outcome, event.channel) == (
        ProjectDraftKind.ATTACH, DraftEventResult.DONE, COMMAND_OUTCOME, HERE)
    assert (event.module, event.module_text, event.command) == ("learning", LEARNING_TEXT, COMMAND)
    assert event.changes == [f"Module learning is attached to project {SLUG}."]
    frame = event.frame()
    assert frame.startswith(f"[System: project {SLUG} — the owner ran the command {COMMAND}: done\n")
    assert "pressed Save" not in frame
    assert "The procedure module learning adds to this project is quoted below" in frame
    assert frame.endswith(f"\n'''\n{own_text(LEARNING_TEXT)}\n''']")


def test_a_module_whose_name_is_already_there_adds_no_procedure_and_the_line_still_names_the_command():
    event = _added(SOURCES, [TOOLS], command="`$project add catalogue:kind=sources`")
    assert (event.module, event.module_text) == ("", None)
    assert event.frame() == (f"[System: project {SLUG} — the owner ran the command "
                             f"`$project add catalogue:kind=sources`: done]")


def test_each_command_is_its_own_event_by_its_code():
    assert _added(LEARNING, [], code="n1").key != _added(LEARNING, [], code="n2").key


def test_the_header_of_a_commands_turn_names_the_command_and_no_proposal():
    header = render_event_header(ProjectDraftKind.ATTACH, SLUG, "n1", DraftEventResult.DONE, COMMAND)
    assert f"The owner has just run the command {COMMAND} in this channel" in header
    assert "a command and its reply never enter this conversation" in header
    assert "His command made this one change and nothing more." in header
    assert "proposal n1" not in header and "pressed Save" not in header
    pressed = render_event_header(ProjectDraftKind.ATTACH, SLUG, "n1", DraftEventResult.DONE)
    assert "pressed Save on proposal n1" in pressed


# ------------------------------------------------------------------------------------------------ `$project mode`

from src.domain.project_draft_event import mode_command_event  # noqa: E402


def test_a_mode_command_event_names_the_command_and_both_modes_in_its_lines_and_frame():
    event = mode_command_event(USER, "n1", SLUG, HERE, "goal-dispatcher", "goal-shaping",
                               "`$project mode goal-dispatcher`", "Project now runs in mode.")
    assert (event.kind, event.result, event.outcome, event.channel) == (
        ProjectDraftKind.MODE, DraftEventResult.DONE, COMMAND_OUTCOME, HERE)
    assert (event.mode, event.previous_mode) == ("goal-dispatcher", "goal-shaping")
    assert "now runs in mode goal-dispatcher" in event.changes[0] and "instead of goal-shaping" in event.changes[0]
    frame = event.frame()
    assert frame.startswith(f"[System: project {SLUG} — the owner ran the command `$project mode goal-dispatcher`: done")
    assert "mode is now goal-dispatcher" in frame and "before it was goal-shaping" in frame
    # A first mode is said in its own words, never as a mode named "none" (RFC D19 texts per value).
    first = mode_command_event(USER, "n2", SLUG, HERE, "goal-shaping", None, "c", "r").frame()
    assert "; it had no mode before." in first and "before it was" not in first



# ------------------------------------------------------------------------------------------------ mode texts per value

def test_a_mode_set_on_a_project_without_one_says_so_and_never_names_a_mode_none():
    first = mode_command_event(USER, "n3", SLUG, HERE, "goal-shaping", None, "`$project mode goal-shaping`", "r")
    changed = mode_command_event(USER, "n4", SLUG, HERE, "goal-engineer", "goal-shaping",
                                 "`$project mode goal-engineer`", "r")
    assert "it had no mode before" in first.frame() and "shows no mode" in first.frame()
    assert "where it had no mode before" in first.changes[0]
    assert "had no mode" not in changed.frame() and "had no mode" not in changed.changes[0]
    for event in (first, changed):
        assert "was none" not in event.frame() and "instead of none" not in event.changes[0]
        assert "until a later note like this one names another" in event.frame()
