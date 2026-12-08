"""Which tool results of a project run are decision inputs of the ranking.

A tool result is an input when the bot has to decide something from it. A specialist's result says what it is through
the registry (`AgentDescriptor.result_nature`, one value per intent); the ranking's own map
(`domain/ranking_result_inputs`) says which natures are inputs. This module holds no intent list of its own. The
workspace tool is a tool, not an intent, and keeps a path rule: a viewed file is an input only when an outside job
wrote it (the inbox: a worker's result, inbox material), as `worker-result`. The project's own files are the bot's own
record, not news (owner, 2026-12-07), and the playbook is never an input.
"""
from __future__ import annotations

from typing import Iterable, Mapping, Optional, Set

from ..domain.exceptions import WorkspaceRefused
from ..domain.llm import ToolCall
from ..domain.playbook import is_playbook_path
from ..domain.ranking_result_inputs import input_value_of
from ..domain.result_nature import ResultNature
from ..domain.run_inputs import RunInput, tool_result_input
from ..domain.workspace import WORKSPACE_TOOL, is_outside_written, parse_workspace_path
from ..utils.logger import logger
from .agent_registry import AgentDescriptor
from .delegation_engine import DELEGATE_TOOL_NAME, ToolResult

_UNDECLARED_LOGGED: Set[str] = set()


def result_natures_by_intent(descriptors: Iterable[AgentDescriptor]) -> Mapping[str, ResultNature]:
    """The intent -> result nature mapping the descriptors declare, built once."""
    declared: dict[str, ResultNature] = {}
    for descriptor in descriptors:
        declared.update(descriptor.result_nature)
    return declared


def is_answer(tool_result: ToolResult) -> bool:
    """Whether a tool result carries an answer of this run: not a failure (a refusal, an error, a timeout), not the
    acknowledgement of a job that answers in a later run (`async_intent`), not blank text."""
    return not (tool_result.failed or tool_result.async_intent or not tool_result.result_str.strip())


def tool_result_piece(tool_call: ToolCall, tool_result: ToolResult,
                      declared: Mapping[str, ResultNature]) -> Optional[RunInput]:
    """The input a tool result is, or None when it is not one (no answer: `is_answer`; a result that is mechanical,
    a tool whose result is the bot's own receipt)."""
    if not is_answer(tool_result):
        return None
    if tool_call.name == DELEGATE_TOOL_NAME:
        return _delegated_piece(tool_call, tool_result, declared)
    if tool_call.name == WORKSPACE_TOOL:
        return _workspace_piece(tool_call, tool_result)
    return None


def _delegated_piece(tool_call: ToolCall, tool_result: ToolResult,
                     declared: Mapping[str, ResultNature]) -> Optional[RunInput]:
    intent = str(tool_call.args.get("intent") or "")
    nature = declared.get(intent)
    if nature is None:
        if intent not in _UNDECLARED_LOGGED:
            _UNDECLARED_LOGGED.add(intent)
            logger.error(f"[PlaybookToolInputs] intent {intent!r} declares no result_nature; its result is no input")
        return None
    value = input_value_of(nature)
    return None if value is None else tool_result_input(value, tool_result.result_str)


def _workspace_piece(tool_call: ToolCall, tool_result: ToolResult) -> Optional[RunInput]:
    if str(tool_call.args.get("command") or "").strip() != "view":
        return None
    try:
        path = parse_workspace_path(tool_call.args.get("path"), allow_folder=True)
    except WorkspaceRefused:
        return None
    if not path or path.endswith("/") or is_playbook_path(path) or not is_outside_written(path):
        return None
    return tool_result_input("worker-result", tool_result.result_str)
