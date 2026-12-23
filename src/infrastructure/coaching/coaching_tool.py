"""The `coaching` tool's declaration and handler (COACHING_PLATFORM_RFC §5.3.1, §5.7 hooks 1 and 2).

The declaration is built from the type's descriptor alone, so it is the same on every run of a generation (hook 2):
`step` and `records` are required; an item's `fields` object lists every typed field the type's attributes, the
kernel's and its evidence kinds declare, by name, each typed as its kind when every owner of the name agrees, else as
a string (code parses it by its owner's kind, `write_rules.coerce_fields`); `value` is a string for the same reason.
An outline's line names the fields the texts and the code read a unit by, and the type's line fields, a text one with
its greatest length. Each item requires `op` and `why`. The texts are `domain/coaching/coaching_tool_texts.py`'s.

The handler runs one call through the write service bound to the run (`write(args)`), and answers its text; a call
whose write raises answers a `Tool error` and writes nothing more. The run's binding to its workspace session (the
lock) is the host's (`ProjectRun.serial`), applied by the kernel's hook 1.

Public interface:
    build_coaching_declaration(descriptor) -> dict
    make_coaching_handler(write) -> LocalToolHandler
"""
from typing import Any, Awaitable, Callable, Dict, Iterable, List, Mapping, Tuple

from ...domain.coaching import coaching_tool_texts as texts
from ...domain.coaching.descriptor import TypeDescriptor
from ...domain.coaching.extension.vocabulary import FieldKind, FieldSpec
from ...domain.coaching.names import PACK_VERSION, PROJECT_CLOSED, PlanKind
from ...domain.coaching.write_call import WriteAnswer
from ...domain.llm import ToolCall
from ...utils.logger import logger
from ..delegation_engine import LocalToolHandler, ToolResult

_JSON_TYPES = {FieldKind.NUMBER: {"type": "number"}, FieldKind.INTEGER: {"type": "integer"},
               FieldKind.FLAG: {"type": "boolean"}, FieldKind.IDS: {"type": "array", "items": {"type": "string"}}}
_STRING = {"type": "string"}
# Declared to the model alone: a line keeps any other field as given (`write_ops`), and no value of these is refused.
_LINE_NAMES = (("what", FieldKind.TEXT), ("lineage", FieldKind.TEXT), ("kind", FieldKind.TEXT),
               ("size", FieldKind.NUMBER), ("success", FieldKind.TEXT))
_STRINGS = {"type": "array", "items": {"type": "string"}}


def _schema(kinds: Iterable[FieldKind]) -> Dict[str, Any]:
    shapes = [_JSON_TYPES.get(kind, _STRING) for kind in kinds]
    return dict(shapes[0]) if shapes and all(s == shapes[0] for s in shapes) else dict(_STRING)


def _typed_fields(descriptor: TypeDescriptor) -> Dict[str, Dict[str, Any]]:
    """Every typed field name the type may write, with the kinds its owners give it."""
    owners: Dict[str, List[FieldKind]] = {}

    def add(specs: Iterable[FieldSpec]) -> None:
        for spec in specs:
            owners.setdefault(spec.name, []).append(spec.kind)

    for attribute in descriptor.attributes:
        if attribute.key == PROJECT_CLOSED:         # code's alone, and no other attribute has its fields
            continue
        add(attribute.fields)
        for _, specs in attribute.part_fields:
            add(specs)
    for kind in descriptor.vocabulary.evidence_kinds:
        add(spec for spec in kind.fields if spec.name != PACK_VERSION)      # code's, and the coach's own is refused
    return {name: _schema(kinds) for name, kinds in sorted(owners.items())}


def _line_field(spec: FieldSpec) -> Dict[str, Any]:
    """A line field of the type's; a text one says its greatest length, since a longer one is left out of the plan."""
    shape = _schema([spec.kind])
    if spec.kind is FieldKind.TEXT and spec.maximum is not None:
        shape["description"] = texts.at_most(spec.maximum)
    return shape


def _outline_line(descriptor: TypeDescriptor) -> Dict[str, Any]:
    """An outline's line: the names every type's texts and code read a unit by, then the type's own declared fields."""
    props = {name: _schema([kind]) for name, kind in _LINE_NAMES}
    props.update({spec.name: _line_field(spec) for spec in descriptor.vocabulary.plan_fields.line_fields})
    return {"type": "object", "properties": props}


def _param(name: str, shape: Mapping[str, Any]) -> Dict[str, Any]:
    return {**shape, "description": texts.PARAMS[name]}


def build_coaching_declaration(descriptor: TypeDescriptor) -> Dict[str, Any]:
    """The tool's declaration for one type (module docstring)."""
    item: Dict[str, Any] = {
        "op": {**_param("op", _STRING), "enum": list(texts.OPS)},
        "as": _param("as", _STRING),
        "attribute": _param("attribute", _STRING),
        "key": _param("key", _STRING),
        "fields": _param("fields", {"type": "object", "properties": _typed_fields(descriptor)}),
        "value": _param("value", _STRING),
        "standing": _param("standing", _STRING),
        "why": _param("why", _STRING),
        "cites": _param("cites", _STRINGS),
        "kind": _param("kind", _STRING),
        "about": _param("about", _STRINGS),
        "note": _param("note", _STRING),
        "quote": _param("quote", _STRING),
        "topic": _param("topic", _STRING),
        "text": _param("text", _STRING),
        "for": _param("for", _STRING),
        "derived_from": _param("derived_from", _STRING),
        "outline": _param("outline", {"type": "array", "items": _outline_line(descriptor)}),
        "in_force": _param("in_force", {"type": "boolean"}),
    }
    return {"name": texts.COACHING_TOOL, "description": texts.COACHING_DESCRIPTION,
            "parameters": {"type": "object", "properties": {
                "step": _param("step", _STRING),
                "records": _param("records", {"type": "array", "items": {
                    "type": "object", "properties": item, "required": ["op", "why"]}}),
            }, "required": ["step", "records"]}}


PLAN_KINDS: Tuple[str, ...] = tuple(k.value for k in PlanKind)


def make_coaching_handler(write: Callable[[Mapping[str, Any]], Awaitable[WriteAnswer]]) -> LocalToolHandler:
    """The handler of one run (module docstring). Never raises."""

    async def handle(tool_call: ToolCall) -> ToolResult:
        try:
            answer = await write(dict(tool_call.args or {}))
        except Exception as e:
            logger.error("[CoachingTool] call not written: %s: %s", type(e).__name__, e, exc_info=True)
            return ToolResult(name=tool_call.name, result_str=texts.call_refused(texts.STORE_FAILED), failed=True)
        return ToolResult(name=tool_call.name, result_str=answer.text, failed=answer.failed)

    return handle
