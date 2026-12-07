import logging

import pytest

from src.domain.llm import ToolCall
from src.domain.result_nature import ResultNature
from src.domain.run_inputs import InputShape
from src.infrastructure import playbook_tool_inputs as mod
from src.infrastructure.agent_manifest import ALL_DESCRIPTORS, Intent
from src.infrastructure.delegation_engine import ToolResult
from src.infrastructure.playbook_tool_inputs import result_natures_by_intent, tool_result_piece

DECLARED = result_natures_by_intent(ALL_DESCRIPTORS)
ANSWER = "Roofing felt 10 m² ships in 3 days."
NOTES = "projects/garden-shed/files/notes.md"


def _delegate(intent, text=ANSWER, **kw):
    call = ToolCall(name="delegate_to_specialist", args={"intent": intent, "query": "q"})
    return tool_result_piece(call, ToolResult(name="delegate_to_specialist", result_str=text, **kw), DECLARED)


def _ws(args, text="Felt: 10 m²."):
    return tool_result_piece(ToolCall(name="workspace", args=args), ToolResult(name="workspace", result_str=text),
                             DECLARED)


@pytest.mark.parametrize("intent,value", [
    (Intent.SEARCH_WEB, "web-search"), (Intent.FETCH_URL, "web-search"), (Intent.MAPS_QUERY, "web-search"),
    (Intent.OPEN_FILE, "file-read"), (Intent.OPEN_EMAIL_ATTACHMENT, "file-read"),
    (Intent.SEARCH_MEMORY, "specialist-answer"), (Intent.WORK_WITH_DRIVE_FILES, "specialist-answer"),
])
def test_declared_nature_gives_its_value(intent, value):
    piece = _delegate(intent)
    assert piece is not None and piece.shape is InputShape.TOOL_RESULT
    assert piece.value == value and piece.text == ANSWER


@pytest.mark.parametrize("intent", [Intent.CREATE_PDF, Intent.COMPUTE_MATH, Intent.MANAGE_SELF_REMINDERS,
                                    Intent.MANAGE_PROJECT, Intent.USER_GUIDE, Intent.DELETE_FILE])
def test_action_done_is_no_input(intent):
    assert DECLARED[intent] is ResultNature.ACTION_DONE
    assert _delegate(intent) is None


def test_failed_async_and_blank_give_none():
    assert _delegate(Intent.SEARCH_WEB, failed=True) is None
    assert _delegate(Intent.SEARCH_WEB, async_intent=Intent.SEARCH_WEB) is None
    assert _delegate(Intent.SEARCH_WEB, text="  \n") is None


def test_undeclared_intent_is_none_and_one_error(caplog):
    mod._UNDECLARED_LOGGED.clear()
    with caplog.at_level(logging.ERROR):
        assert _delegate("made_up_intent") is None
        assert _delegate("made_up_intent") is None
    assert sum("made_up_intent" in r.getMessage() for r in caplog.records) <= 1
    assert "made_up_intent" in mod._UNDECLARED_LOGGED


@pytest.mark.parametrize("path,value", [
    ("scratch/inbox/shed-felt-report.md", "worker-result"),
    (NOTES, "file-read"),
])
def test_workspace_view_of_a_file(path, value):
    piece = _ws({"command": "view", "path": path})
    assert piece is not None and piece.value == value


@pytest.mark.parametrize("args", [
    {"command": "view", "path": "playbook/moments/a.md"},
    {"command": "view", "path": "projects/garden-shed/"},
    {"command": "view", "path": "projects"},
    {"command": "view", "path": ""},
    {"command": "view", "path": "drive:x:1"},
    {"command": "grep", "path": NOTES},
    {"command": "create", "path": NOTES},
])
def test_workspace_other_is_none(args):
    assert _ws(args) is None


def test_workspace_failed_is_none():
    call = ToolCall(name="workspace", args={"command": "view", "path": NOTES})
    assert tool_result_piece(call, ToolResult(name="workspace", result_str="x", failed=True), DECLARED) is None


def test_other_tool_is_none():
    call = ToolCall(name="use_skill", args={})
    assert tool_result_piece(call, ToolResult(name="use_skill", result_str="x"), DECLARED) is None


# -- owner, 2026-12-07: lookups for the bot's own reference and its own writes are no ranking input --------------------

@pytest.mark.parametrize("intent,nature", [
    (Intent.SEARCH_MEMORY, ResultNature.REFERENCE),
    (Intent.MAPS_QUERY, ResultNature.REFERENCE),
    (Intent.MANAGE_USER_TASKS, ResultNature.ACTION_DONE),
    (Intent.WORK_WITH_EXTERNAL_TASKS, ResultNature.ACTION_DONE),
])
def test_reference_lookups_and_the_bots_own_lists_are_no_input(intent, nature):
    assert DECLARED[intent] is nature
    assert _delegate(intent, "Roofing felt: the shed roof needs 10 m², ordered on Monday.") is None


@pytest.mark.parametrize("path", [NOTES, "projects/garden-shed/state.md", "scratch/felt-notes.md", "scratch/inbox/"])
def test_a_view_of_the_projects_own_files_is_no_input(path):
    assert _ws({"command": "view", "path": path}) is None


@pytest.mark.parametrize("path", ["scratch/inbox/shed-felt-report.md", "scratch/inbox/garden-shed/offer.md"])
def test_a_view_of_an_outside_written_file_is_a_worker_result(path):
    piece = _ws({"command": "view", "path": path}, text="Roofing felt: 4 offers.")
    assert piece is not None and (piece.value, piece.text) == ("worker-result", "Roofing felt: 4 offers.")


def test_file_content_is_still_an_input_of_the_file_openers():
    assert {i for i, n in DECLARED.items() if n is ResultNature.FILE_CONTENT} == {
        Intent.OPEN_FILE, Intent.OPEN_EMAIL_ATTACHMENT}
