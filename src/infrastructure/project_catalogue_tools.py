"""Smart's record tools in a project run (decision `project_catalogue_tool.md`): `catalogue` writes the project's
catalogues, `learning` Learning's review and mistakes files, `learner_record` a Learning project's words, topic blocks,
journal, profile and targets, and the states of its course map's items (`item_state`) (its reads `due_today`, `topic_map` and `course` write nothing; `send_sheet` returns the phrase sheet code
renders as a delivery item the reply carries out; `bind_tutor` is answered by Smart's handler). The model gives what the record is about; code builds the
line (`domain/project_catalogue_write.py`) and `WorkspaceService.catalogue_record` writes it.

`learner_record` also takes a turn's records in one call (`records`, owner decision 2026-12-11: every model round is a
full call the learner waits for): each item goes, in order, through the same single-record path and the same session
lock as a call of its own; one item's refusal never stops the others, and the call is failed when any item is.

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
    build_learner_record_declaration(registries) -> Optional[dict]
    make_record_handler(record, session) -> LocalToolHandler
    make_learner_record_handler(records, bind, *, spoken=False) -> LocalToolHandler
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
from ..domain.course_map import ITEM_STATES
from ..domain.learner_record_texts import (
    ASKED_FOR_MORE_PARAM,
    IDS_PARAM,
    ITEM_PARAM,
    LEARNER_OPS,
    LEARNER_PARAMS,
    LEARNER_RECORD_DESCRIPTION,
    LEARNER_RECORD_TOOL,
    NEXT_CHECK_PARAM,
    NOT_BATCHABLE_OPS,
    OP_BIND_TUTOR,
    OP_UPDATE,
    OUTCOME_PARAM,
    REASON_NOT_IN_RECORDS,
    REASON_PARAM,
    REASON_RECORD_NOT_OBJECT,
    REASON_RECORDS_ALONE,
    REASON_RECORDS_NOT_LIST,
    REASON_RESULT_SPOKEN,
    REASON_TUTOR_OWNER_ONLY,
    REASON_TUTOR_UNAVAILABLE,
    RECORDS_PARAM,
    SCOPE_PARAM,
    SESSION_KIND,
    SESSION_KIND_PARAM,
    SESSION_PLAN_PARAM,
    STATE_PARAM,
    field_description,
    records_outcome,
)
from ..domain.learner_record_write import learner_kind, learner_model_fields, learner_registries
from ..domain.phrase_sheet import SHEET_SCOPES
from ..domain.project_catalogue_write import field_form, kind_of, model_fields, tool_registries
from ..domain.project_template import FieldSpec, LedgerFile, RegistryRole
from ..domain.workspace import WorkspaceResult
from ..utils.logger import logger
from .delegation_engine import LocalToolHandler, ToolResult
from .workspace_tools import WorkspaceSession

# A record call: (tool name, arguments) -> the write's result; the caller binds the user, the project and the day.
RecordCall = Callable[[str, Mapping[str, Any]], Awaitable[WorkspaceResult]]
# `learner_record`'s bind_tutor: binds the voice tutor to the run's project and returns the tool's text.
TutorBind = Callable[[], Awaitable[str]]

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


def build_learner_record_declaration(registries: Sequence[LedgerFile]) -> Optional[Dict[str, Any]]:
    """The `learner_record` tool for a Learning project's words, topic blocks, journal and profile; None when it has
    none. Its parameters are the union of the files' own fields (each saying which kinds use it), with a words file the
    result and until, with a blocks file asked_for_more (the cap of a lesson's phrases) and send_sheet's scope and
    ids, and with a targets file item_state's item, state, reason and next_check (a target's item and item_state's are
    one parameter); never a field code owns. `records` takes a turn's records at once, each item with those same parameters;
    so a call needs either `op` or `records`, and the schema requires neither."""
    files = learner_registries(registries)
    if not files:
        return None
    props: Dict[str, Any] = {
        "kind": _string(LEARNER_PARAMS["kind"], [*(learner_kind(f) for f in files), SESSION_KIND]),
        "op": _string(LEARNER_PARAMS["op"], list(LEARNER_OPS)),
        "id": _string(LEARNER_PARAMS["id"]),
    }
    used_by: Dict[str, List[str]] = {}
    specs: Dict[str, FieldSpec] = {}
    for ledger in files:
        for spec in learner_model_fields(ledger):
            used_by.setdefault(spec.name, []).append(learner_kind(ledger))
            specs.setdefault(spec.name, spec)
    for name, kinds in used_by.items():
        spec = specs[name]
        choices = [c for c in spec.choices] if spec.choices else None
        props[name] = _string(field_description(name, kinds, field_form(spec)), choices)
    # The session's parameters (op open and close): `why` and `item` are shared with a target's, the other three are the
    # session's own (the item's `kind` key is the record kind, and `plan` is a block's own field).
    props.setdefault("why", _string(field_description("why", [SESSION_KIND], "one line")))
    props.setdefault(ITEM_PARAM, _string(LEARNER_PARAMS[ITEM_PARAM]))
    props[SESSION_KIND_PARAM] = _string(LEARNER_PARAMS[SESSION_KIND_PARAM])
    props[SESSION_PLAN_PARAM] = {"type": "array", "items": {"type": "string"},
                                 "description": LEARNER_PARAMS[SESSION_PLAN_PARAM]}
    props[OUTCOME_PARAM] = _string(LEARNER_PARAMS[OUTCOME_PARAM])
    if any(f.role is RegistryRole.WORDS for f in files):
        props["result"] = _string(LEARNER_PARAMS["result"], ["pass", "fail"])
        props["until"] = _string(LEARNER_PARAMS["until"])
    if any(f.role is RegistryRole.BLOCKS for f in files):
        props[ASKED_FOR_MORE_PARAM] = {"type": "boolean", "description": LEARNER_PARAMS[ASKED_FOR_MORE_PARAM]}
        if any(f.role is RegistryRole.WORDS for f in files):
            props[SCOPE_PARAM] = _string(LEARNER_PARAMS[SCOPE_PARAM], SHEET_SCOPES)
            props[IDS_PARAM] = {"type": "array", "items": {"type": "string"}, "description": LEARNER_PARAMS[IDS_PARAM]}
    if any(f.role is RegistryRole.TARGETS for f in files):
        # The course map's writes: a target's item and item_state's item are one parameter, an item of course_map.md.
        props[ITEM_PARAM] = _string(LEARNER_PARAMS[ITEM_PARAM])
        props[STATE_PARAM] = _string(LEARNER_PARAMS[STATE_PARAM], ITEM_STATES)
        props[REASON_PARAM] = _string(LEARNER_PARAMS[REASON_PARAM])
        props[NEXT_CHECK_PARAM] = _string(LEARNER_PARAMS[NEXT_CHECK_PARAM])
    item = {"type": "object", "properties": dict(props), "required": ["op"]}
    props[RECORDS_PARAM] = {"type": "array", "description": LEARNER_PARAMS[RECORDS_PARAM], "items": item}
    return {"name": LEARNER_RECORD_TOOL, "description": LEARNER_RECORD_DESCRIPTION,
            "parameters": {"type": "object", "properties": props, "required": []}}


def record_tool_declarations(registries: Sequence[LedgerFile]) -> List[Dict[str, Any]]:
    """The record tools this project's registries call for, `catalogue` first."""
    return [d for d in (build_catalogue_declaration(registries), build_learning_declaration(registries),
                        build_learner_record_declaration(registries)) if d]


def _given(value: Any) -> bool:
    """Whether a tool argument carries something (a model may send every declared parameter, empty)."""
    if value is None or value is False:
        return False
    if isinstance(value, (list, tuple, dict)):
        return bool(value)
    return str(value).strip() != ""


def make_learner_record_handler(records: LocalToolHandler, bind: Optional[TutorBind], *,
                                spoken: bool = False) -> LocalToolHandler:
    """`learner_record`: `bind_tutor` binds the voice tutor through `bind` (None: refused, a run without the learner or
    without the binding service); every other operation goes to `records` (`make_record_handler`). A call with
    `records` sends each item, in order, through the same path as a call of its own (the reads `due_today`, `topic_map`
    and `course`, and `bind_tutor`, are refused there; `send_sheet` is not, and reads the files after the items before it), and answers every item in one
    result, failed when any item is, carrying every item's delivery items (a sheet) in order. `item_state` goes to
    `records` like a record (it writes the project's course map, `course_record_write`) and may be an item. `spoken`: the run's owner message
    came as a voice note and no voice tutor call's account is shown with it, so an update carrying a word's result is
    refused, alone or as an item: the transcript is no evidence of recall. Never raises."""

    async def single(tool_call: ToolCall) -> ToolResult:
        args = tool_call.args or {}
        op = str(args.get("op") or "").strip().lower()
        if spoken and op == OP_UPDATE and str(args.get("result") or "").strip():
            return ToolResult(name=tool_call.name, result_str=refused(REASON_RESULT_SPOKEN), failed=True)
        if op != OP_BIND_TUTOR:
            return await records(tool_call)
        if bind is None:
            return ToolResult(name=tool_call.name, result_str=refused(REASON_TUTOR_OWNER_ONLY), failed=True)
        try:
            text = await bind()
        except Exception as e:
            logger.error("[%s] tutor not bound: %s: %s", tool_call.name, type(e).__name__, e, exc_info=True)
            return ToolResult(name=tool_call.name, result_str=refused(REASON_TUTOR_UNAVAILABLE), failed=True)
        return ToolResult(name=tool_call.name, result_str=text)

    async def item(tool_call: ToolCall, args: Any) -> ToolResult:
        if not isinstance(args, dict):
            return ToolResult(name=tool_call.name, result_str=refused(REASON_RECORD_NOT_OBJECT), failed=True)
        if str(args.get("op") or "").strip().lower() in NOT_BATCHABLE_OPS:
            return ToolResult(name=tool_call.name, result_str=refused(REASON_NOT_IN_RECORDS), failed=True)
        return await single(tool_call.model_copy(update={"args": dict(args)}))

    async def handle(tool_call: ToolCall) -> ToolResult:
        args = dict(tool_call.args or {})
        items = args.pop(RECORDS_PARAM, None)
        if not _given(items):
            return await single(tool_call.model_copy(update={"args": args}))
        if not isinstance(items, list):
            return ToolResult(name=tool_call.name, result_str=refused(REASON_RECORDS_NOT_LIST), failed=True)
        if any(_given(value) for value in args.values()):
            return ToolResult(name=tool_call.name, result_str=refused(REASON_RECORDS_ALONE), failed=True)
        # One item after the other: each takes the session lock as a call of its own, so a workspace command of the
        # same response is not held behind the whole batch, and the records land in the order the model gave them.
        results = [await item(tool_call, args) for args in items]
        return ToolResult(name=tool_call.name,
                          result_str=records_outcome([(not r.failed, r.result_str) for r in results]),
                          failed=any(r.failed for r in results),
                          delivery_items=[item for r in results for item in r.delivery_items])

    return handle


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
