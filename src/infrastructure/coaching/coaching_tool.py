"""The `coaching` tool's declaration and handler (COACHING_PLATFORM_RFC §5.3.1, §5.7 hooks 1 and 2).

The declaration is built from the type's descriptor alone, so it is the same on every run of a generation (hook 2):
`step` and `records` are required; an item's `fields` object lists every typed field the type's attributes, the
kernel's and its evidence kinds declare, by name, each typed as its kind when every owner of the name agrees, else as
a string (code parses it by its owner's kind, `write_rules.coerce_fields`); `value` is a string for the same reason. A
field whose owners all take the same words says them. `records` travels as text where the adapter takes that
(`domain/text_arguments.py`).
An outline's entry may point at a line of an earlier version (`outline.LINE`); it names the fields the texts and the code
read a unit by, and the type's line fields, a text one with its greatest length, one of a few words with the words, and
one that another field needs beside it with that field. Each item requires `op` and `why`. The texts are `domain/coaching/coaching_tool_texts.py`'s.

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
from ...domain.coaching.outline import LINE
from ...domain.coaching.write_call import WriteAnswer
from ...domain.coaching.write_rules import registered_sets
from ...domain.llm import ToolCall
from ...domain.text_arguments import TEXT_ARGUMENTS_KEY
from ...utils.logger import logger
from ..delegation_engine import LocalToolHandler, ToolResult

_JSON_TYPES = {FieldKind.NUMBER: {"type": "number"}, FieldKind.INTEGER: {"type": "integer"},
               FieldKind.FLAG: {"type": "boolean"}, FieldKind.IDS: {"type": "array", "items": {"type": "string"}}}
_STRING = {"type": "string"}
# Declared to the model alone: a line keeps any other field as given (`write_ops`), and no value of these is refused.
_LINE_NAMES = (("what", FieldKind.TEXT), ("lineage", FieldKind.TEXT), ("kind", FieldKind.TEXT),
               ("size", FieldKind.NUMBER), ("success", FieldKind.TEXT))
_WORDS_SAID = 8                 # of a field's words; more of them stand where the step's text or a refusal gives them
_STRINGS = {"type": "array", "items": {"type": "string"}}


def _schema(kinds: Iterable[FieldKind]) -> Dict[str, Any]:
    shapes = [_JSON_TYPES.get(kind, _STRING) for kind in kinds]
    return dict(shapes[0]) if shapes and all(s == shapes[0] for s in shapes) else dict(_STRING)


def _typed_fields(descriptor: TypeDescriptor) -> Dict[str, Dict[str, Any]]:
    """Every typed field name the type may write, with the kinds its owners give it."""
    owners: Dict[str, List[FieldSpec]] = {}
    registered = registered_sets(descriptor)

    def add(specs: Iterable[FieldSpec]) -> None:
        for spec in specs:
            owners.setdefault(spec.name, []).append(spec)

    def shape(specs: List[FieldSpec]) -> Dict[str, Any]:
        words = {tuple(registered.get(s.values_from, ()) if s.values_from else s.values) for s in specs}
        only = next(iter(words)) if len(words) == 1 else ()
        said = {"description": texts.one_of([str(w) for w in only])} if 0 < len(only) <= _WORDS_SAID else {}
        return {**_schema(s.kind for s in specs), **said}

    for attribute in descriptor.attributes:
        if attribute.key == PROJECT_CLOSED:         # code's alone, and no other attribute has its fields
            continue
        add(attribute.fields)
        for _, specs in attribute.part_fields:
            add(specs)
    for kind in descriptor.vocabulary.evidence_kinds:
        if not kind.by_code:
            add(spec for spec in kind.fields if spec.name != PACK_VERSION)      # code's, and the coach's own is refused
    return {name: shape(specs) for name, specs in sorted(owners.items())}


def _line_field(spec: FieldSpec, needs: Iterable[Tuple[str, Tuple[str, ...]]]) -> Dict[str, Any]:
    """A line field of the type's. It says what a line keeps of it, a text's greatest length or the words it takes, since
    anything else is left out of the plan; and the field that needs it beside it (`needs`), since a plan without it is
    saved with a gap."""
    said = [texts.at_most(spec.maximum)] if spec.kind is FieldKind.TEXT and spec.maximum is not None else []
    said += [texts.one_of(spec.values)] if 0 < len(spec.values) <= _WORDS_SAID else []
    said += [texts.needed_with(name) for name, needed in needs if spec.name in needed]
    return {**_schema([spec.kind]), **({"description": "; ".join(said)} if said else {})}


def _outline_line(descriptor: TypeDescriptor) -> Dict[str, Any]:
    """An outline's entry: which line of an earlier version it stands for, if any; the names every type's texts and code read
    a unit by; then the type's own declared fields."""
    props: Dict[str, Dict[str, Any]] = {LINE: {**_schema([FieldKind.INTEGER]), "description": texts.LINE_OF_BASE}}
    props.update({name: _schema([kind]) for name, kind in _LINE_NAMES})
    plan = descriptor.vocabulary.plan_fields
    props.update({spec.name: _line_field(spec, plan.line_needs) for spec in plan.line_fields
                  if spec.name not in plan.kept})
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
            }, "required": ["step", "records"]},
            TEXT_ARGUMENTS_KEY: ["records"]}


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
