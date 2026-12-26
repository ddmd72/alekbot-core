"""The record tools name their lists as text arguments (decisions/claude_list_arguments_as_text.md), and their
handlers say what became of text that did not read."""
import pytest

from src.domain.coaching.coaching_tool_texts import RECORDS_NOT_JSON
from src.domain.coaching_types.learning import learner_record_texts as texts
from src.domain.llm import ToolCall
from src.infrastructure.coaching.coaching_tool import build_coaching_declaration, make_coaching_handler
from src.infrastructure.coaching_types.learning.learner_tool import (build_learner_record_declaration,
                                                                     make_learner_record_handler)
from src.infrastructure.delegation_engine import ToolResult
from tests.unit.coaching.write_world import World
from tests.unit.coaching_types.learning.test_learner_tool import _learning_registries, _with_a_lesson
from tests.unit.coaching_types.learning.test_learning_records import LEARNING

_BROKEN = '[{"kind": "word", "word": "хліб"'


def test_the_record_tools_name_their_lists_and_nothing_else():
    assert build_learner_record_declaration(_learning_registries())["text_arguments"] == ["records"]
    course, _ = _with_a_lesson()
    assert course["text_arguments"] == ["records", "evidence", "lesson_plan", "call_sheet"]
    assert build_coaching_declaration(LEARNING)["text_arguments"] == ["records"]


async def _no_write(tool_call):
    raise AssertionError("nothing is written")


async def test_learner_records_that_did_not_read_are_refused_as_no_json():
    handler = make_learner_record_handler(_no_write, None)
    result = await handler(ToolCall(name="learner_record", args={"records": _BROKEN}))
    assert result.failed
    assert result.result_str == f"Tool note: nothing was written: {texts.REASON_RECORDS_NOT_JSON}."


@pytest.mark.parametrize("name", ["evidence", "lesson_plan"])
async def test_a_lessons_list_that_did_not_read_is_said_beside_the_desks_answer(name):
    async def desk(tool_call):
        return ToolResult(name=tool_call.name, result_str="Tool note: the lesson is as it was.")

    handler = make_learner_record_handler(desk, None)
    result = await handler(ToolCall(name="learner_record", args={"op": "lesson", name: _BROKEN}))
    assert result.failed
    assert result.result_str == f"Tool note: the lesson is as it was.\n{texts.argument_not_json(name)}"


async def test_a_lesson_whose_lists_were_read_is_answered_by_the_desk_alone():
    async def desk(tool_call):
        return ToolResult(name=tool_call.name, result_str="Tool note: done.")

    handler = make_learner_record_handler(desk, None)
    result = await handler(ToolCall(name="learner_record", args={
        "op": "lesson", "evidence": [{"kind": "x"}], "lesson_plan": ""}))
    assert not result.failed and result.result_str == "Tool note: done."


async def test_coaching_records_that_did_not_read_write_nothing_and_say_so(kit_db):
    world = World(kit_db)
    handler = make_coaching_handler(lambda args: world.writes.write(world.run("t-1"), args))
    result = await handler(ToolCall(name="coaching", args={"step": "intake", "records": _BROKEN}))
    assert result.failed
    assert result.result_str == f"Tool error: nothing was written: {RECORDS_NOT_JSON}."
    assert world.values() == {}
