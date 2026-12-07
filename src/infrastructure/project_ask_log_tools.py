"""Smart's `ask_log` tool: records what the bot asked and waits on, in the project of the turn (bound by the caller,
never a model argument). It only adds; the fold sweeps.

Public interface:
    build_ask_log_declaration() -> dict
    make_ask_log_handler(record) -> LocalToolHandler
"""
from typing import Any, Awaitable, Callable, Dict, Mapping

from ..domain.llm import ToolCall
from ..domain.project_ask_log import Asked
from ..domain.project_ask_log_texts import (
    ASK_LOG_DESCRIPTION,
    ASK_LOG_TOOL,
    PARAM_DESCRIPTIONS,
    REASON_NOT_WRITTEN,
    refused,
)
from ..utils.logger import logger
from .delegation_engine import LocalToolHandler, ToolResult

RecordCall = Callable[[Mapping[str, Any]], Awaitable[str]]


def build_ask_log_declaration() -> Dict[str, Any]:
    return {
        "name": ASK_LOG_TOOL,
        "description": ASK_LOG_DESCRIPTION,
        "parameters": {
            "type": "object",
            "properties": {
                "asked": {"type": "string", "enum": [a.value for a in Asked],
                          "description": PARAM_DESCRIPTIONS["asked"]},
                "question": {"type": "string", "description": PARAM_DESCRIPTIONS["question"]},
                "why": {"type": "string", "description": PARAM_DESCRIPTIONS["why"]},
                "check_on": {"type": "string", "description": PARAM_DESCRIPTIONS["check_on"]},
            },
            "required": ["asked", "question", "why"],
        },
    }


def make_ask_log_handler(record: RecordCall) -> LocalToolHandler:
    """Built per execution: `record` binds the owner, the turn's project and the owner's zone. Never raises."""

    async def handle(tool_call: ToolCall) -> ToolResult:
        try:
            line = await record(tool_call.args or {})
        except Exception as e:
            logger.error("[ask_log] not recorded: %s: %s", type(e).__name__, e, exc_info=True)
            line = refused(REASON_NOT_WRITTEN)
        return ToolResult(name=tool_call.name, result_str=line, failed=line.startswith("Tool error:"))

    return handle
