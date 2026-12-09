"""Smart's `awaiting_answers` tool: its declaration and a handler that never raises."""
from src.domain.llm import ToolCall
from src.infrastructure.project_awaiting_answers_tools import build_awaiting_answers_declaration, make_awaiting_answers_handler


def test_the_declaration_names_the_tool_its_two_askers_and_the_required_fields():
    decl = build_awaiting_answers_declaration()
    props = decl["parameters"]["properties"]
    assert decl["name"] == "awaiting_answers"
    assert props["asked"]["enum"] == ["owner", "async-call"]
    assert decl["parameters"]["required"] == ["asked", "question", "why"] and "check_on" in props


async def test_a_tool_error_line_is_a_failed_result_and_a_note_is_not():
    async def refuse(args):
        return "Tool error: nothing was recorded: x"

    async def accept(args):
        return "Tool note: recorded as A1"
    call = ToolCall(name="awaiting_answers", args={})
    assert (await make_awaiting_answers_handler(refuse)(call)).failed is True
    assert (await make_awaiting_answers_handler(accept)(call)).failed is False


async def test_an_exception_gives_the_pinned_error_line():
    async def boom(args):
        raise RuntimeError("down")
    result = await make_awaiting_answers_handler(boom)(ToolCall(name="awaiting_answers", args={}))
    assert result.failed is True
    assert result.result_str == "Tool error: nothing was recorded: the awaiting-answers list could not be written; try once more"
