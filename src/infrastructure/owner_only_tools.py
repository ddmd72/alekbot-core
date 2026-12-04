"""The answer of an owner-only local tool in a run the owner is not in (PROJECT_CHANNELS_RFC §5.3).

A project's requests share one cached prefix per generation, the tool list included, whoever runs them: the owner's
turn, a system run (creation, a module attach, a delivered external task), the keep-alive, a late answer. So in project
mode Smart declares its owner-only tools (`draft_skill`, `propose_project_text`) on every run, and a run without the
owner present (no `interactive_delivery`) serves them with this handler: it does nothing and says why, as a code-written
`Tool error:` line, so the model does not call the tool again in this run.

Public interface:
    owner_only_refusal(tool_name) -> LocalToolHandler
"""
from ..domain.llm import ToolCall
from ..utils.logger import logger
from .delegation_engine import LocalToolHandler, ToolResult


def owner_only_refusal(tool_name: str) -> LocalToolHandler:
    """A handler for `tool_name` that refuses every call: nothing is stored or sent."""

    async def handle(tool_call: ToolCall) -> ToolResult:
        logger.info("[owner_only_tools] %s refused: no owner in this run", tool_name)
        return ToolResult(
            name=tool_call.name,
            result_str=(
                f"Tool error: {tool_name} works only in a turn the owner is in, and this run was started by the "
                "system with no owner present, so nothing was done. Do not call it again in this run; if the change "
                "still matters, say so in your answer and it can be made in the owner's next turn."
            ),
            failed=True,
        )

    return handle
