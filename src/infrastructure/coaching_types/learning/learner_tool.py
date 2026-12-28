"""`learner_record`, a Learning project's own record tool (COACHING_PLATFORM_RFC §5.6.2; decision
`project_catalogue_tool.md`): it writes the project's words and topic blocks (its reads `due_today` and `topic_map`
write nothing; `send_sheet` returns the phrase sheet code renders as a delivery item the reply carries out;
`bind_tutor` binds the voice tutor through `tutor_bind`). The model gives what the record is about; code builds the line
(`domain/coaching_types/learning/learner_record_write.py`) and `WorkspaceService.catalogue_record` writes it. Moved
here from `infrastructure/project_catalogue_tools.py` in P7, unchanged; the general record tools (`catalogue`,
`learning`) and the record handler stay there.

`learner_record` also takes a turn's records in one call (`records`, owner decision 2026-12-11: every model round is a
full call the learner waits for): each item goes, in order, through the same single-record path and the same session
lock as a call of its own; one item's refusal never stops the others, and the call is failed when any item is.

The declaration is built from the registries of the project's composed template (`ProjectPromptContext.registries`):
the union of the words and blocks files' own fields, each parameter saying which kinds use it.

Spoken turns give no word results (ruling 16): `spoken_learning_turn` says whether a turn is a Learning project's owner
turn that came as a voice note, and whether its word results are refused (no voice tutor call's account is shown with
it); the handler refuses such a result, and Smart adds the turn's note (moved here from `SmartResponseAgent` in P7).

In a project whose type is a registered coaching type the tool also keeps the lesson (the op `lesson`,
`domain/coaching_types/learning/lesson_ops.py`): its parameters and texts join the declaration only when
`evidence_kinds`, what a lesson may record, are given, so the declaration of every other project stays byte for byte.

Public interface:
    build_learner_record_declaration(registries, evidence_kinds=()) -> Optional[dict]
    make_learner_record_handler(records, bind, *, spoken=False) -> LocalToolHandler
    spoken_learning_turn(project_type, owner_present, context) -> Tuple[bool, bool]
    tutor_bind(bind, user_id, slug) -> TutorBind     `bind_tutor` for a run (moved from `SmartResponseAgent` in P8)
"""
from typing import Any, Awaitable, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from ....domain.coaching_types.learning.learner_record_texts import (
    ASKED_FOR_MORE_PARAM,
    CORRECTION_PARAM,
    IDS_PARAM,
    LEARNER_OPS,
    LEARNER_PARAMS,
    LEARNER_RECORD_DESCRIPTION,
    LEARNER_RECORD_UNCAPPED,
    LEARNER_RECORD_TOOL,
    NOT_BATCHABLE_OPS,
    OP_BIND_TUTOR,
    OP_UPDATE,
    REASON_NOT_IN_RECORDS,
    REASON_RECORD_NOT_OBJECT,
    REASON_RECORDS_ALONE,
    REASON_RECORDS_NOT_JSON,
    REASON_RECORDS_NOT_LIST,
    REASON_RESULT_SPOKEN,
    REASON_TUTOR_OWNER_ONLY,
    REASON_TUTOR_UNAVAILABLE,
    RECORDS_PARAM,
    SCOPE_PARAM,
    argument_not_json,
    field_description,
    records_outcome,
    tutor_bound,
)
from ....domain.coaching.api import (NEXT_LINE_FIELD, PACK_VERSION, STOPPED, STOPPED_FIELD, STOPPED_WORDS_FIELD, EvidenceKind,
                                     FieldKind, plan_schema)
from ....domain.coaching_types.learning.boxes import LESSON_BOX, LESSON_WORD
from ....domain.coaching_types.learning.lesson_ops import (
    ACTION_PARAM,
    ACTIONS,
    DAY_PARAM,
    EVIDENCE_PARAM,
    ASKED_ONCE,
    HOMEWORK_PARAM,
    LESSON_OP,
    LINE_PARAM,
    LINE_RAN_PARAM,
    PLAN_PARAM,
    SHEET_PARAM,
    STEPS_PARAM,
    WHY_PARAM,
)
from ....domain.coaching_types.learning.lesson_rule import CUT_SHORT, YES
from ....domain.coaching_types.learning.lesson_sheet import sheet_schema
from ....domain.coaching_types.learning.lesson_texts import (
    KIND_WITH_LESSON,
    LESSON_DESCRIPTION,
    LESSON_PARAMS,
    OP_WITH_LESSON,
    RECORDS_ITEM_WITH_LESSON,
)
from ....domain.coaching_types.learning.learner_record_write import learner_kind, learner_model_fields, learner_registries
from ....domain.coaching_types.learning.phrase_sheet import SHEET_SCOPES
from ....domain.coaching_types.learning.tutor_binding import TutorBinding
from ....domain.llm import ToolCall
from ....domain.project_catalogue_texts import refused
from ....domain.project_catalogue_write import field_form
from ....domain.project_inbox import SHOW_MAX, InboxSourceKind, items_from_context
from ....domain.project_template import FieldSpec, LedgerFile, ProjectType, RegistryRole
from ....domain.project_turn_keys import SPOKEN_TURN_KEY
from ....domain.text_arguments import TEXT_ARGUMENTS_KEY
from ....utils.logger import logger
from ...delegation_engine import LocalToolHandler, ToolResult

# `learner_record`'s bind_tutor: binds the voice tutor to the run's project and returns the tool's text.
TutorBind = Callable[[], Awaitable[str]]
# The voice tutor's binding write (`TutorBindingService.bind`): binds the user's tutor to the project (user_id, slug).
BindTutor = Callable[[str, str], Awaitable[TutorBinding]]


def _string(description: str, enum: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    prop: Dict[str, Any] = {"type": "string", "description": description}
    if enum:
        prop["enum"] = list(enum)
    return prop


def _evidence_schema(kinds: Sequence[EvidenceKind]) -> Dict[str, Any]:
    """An item of a lesson's evidence: the kinds a lesson takes, and every field they declare but the ones code fills."""
    fields: Dict[str, Dict[str, Any]] = {}
    for spec in (s for kind in kinds for s in kind.fields if s.name != PACK_VERSION):
        taken = fields.setdefault(spec.name, {"type": "number" if spec.kind is FieldKind.NUMBER else "string"})
        if spec.values:         # one name takes what any of its kinds does; the write holds each kind to its own
            taken["enum"] = list(dict.fromkeys([*taken.get("enum", ()), *spec.values]))
    item = {
        "kind": _string(LESSON_PARAMS["evidence.kind"], [k.id for k in kinds]),
        "fields": {"type": "object", "description": LESSON_PARAMS["evidence.fields"], "properties": fields},
        "quote": _string(LESSON_PARAMS["evidence.quote"]),
        "note": _string(LESSON_PARAMS["evidence.note"]),
    }
    return {"type": "array", "description": LESSON_PARAMS[EVIDENCE_PARAM],
            "items": {"type": "object", "properties": item, "required": ["kind"]}}


def _bare(schema: Dict[str, Any]) -> Dict[str, Any]:
    """The schema with its types and enums alone, no description at any depth."""
    bare = {k: v for k, v in schema.items() if k != "description"}
    if "properties" in bare:
        bare["properties"] = {name: _bare(prop) for name, prop in bare["properties"].items()}
    if "items" in bare:
        bare["items"] = _bare(bare["items"])
    return bare


def _with_lesson(props: Dict[str, Any], kinds: Sequence[EvidenceKind]) -> Dict[str, Any]:
    """The parameters `props` with the op `lesson` and its own."""
    sheet = sheet_schema()
    kind, op, plan = props["kind"], props["op"], plan_schema(LESSON_WORD, LESSON_BOX.plan is not None and LESSON_BOX.plan.turns)
    return {
        **props,
        "kind": {**kind, "description": kind["description"] + KIND_WITH_LESSON},
        "op": {**op, "description": op["description"] + OP_WITH_LESSON, "enum": [*op["enum"], LESSON_OP]},
        ACTION_PARAM: _string(LESSON_PARAMS[ACTION_PARAM], ACTIONS),
        EVIDENCE_PARAM: _evidence_schema(kinds),
        PLAN_PARAM: {**plan, "description": LESSON_PARAMS[PLAN_PARAM] + plan["description"]},
        SHEET_PARAM: {**sheet, "description": LESSON_PARAMS[SHEET_PARAM] + sheet["description"]},
        STEPS_PARAM: _string(LESSON_PARAMS[STEPS_PARAM]),
        LINE_RAN_PARAM: _string(LESSON_PARAMS[LINE_RAN_PARAM], (YES, CUT_SHORT)),
        STOPPED_FIELD: _string(LESSON_PARAMS[STOPPED_FIELD], STOPPED),
        **{name: _string(LESSON_PARAMS[name])
           for name in (LINE_PARAM, STOPPED_WORDS_FIELD, HOMEWORK_PARAM, ASKED_ONCE, NEXT_LINE_FIELD, DAY_PARAM, WHY_PARAM)},
    }


def build_learner_record_declaration(registries: Sequence[LedgerFile],
                                     evidence_kinds: Sequence[EvidenceKind] = ()) -> Optional[Dict[str, Any]]:
    """The `learner_record` tool for a Learning project's words and topic blocks; None when it has none. Its
    parameters are the union of the files' own fields (each saying which kinds use it), with a words file the result,
    until and is_correction, and with a blocks file asked_for_more (the cap of a lesson's phrases, which a course with
    lessons has not: the lesson's plan says how much it holds) and send_sheet's scope and ids; never a field code owns. `records` takes a turn's records at once, each item with those same parameters;
    so a call needs either `op` or `records`, and the schema requires neither. `records`, `evidence`, `lesson_plan`
    and `call_sheet` travel as text where the adapter takes that (`domain/text_arguments.py`). `evidence_kinds`: what a lesson of the
    course may record; none, and the tool has no lesson (module docstring). With a lesson the parameters are described
    once, at the top level: inside `records` they keep types and enums, and the item says where the words are."""
    files = learner_registries(registries)
    if not files:
        return None
    props: Dict[str, Any] = {
        "kind": _string(LEARNER_PARAMS["kind"], [learner_kind(f) for f in files]),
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
    if any(f.role is RegistryRole.WORDS for f in files):
        props["result"] = _string(LEARNER_PARAMS["result"], ["pass", "fail"])
        props["until"] = _string(LEARNER_PARAMS["until"])
        props[CORRECTION_PARAM] = {"type": "boolean", "description": LEARNER_PARAMS[CORRECTION_PARAM]}
    if any(f.role is RegistryRole.BLOCKS for f in files):
        if not evidence_kinds:
            props[ASKED_FOR_MORE_PARAM] = {"type": "boolean", "description": LEARNER_PARAMS[ASKED_FOR_MORE_PARAM]}
        if any(f.role is RegistryRole.WORDS for f in files):
            props[SCOPE_PARAM] = _string(LEARNER_PARAMS[SCOPE_PARAM], SHEET_SCOPES)
            props[IDS_PARAM] = {"type": "array", "items": {"type": "string"}, "description": LEARNER_PARAMS[IDS_PARAM]}
    if evidence_kinds:
        props = _with_lesson(props, evidence_kinds)
    item: Dict[str, Any] = {"type": "object", "properties": dict(props), "required": ["op"]}
    if evidence_kinds:
        item = {**_bare(item), "description": RECORDS_ITEM_WITH_LESSON}
    props[RECORDS_PARAM] = {"type": "array", "description": LEARNER_PARAMS[RECORDS_PARAM], "items": item}
    description = LEARNER_RECORD_UNCAPPED + LESSON_DESCRIPTION if evidence_kinds else LEARNER_RECORD_DESCRIPTION
    return {"name": LEARNER_RECORD_TOOL, "description": description,
            "parameters": {"type": "object", "properties": props, "required": []},
            TEXT_ARGUMENTS_KEY: [name for name in (RECORDS_PARAM, EVIDENCE_PARAM, PLAN_PARAM, SHEET_PARAM) if name in props]}


def _given(value: Any) -> bool:
    """Whether a tool argument carries something (a model may send every declared parameter, empty)."""
    if value is None or value is False:
        return False
    if isinstance(value, dict):
        return any(_given(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return bool(value)
    return str(value).strip() != ""


def _say_unread(result: ToolResult, args: Mapping[str, Any]) -> ToolResult:
    """`result` of a lesson call, with a sentence for each list or object that came as text (the adapter reads the
    text; what still is a string did not read), and then failed: the desk's own answer says only what it found in it."""
    unread = [name for name in (EVIDENCE_PARAM, PLAN_PARAM, SHEET_PARAM)
              if isinstance(args.get(name), str) and args[name].strip()]
    if not unread:
        return result
    said = "\n".join([result.result_str, *(argument_not_json(name) for name in unread)])
    return ToolResult(name=result.name, result_str=said, failed=True, delivery_items=list(result.delivery_items))


def make_learner_record_handler(records: LocalToolHandler, bind: Optional[TutorBind], *,
                                spoken: bool = False) -> LocalToolHandler:
    """`learner_record`: `bind_tutor` binds the voice tutor through `bind` (None: refused, a run without the learner or
    without the binding service); every other operation goes to `records` (`make_record_handler`). A call with
    `records` sends each item, in order, through the same path as a call of its own (the reads `due_today` and
    `topic_map`, and `bind_tutor`, are refused there; `send_sheet` is not, and reads the files after the items before
    it), and answers every item in one result, failed when any item is, carrying every item's delivery items (a sheet)
    in order. `spoken`: the run's owner message
    came as a voice note and no voice tutor call's account is shown with it, so an update carrying a word's result is
    refused, alone or as an item: the transcript is no evidence of recall. Never raises."""

    async def single(tool_call: ToolCall) -> ToolResult:
        args = tool_call.args or {}
        op = str(args.get("op") or "").strip().lower()
        if spoken and op == OP_UPDATE and str(args.get("result") or "").strip():
            return ToolResult(name=tool_call.name, result_str=refused(REASON_RESULT_SPOKEN), failed=True)
        if op == LESSON_OP:
            return _say_unread(await records(tool_call), args)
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
            # Text opening like JSON is a list the adapter could not read (`domain/text_arguments.py`), not prose.
            unread = isinstance(items, str) and items.lstrip().startswith(("[", "{"))
            reason = REASON_RECORDS_NOT_JSON if unread else REASON_RECORDS_NOT_LIST
            return ToolResult(name=tool_call.name, result_str=refused(reason), failed=True)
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


def spoken_learning_turn(project_type: Optional[str], owner_present: bool,
                         context: Mapping[str, Any]) -> Tuple[bool, bool]:
    """(the turn is spoken, its word results are refused), for the run's project type (None: no project), whether the
    owner is in the run and the run's context."""
    # A Learning project's owner turn that came as a voice note: its transcript is the learner's request, never
    # evidence of their language, so the run gets a note saying so and `learner_record` takes no word result
    # from it, unless the turn shows a voice tutor call's account (the inbox), whose results are the call's.
    spoken_learning = bool(
        project_type is not None and project_type == ProjectType.LEARNING.value and owner_present
        and context.get(SPOKEN_TURN_KEY))
    spoken_results_refused = spoken_learning and not any(
        item.source.kind is InboxSourceKind.VOICE for item in items_from_context(context)[:SHOW_MAX])
    return spoken_learning, spoken_results_refused


def tutor_bind(bind: BindTutor, user_id: str, slug: str) -> TutorBind:
    """`learner_record`'s bind_tutor for this run: binds the voice tutor to `slug` and says which project held it before; a
    binding that did not take is refused as unavailable."""

    async def bound() -> str:
        outcome = await bind(user_id, slug)
        return tutor_bound(slug, outcome.previous) if outcome.bound else refused(REASON_TUTOR_UNAVAILABLE)
    return bound
