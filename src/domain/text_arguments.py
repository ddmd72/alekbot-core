"""Tool arguments that travel to a model as text (decisions/claude_list_arguments_as_text.md).

A tool declaration names them under `TEXT_ARGUMENTS_KEY`, beside `name`, `description` and `parameters`: top-level
names of `parameters.properties` whose value is a list or an object. An adapter that honours the key declares each as a
string whose description carries the schema, reads the string back into the value, and writes the value as text when it
rebuilds a call; nothing outside that adapter sees a difference. Every function returns new objects and leaves its
input as it was. A declaration is part of a cached prefix, so the output depends on the input alone.

Public interface:
    TEXT_ARGUMENTS_KEY
    UnreadArgument(name, position, length)
    text_argument_names(tools) -> {tool name: argument names}
    declare_as_text(parameters, names) -> parameters
    read_from_text(args, names) -> (args, unread)
    write_as_text(args, names) -> args
"""
import json
from dataclasses import dataclass
from typing import Any, Dict, Final, List, Mapping, Sequence, Tuple

TEXT_ARGUMENTS_KEY: Final[str] = "text_arguments"


@dataclass(frozen=True)
class UnreadArgument:
    """A named argument that came as a string holding no JSON array or object: where reading it stopped and how long it
    is, never what it says."""

    name: str
    position: int
    length: int


def text_argument_names(tools: Sequence[Any]) -> Dict[str, Tuple[str, ...]]:
    """The tools of a request that name text arguments, each with its names."""
    return {tool["name"]: tuple(tool[TEXT_ARGUMENTS_KEY]) for tool in tools
            if isinstance(tool, dict) and tool.get(TEXT_ARGUMENTS_KEY)}


def _as_string(schema: Mapping[str, Any]) -> Dict[str, str]:
    kind = "array" if schema.get("type") == "array" else "object"
    own = schema.get("description")
    bare = {key: value for key, value in schema.items() if key != "description"}
    said = (f"Given as text: a JSON {kind}, written out in plain letters, that fits this schema:\n"
            f"{json.dumps(bare, ensure_ascii=False)}")
    return {"type": "string", "description": f"{own}\n\n{said}" if own else said}


def declare_as_text(parameters: Mapping[str, Any], names: Sequence[str]) -> Dict[str, Any]:
    """`parameters` with each named property declared as a string, in its place; a name it has no property for is
    ignored."""
    properties = parameters.get("properties", {})
    return {**parameters, "properties": {name: _as_string(schema) if name in names else schema
                                         for name, schema in properties.items()}}


def read_from_text(args: Any, names: Sequence[str]) -> Tuple[Any, Tuple[UnreadArgument, ...]]:
    """`args` with each named string read into the array or object it holds; one that holds neither (an empty one
    included) stays the string it is and is returned as unread. `args` that are no object come back as they are."""
    if not isinstance(args, dict):
        return args, ()
    read: Dict[str, Any] = dict(args)
    unread: List[UnreadArgument] = []
    for name in names:
        text = read.get(name)
        if not isinstance(text, str):
            continue
        try:
            # strict=False: a line break typed inside a string value is what the model meant.
            value = json.loads(text, strict=False)
        except json.JSONDecodeError as e:
            unread.append(UnreadArgument(name, e.pos, len(text)))
            continue
        if isinstance(value, (list, dict)):
            read[name] = value
        else:
            unread.append(UnreadArgument(name, 0, len(text)))
    return read, tuple(unread)


def write_as_text(args: Any, names: Sequence[str]) -> Any:
    """`args` with each named list or object written as JSON text in plain letters."""
    if not isinstance(args, dict):
        return args
    return {name: json.dumps(value, ensure_ascii=False) if name in names and isinstance(value, (list, dict)) else value
            for name, value in args.items()}
