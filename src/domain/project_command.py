"""The `$project` command (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.6, §5.7 "Attaching"): its grammar, parsed here, and
the reply the service hands the handler to render. Pure: stdlib only.

The input is the command as the chat dispatcher passes it: lower-cased, without the `$`, the first word `project`::

    project                                     -> STATUS
    project list                                -> LIST
    project off                                 -> OFF
    project help [...]                          -> HELP (the short command list and the guide's link; words after it
                                                   are ignored)
    project model|brief|rules ...               -> NOT_YET (reserved words: nothing behind them yet)
    project save <code>                         -> SAVE (the owner's save of a project draft)
    project add <module-spec>                   -> ADD (exactly one module)
    project mode <value>                        -> MODE (exactly one word: a mode of the project's type)
    project mode <Sn> <value>                   -> MODE of a subproject (`Sn` its id as `$project` shows it, any case)
    project subprojects                         -> SUBPROJECTS (every subproject of the channel's project, closed too)
    project <slug> [<type> [<module-spec> ...]] -> BIND (modules only after a type)

A module spec is `name` or `name:item,item,...`, split at the first `:` only (a field spec may carry its own `:date`).
An item `key=value` sets the current key and adds the value to it; an item with no `=` adds a value to the current key
(`fields=role,contact`). A key given twice adds to its values. The reserved words are taken by the first position, so
none of them can name a project.

The module holds several small types of one concept (the command) on purpose, waiving the one-public-class rule.
"""
import re
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Dict, List, Mapping, Optional, Tuple, Union

from .project import is_valid_slug
from .project_composition import ModuleSpec
from .project_template import TemplateError
from .subproject import SUBPROJECT_ID
from .ui_messages import UIMessage

COMMAND_WORD = "project"
RESERVED_WORDS = frozenset({"add", "brief", "help", "list", "mode", "model", "off", "rules", "save", "subprojects"})
NOT_YET_WORDS = frozenset({"brief", "model", "rules"})
PREFIX_PARAM = "prefix"

_KEY = re.compile(r"[a-z][a-z0-9_]*")


class ProjectCommandKind(str, Enum):
    STATUS = "status"
    LIST = "list"
    OFF = "off"
    NOT_YET = "not_yet"
    ADD = "add"
    BIND = "bind"
    SAVE = "save"
    MODE = "mode"
    HELP = "help"
    SUBPROJECTS = "subprojects"


@dataclass(frozen=True)
class ModuleArg:
    """A module as the owner named it: its name and each key's values, in the order given."""
    name: str
    values: Tuple[Tuple[str, Tuple[str, ...]], ...] = ()

    def render(self) -> str:
        """The spec in the grammar's own form (`catalogue:kind=people,fields=role,contact`)."""
        if not self.values:
            return self.name
        return f"{self.name}:" + ",".join(f"{key}={','.join(vals)}" for key, vals in self.values)


@dataclass(frozen=True)
class ProjectCommand:
    kind: ProjectCommandKind
    slug: Optional[str] = None
    project_type: Optional[str] = None
    modules: Tuple[ModuleArg, ...] = ()
    word: Optional[str] = None      # the reserved word of NOT_YET
    code: Optional[str] = None      # the draft code of SAVE
    mode: Optional[str] = None      # the mode word of MODE
    subproject: Optional[str] = None    # the subproject id of MODE, upper case (None: the project's own)


class ProjectCommandError(ValueError):
    """The command does not parse: `reason` "usage" (its shape) or "slug" (`value` cannot name a project)."""

    def __init__(self, reason: str, value: str = "") -> None:
        super().__init__(f"{reason}: {value}" if value else reason)
        self.reason = reason
        self.value = value


FieldValue = Union[str, UIMessage, "ProjectReply"]


@dataclass(frozen=True)
class ProjectReply:
    """What the handler renders: each line a UI message with its fields, the lines joined by a blank line. A field
    value is a text, a UI message (rendered with no fields: `no channel`), or a reply whose lines are rendered and
    joined by a line break (the list of projects)."""
    lines: Tuple[Tuple[UIMessage, Mapping[str, FieldValue]], ...]

    @classmethod
    def of(cls, message: UIMessage, **fields: FieldValue) -> "ProjectReply":
        return cls(((message, dict(fields)),))

    def then(self, message: UIMessage, **fields: FieldValue) -> "ProjectReply":
        return ProjectReply(self.lines + ((message, dict(fields)),))

    def __add__(self, other: "ProjectReply") -> "ProjectReply":
        return ProjectReply(self.lines + other.lines)

    def messages(self) -> Tuple[UIMessage, ...]:
        """The UI message of each line, in order."""
        return tuple(message for message, _ in self.lines)

    def render(self, text: Callable[[UIMessage, Mapping[str, str]], str], separator: str = "\n\n") -> str:
        """The reply as one text: each line's message rendered by `text` with its fields rendered first."""
        return separator.join(text(message, {key: _field_text(value, text) for key, value in fields.items()})
                              for message, fields in self.lines)


@dataclass(frozen=True)
class ProjectApplied:
    """What the save of a projects specialist's proposal came to: `done` when it wrote what it proposed; `reply` the
    `$project` answer of what happened (the creation or the bind, or why not)."""
    done: bool
    reply: ProjectReply


def _field_text(value: FieldValue, text: Callable[[UIMessage, Mapping[str, str]], str]) -> str:
    if isinstance(value, ProjectReply):
        return value.render(text, "\n")
    if isinstance(value, UIMessage):
        return text(value, {})
    return value


def parse_project_command(command: str) -> ProjectCommand:
    """The parsed command; ProjectCommandError for any other shape (module docstring)."""
    tokens = command.split()
    if tokens[:1] != [COMMAND_WORD]:
        raise ProjectCommandError("usage")
    args = tokens[1:]
    if not args:
        return ProjectCommand(ProjectCommandKind.STATUS)
    head, rest = args[0], args[1:]
    if head in NOT_YET_WORDS:
        return ProjectCommand(ProjectCommandKind.NOT_YET, word=head)
    if head == "help":
        return ProjectCommand(ProjectCommandKind.HELP)
    if head in ("list", "off"):
        if rest:
            raise ProjectCommandError("usage")
        return ProjectCommand(ProjectCommandKind.LIST if head == "list" else ProjectCommandKind.OFF)
    if head == "save":
        if len(rest) != 1:
            raise ProjectCommandError("usage")
        return ProjectCommand(ProjectCommandKind.SAVE, code=rest[0])
    if head == "mode":
        if len(rest) == 2 and SUBPROJECT_ID.fullmatch(rest[0].upper()) is not None:
            return ProjectCommand(ProjectCommandKind.MODE, mode=rest[1], subproject=rest[0].upper())
        if len(rest) != 1:
            raise ProjectCommandError("usage")
        return ProjectCommand(ProjectCommandKind.MODE, mode=rest[0])
    if head == "subprojects":
        if rest:
            raise ProjectCommandError("usage")
        return ProjectCommand(ProjectCommandKind.SUBPROJECTS)
    if head == "add":
        if len(rest) != 1:
            raise ProjectCommandError("usage")
        return ProjectCommand(ProjectCommandKind.ADD, modules=(parse_module_arg(rest[0]),))
    if not is_valid_slug(head):
        raise ProjectCommandError("slug", head)
    project_type = rest[0] if rest else None
    if project_type is not None and (":" in project_type or "=" in project_type):
        raise ProjectCommandError("usage")      # a module spec where the type goes: modules come only after a type
    return ProjectCommand(ProjectCommandKind.BIND, slug=head, project_type=project_type,
                          modules=tuple(parse_module_arg(token) for token in rest[1:]))


def parse_module_arg(token: str) -> ModuleArg:
    """One module spec (module docstring); ProjectCommandError("usage") for an empty item, a value before any key, a
    bad key or an empty value."""
    name, sep, tail = token.partition(":")
    if not name or (sep and not tail):
        raise ProjectCommandError("usage")
    values: Dict[str, List[str]] = {}
    key: Optional[str] = None
    for item in tail.split(",") if tail else []:
        if not item:
            raise ProjectCommandError("usage")
        if "=" in item:
            key, _, value = item.partition("=")
            if not _KEY.fullmatch(key):
                raise ProjectCommandError("usage")
        elif key is None:
            raise ProjectCommandError("usage")
        else:
            value = item
        if not value:
            raise ProjectCommandError("usage")
        values.setdefault(key, []).append(value)
    return ModuleArg(name, tuple((k, tuple(v)) for k, v in values.items()))


def module_params(spec: ModuleSpec, arg: ModuleArg) -> Dict[str, Union[str, List[str]]]:
    """The parameters as stored on `AttachedModule`: a list parameter of the spec takes its values as a list; any other
    key one value (two or more: TemplateError). `prefix` is upper-cased (the dispatcher lower-cased the command; prefixes
    are upper-case). A key the spec does not know passes through, so composition refuses it naming the known ones."""
    lists = {p.name for p in spec.parameters if p.is_list}
    params: Dict[str, Union[str, List[str]]] = {}
    for key, values in arg.values:
        if key in lists:
            params[key] = list(values)
            continue
        if len(values) != 1:
            raise TemplateError(f"parameter {key!r} takes one value")
        params[key] = values[0].upper() if key == PREFIX_PARAM else values[0]
    return params
