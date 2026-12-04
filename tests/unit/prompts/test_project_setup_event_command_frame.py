"""The two tokens that read the turn after a project change also know the frame of a module attached by the owner's
`$project add` command (`command_event`): the consolidator's `project_setup_event` rule quotes that frame as the code
writes it and discards it like a press, and the fold's `whose_words` reads it as the owner's own act."""
from src.domain.project_draft import ProjectDraftKind
from src.domain.project_draft_event import DraftEventResult, draft_event_frame
from tests.support import prompt_vocabulary as pv
from tests.unit.prompts.test_consolidation_project_setup_event import _rule

FOLD = pv.ser.token_from_file(pv.token_path("OUTPUT_FORMAT_PROJECT_FOLD").read_text(encoding="utf-8"))["content"]


def test_the_consolidation_rule_quotes_the_command_frame_the_code_writes():
    frame = draft_event_frame("slug0", "code0", ProjectDraftKind.ATTACH, DraftEventResult.DONE,
                              command="`$project add module0`")
    shape = frame.replace("slug0", "<slug>").replace("module0", "<module>")
    rule = _rule()
    assert f"the USER part reads {shape}, going on with the module's procedure the same way." in rule
    assert rule.index(shape) < rule.index("DISCARD both")


def test_the_fold_reads_the_command_note_as_the_owners_own_decision():
    assert ("A note that says the owner ran a command records that command, which he typed himself: the change it "
            "names is his decision, in force, and nothing the agent said in the turn that answers the note is.") in FOLD
