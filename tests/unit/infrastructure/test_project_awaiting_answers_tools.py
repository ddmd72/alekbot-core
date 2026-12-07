"""Smart's `ask_log` tool: its declaration and a handler that never raises."""
from src.domain.llm import ToolCall
from src.infrastructure.project_ask_log_tools import build_ask_log_declaration, make_ask_log_handler


def test_the_declaration_names_the_tool_its_two_askers_and_the_required_fields():
    decl = build_ask_log_declaration()
    props = decl["parameters"]["properties"]
    assert decl["name"] == "ask_log"
    assert props["asked"]["enum"] == ["owner", "async-call"]
    assert decl["parameters"]["required"] == ["asked", "question", "why"] and "check_on" in props


async def test_a_tool_error_line_is_a_failed_result_and_a_note_is_not():
    async def refuse(args):
        return "Tool error: nothing was recorded: x"

    async def accept(args):
        return "Tool note: recorded as A1"
    call = ToolCall(name="ask_log", args={})
    assert (await make_ask_log_handler(refuse)(call)).failed is True
    assert (await make_ask_log_handler(accept)(call)).failed is False


async def test_an_exception_gives_the_pinned_error_line():
    async def boom(args):
        raise RuntimeError("down")
    result = await make_ask_log_handler(boom)(ToolCall(name="ask_log", args={}))
    assert result.failed is True
    assert result.result_str == "Tool error: nothing was recorded: the log could not be written; try once more"
