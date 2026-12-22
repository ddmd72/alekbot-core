"""Smart's record tools in a project run (decision `project_catalogue_tool.md`): `catalogue` writes the project's
catalogues, `learning` Learning's review and mistakes files. The model gives what the record is about; code builds the
line (`domain/project_catalogue_write.py`) and `WorkspaceService.catalogue_record` writes it. A Learning project's own
`learner_record` is the type's tool (`infrastructure/coaching_types/learning/learner_tool.py`, COACHING_PLATFORM_RFC
§6.2 row 18), written through the record handler below.

The declarations are built from the registries of the project's composed template (`ProjectPromptContext.registries`):
`catalogue` names this project's kinds and takes the union of their own fields, each parameter saying which kinds use
it; `learning` takes the fixed meaning fields of the two Learning files. The project and the owner's day are bound by
the caller, never model arguments.

A record call shares the run's `WorkspaceSession` lock with the `workspace` tool (`infrastructure/workspace_tools.py`):
the lock is the first await of every call and wakes waiters in order, so a copy and its record emitted in one response
land in the order the model wrote them. The write runs as a shielded task that releases the lock itself, as a workspace
mutation does, so a cancelled turn never leaves a record half written.

Public interface:
    record_tool_declarations(registries) -> List[dict]
    build_catalogue_declaration(registries) -> Optional[dict]
    build_learning_declaration(registries) -> Optional[dict]
    make_record_handler(record, session) -> LocalToolHandler
"""
import asyncio
from typing import Any, Awaitable, Callable, Dict, List, Mapping, Optional, Sequence

from ..domain.llm import ToolCall
from ..domain.project_catalogue_texts import (
    CATALOGUE_DESCRIPTION,
    CATALOGUE_PARAMS,
    CATALOGUE_TOOL,
    LEARNING_DESCRIPTION,
    LEARNING_PARAMS,
    LEARNING_TOOL,
    REASON_UNAVAILABLE,
    kind_field_description,
    refused,
)
from ..domain.project_catalogue_write import field_form, kind_of, model_fields, tool_registries
from ..domain.project_template import FieldSpec, LedgerFile, RegistryRole
from ..domain.workspace import WorkspaceResult
from ..utils.logger import logger
from .delegation_engine import LocalToolHandler, ToolResult
from .workspace_tools import WorkspaceSession

# A record call: (tool name, arguments) -> the write's result; the caller binds the user, the project and the day.
RecordCall = Callable[[str, Mapping[str, Any]], Awaitable[WorkspaceResult]]

_OPS = ["add", "update"]
_CATALOGUE_BASE = ("name", "aliases", "description")


def _string(description: str, enum: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    prop: Dict[str, Any] = {"type": "string", "description": description}
    if enum:
        prop["enum"] = list(enum)
    return prop


def build_catalogue_declaration(registries: Sequence[LedgerFile]) -> Optional[Dict[str, Any]]:
    """The `catalogue` tool for the project's catalogues; None when it has none."""
    catalogues = tool_registries(registries, CATALOGUE_TOOL)
    if not catalogues:
        return None
    props: Dict[str, Any] = {
        "kind": _string(CATALOGUE_PARAMS["kind"], [kind_of(c) for c in catalogues]),
        "op": _string(CATALOGUE_PARAMS["op"], _OPS),
        "id": _string(CATALOGUE_PARAMS["id"]),
        "name": _string(CATALOGUE_PARAMS["name"]),
        "aliases": {"type": "array", "items": {"type": "string"}, "description": CATALOGUE_PARAMS["aliases"]},
        "description": _string(CATALOGUE_PARAMS["description"]),
    }
    own: Dict[str, List[str]] = {}
    specs: Dict[str, FieldSpec] = {}
    for catalogue in catalogues:
        for spec in model_fields(catalogue):
            if spec.name not in _CATALOGUE_BASE:
                own.setdefault(spec.name, []).append(kind_of(catalogue))
                specs.setdefault(spec.name, spec)
    for name, kinds in own.items():
        props[name] = _string(kind_field_description(name, kinds, field_form(specs[name])))
    props["status"] = _string(CATALOGUE_PARAMS["status"], ["active", "inactive"])
    props["member_word"] = {"type": "boolean", "description": CATALOGUE_PARAMS["member_word"]}
    return {"name": CATALOGUE_TOOL, "description": CATALOGUE_DESCRIPTION,
            "parameters": {"type": "object", "properties": props, "required": ["kind", "op"]}}


def build_learning_declaration(registries: Sequence[LedgerFile]) -> Optional[Dict[str, Any]]:
    """The `learning` tool for Learning's review and mistakes files; None when the project has neither."""
    files = tool_registries(registries, LEARNING_TOOL)
    if not files:
        return None
    props: Dict[str, Any] = {
        "kind": _string(LEARNING_PARAMS["kind"], [kind_of(f) for f in files]),
        "op": _string(LEARNING_PARAMS["op"], _OPS),
        "id": _string(LEARNING_PARAMS["id"]),
    }
    roles = {f.role for f in files}
    if RegistryRole.REVIEW in roles:
        for name in ("item", "key_idea", "topic"):
            props[name] = _string(LEARNING_PARAMS[name])
        props["result"] = _string(LEARNING_PARAMS["result"], ["pass", "partial", "fail"])
    if RegistryRole.MISTAKES in roles:
        props["topic"] = _string(LEARNING_PARAMS["topic"])
        props["ref"] = _string(LEARNING_PARAMS["ref"])
        mistakes = next(f for f in files if f.role is RegistryRole.MISTAKES)
        cause = mistakes.field("cause")
        props["cause"] = _string(LEARNING_PARAMS["cause"], list(cause.choices) if cause is not None else None)
        for name in ("what", "why", "correct_approach", "prevention_rule"):
            props[name] = _string(LEARNING_PARAMS[name])
        props["status"] = _string(LEARNING_PARAMS["status"], ["open", "fixed"])
        props["seen_again"] = {"type": "boolean", "description": LEARNING_PARAMS["seen_again"]}
    return {"name": LEARNING_TOOL, "description": LEARNING_DESCRIPTION,
            "parameters": {"type": "object", "properties": props, "required": ["kind", "op"]}}


def record_tool_declarations(registries: Sequence[LedgerFile]) -> List[Dict[str, Any]]:
    """The general record tools this project's registries call for, `catalogue` first (Smart adds Learning's
    `learner_record` after them)."""
    return [d for d in (build_catalogue_declaration(registries), build_learning_declaration(registries)) if d]


def make_record_handler(record: RecordCall, session: WorkspaceSession) -> LocalToolHandler:
    """Built per execution attempt, over the run's workspace session (its lock and generations). Never raises."""

    async def write(name: str, args: Mapping[str, Any]) -> WorkspaceResult:
        try:
            result = await record(name, args)
            session.apply_result(result)
            return result
        finally:
            session.lock.release()

    async def handle(tool_call: ToolCall) -> ToolResult:
        try:
            await session.lock.acquire()   # the first await, as every workspace command's
            task = asyncio.ensure_future(write(tool_call.name, dict(tool_call.args or {})))
            session.pending.add(task)
            task.add_done_callback(session.pending.discard)
            result = await asyncio.shield(task)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error("[%s] not written: %s: %s", tool_call.name, type(e).__name__, e, exc_info=True)
            return ToolResult(name=tool_call.name, result_str=refused(REASON_UNAVAILABLE), failed=True)
        return ToolResult(name=tool_call.name, result_str=result.text, failed=result.failed,
                          delivery_items=list(result.delivery_items))

    return handle
