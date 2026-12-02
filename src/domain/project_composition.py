"""A project's template composed from the shared core, one type pack and the attached modules (PROJECT_CHANNELS_RFC
§5.7). Pure: stdlib only, no I/O.

Why: a template named after a topic fits one project; what a project needs from its files follows from the shape of
the work. So code holds one core of `state.md` sections, a type (Goal, Work, Area, Case) is a preset over it — a pack of
sections placed inside the core, its status values, log tags, registries and the catalogue instances it expects — and
a module (Catalogue, Learning) is data attached to any type, with parameters. The packs and modules are data: the
loader (composition layer) reads a type's `template.yaml` and a module's `module.yaml` and hands the loaded mappings to
`parse_type_pack` and `parse_module_spec`; this module never touches a file.

The core, in order (§5.7): Passport (code view) · Brief, titled by the pack (Standard in an Area; owner-only) · Focus
· Due (code view; absent in a pack without one unless a module brings it, as Learning does in a Work) · the pack ·
Decisions in force (`D`) · Open questions (`OQ`) · Next step · the modules' sections in attach order · Handoff (always
last). Log tags: the core's (`decision`, `question`, `proposal`, `retired`), the pack's, the modules', once each.

`compose_template` builds the mapping `project_template.parse_project_template` reads and parses it, so a composed
template meets every rule of a hand-written one: an id prefix used twice (a catalogue colliding with a pack, two
catalogues of one kind) is refused with the reason, at creation or at attach.

A module's registry entries may hold placeholders filled from its parameters: `{name}` in a text takes that string
parameter, and a fields item that is exactly `{name}` splices that list parameter (nothing when it is not given).
`{prefix}` is special: the `prefix` parameter when given, else the fixed prefix the pack expects for that `kind`
(characters `CH`, sources `SR`, ...), else the kind's first two letters upper-cased. A catalogue's prefix is at least two
letters (`project_template` refuses a shorter one).

Pack shape (unknown keys refused)::

    type: goal | work | area | case
    max_chars: <positive int>          # the state.md size cap
    brief_heading: <text>              # optional, default "Brief"
    has_due: <bool>                    # optional, default true (Work: false)
    sections: [<section>, ...]         # the pack, placed after Due; optional
    status_values: [<word>, ...]
    close_statuses: [<word>, ...]      # optional: what the owner's close records (never the first, the live status)
    log_tags: [<tag>, ...]             # optional
    ledgers: [<ledger>, ...]           # optional: the type's own registries (Case's chronology)
    catalogues: {<kind>: <prefix>}     # optional: the catalogue instances it expects, with fixed prefixes
    notes_folder: <slug>               # optional: the append-only notes (Area: topics)

Module shape::

    name: <slug>
    parameters: [{name: <field name>, required: <bool>, list: <bool>}, ...]   # optional
    sections: [<section>, ...]         # optional, placed before Handoff
    ledgers: [<ledger with placeholders>, ...]   # optional
    log_tags: [<tag>, ...]             # optional
    brings_due: <bool>                 # optional, default false
    settings: {<key>: <int>}           # optional (project_template.TEMPLATE_SETTINGS)

The module holds several small types of one concept (the composition) on purpose, waiving the one-public-class rule.
"""
import re
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple, Union

from .project_template import (
    RETIRED_TAG,
    CodeView,
    LedgerFile,
    ProjectTemplate,
    ProjectType,
    SectionClass,
    StateSection,
    TemplateError,
    parse_ledger,
    parse_project_template,
    parse_state_section,
)

PASSPORT_HEADING = "Passport"
BRIEF_HEADING = "Brief"
FOCUS_HEADING = "Focus"
DUE_HEADING = "Due"
DECISIONS_HEADING = "Decisions in force"
QUESTIONS_HEADING = "Open questions"
NEXT_STEP_HEADING = "Next step"
HANDOFF_HEADING = "Handoff"
DECISIONS_MAX_ITEMS = 30
QUESTIONS_MAX_ITEMS = 20
CORE_LOG_TAGS: Tuple[str, ...] = ("decision", "question", "proposal", RETIRED_TAG)
LOG_LINE_FORMAT = "- {date} [{tag}] {text}"

ParamValue = Union[str, Tuple[str, ...]]

_PLACEHOLDER = re.compile(r"\{([a-z][a-z0-9_]*)\}")
_PREFIX_PARAM = "prefix"
_KIND_PARAM = "kind"
_KIND = re.compile(r"[a-z][a-z0-9-]*")


@dataclass(frozen=True)
class TypePack:
    """A project type: its sections inside the core, its status values (`close_statuses`: those the owner's close of a
    project records; a type without them cannot be closed), log tags, own registries, the catalogue instances it
    expects (kind -> fixed prefix) and its notes folder."""

    project_type: ProjectType
    max_chars: int
    status_values: Tuple[str, ...]
    sections: Tuple[StateSection, ...] = ()
    log_tags: Tuple[str, ...] = ()
    brief_heading: str = BRIEF_HEADING
    has_due: bool = True
    ledgers: Tuple[LedgerFile, ...] = ()
    catalogues: Mapping[str, str] = dataclass_field(default_factory=dict)
    notes_folder: Optional[str] = None
    close_statuses: Tuple[str, ...] = ()


@dataclass(frozen=True)
class ModuleParameter:
    """A parameter a module takes at attach; a list parameter holds several values (a catalogue's own fields)."""

    name: str
    required: bool = False
    is_list: bool = False


@dataclass(frozen=True)
class ModuleSpec:
    """A module: data attached to any type — its parameters, sections, registry entries (with placeholders), log tags,
    whether it brings the Due section, and its settings."""

    name: str
    parameters: Tuple[ModuleParameter, ...] = ()
    sections: Tuple[StateSection, ...] = ()
    ledgers: Tuple[Mapping[str, Any], ...] = ()
    log_tags: Tuple[str, ...] = ()
    brings_due: bool = False
    settings: Mapping[str, int] = dataclass_field(default_factory=dict)


@dataclass(frozen=True)
class ModuleAttachment:
    """One module attached to a project with its parameters (a catalogue may be attached several times)."""

    module: ModuleSpec
    params: Mapping[str, ParamValue] = dataclass_field(default_factory=dict)


def core_before_pack(pack: TypePack, *, with_due: bool) -> Tuple[StateSection, ...]:
    """Passport, Brief (as the pack titles it), Focus and, when shown, Due."""
    sections = [StateSection(PASSPORT_HEADING, SectionClass.REGENERATED, view=CodeView.PASSPORT),
                StateSection(pack.brief_heading, SectionClass.OWNER_ONLY),
                StateSection(FOCUS_HEADING, SectionClass.REGENERATED)]
    if with_due:
        sections.append(StateSection(DUE_HEADING, SectionClass.REGENERATED, view=CodeView.DUE))
    return tuple(sections)


CORE_AFTER_PACK: Tuple[StateSection, ...] = (
    StateSection(DECISIONS_HEADING, SectionClass.ITEMISED, id_prefix="D", max_items=DECISIONS_MAX_ITEMS),
    StateSection(QUESTIONS_HEADING, SectionClass.ITEMISED, id_prefix="OQ", max_items=QUESTIONS_MAX_ITEMS),
    StateSection(NEXT_STEP_HEADING, SectionClass.REGENERATED),
)
CORE_LAST = StateSection(HANDOFF_HEADING, SectionClass.REGENERATED)


def parse_type_pack(raw: Any) -> TypePack:
    """A type's `template.yaml` (already loaded) as a pack; raises TemplateError naming the first bad field."""
    top = _mapping(raw, "pack")
    _known(top, "pack", required=("type", "max_chars", "status_values"),
           optional=("brief_heading", "has_due", "sections", "log_tags", "ledgers", "catalogues", "notes_folder",
                     "close_statuses"))
    try:
        project_type = ProjectType(top["type"])
    except ValueError:
        raise TemplateError(f"pack.type: must be one of {[t.value for t in ProjectType]}") from None
    catalogues: Dict[str, str] = {}
    for kind, prefix in _mapping(top.get("catalogues", {}), "pack.catalogues").items():
        if not isinstance(kind, str) or not _KIND.fullmatch(kind):
            raise TemplateError(f"pack.catalogues: {kind!r} is not a kind (lower-case letters, digits, '-')")
        if not isinstance(prefix, str) or not re.fullmatch(r"[A-Z]{2,3}", prefix):
            raise TemplateError(f"pack.catalogues.{kind}: a catalogue's prefix is two or three upper-case letters")
        catalogues[kind] = prefix
    brief = top.get("brief_heading", BRIEF_HEADING)
    if not isinstance(brief, str) or not brief.strip() or not brief.isascii() or "\n" in brief:
        raise TemplateError("pack.brief_heading: must be one line of ASCII")
    notes = top.get("notes_folder")
    if notes is not None and (not isinstance(notes, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", notes)):
        raise TemplateError("pack.notes_folder: must be lower-case letters, digits and hyphens")
    status_values = tuple(_strings(top["status_values"], "pack.status_values"))
    close_statuses = tuple(_strings(top.get("close_statuses", []), "pack.close_statuses"))
    for word in close_statuses:
        # A close records where the work ended: one of the type's own words, never its first (the live one).
        if word not in status_values[1:]:
            raise TemplateError(f"pack.close_statuses: {word!r} is not one of the status values after the first "
                                f"({list(status_values[1:])})")
    return TypePack(
        project_type=project_type, max_chars=_positive(top["max_chars"], "pack.max_chars"),
        status_values=status_values, close_statuses=close_statuses,
        sections=tuple(parse_state_section(s, f"pack.sections[{i}]")
                       for i, s in enumerate(_list(top.get("sections", []), "pack.sections"))),
        log_tags=tuple(_strings(top.get("log_tags", []), "pack.log_tags")), brief_heading=brief.strip(),
        has_due=_bool(top.get("has_due", True), "pack.has_due"),
        ledgers=tuple(parse_ledger(entry, f"pack.ledgers[{i}]")
                      for i, entry in enumerate(_list(top.get("ledgers", []), "pack.ledgers"))),
        catalogues=catalogues, notes_folder=notes)


def parse_module_spec(raw: Any) -> ModuleSpec:
    """A module's `module.yaml` (already loaded) as a spec; raises TemplateError naming the first bad field. Its
    registry entries keep their placeholders until composition, where they are parsed in full."""
    top = _mapping(raw, "module")
    _known(top, "module", required=("name",),
           optional=("parameters", "sections", "ledgers", "log_tags", "brings_due", "settings"))
    name = top["name"]
    if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9-]*", name):
        raise TemplateError("module.name: must be lower-case letters, digits and hyphens")
    parameters: List[ModuleParameter] = []
    for index, entry in enumerate(_list(top.get("parameters", []), "module.parameters")):
        where = f"module.parameters[{index}]"
        param = _mapping(entry, where)
        _known(param, where, required=("name",), optional=("required", "list"))
        param_name = param["name"]
        if not isinstance(param_name, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", param_name):
            raise TemplateError(f"{where}.name: must be lower-case letters, digits and '_'")
        if any(p.name == param_name for p in parameters):
            raise TemplateError(f"{where}.name: {param_name!r} is listed twice")
        parameters.append(ModuleParameter(param_name, _bool(param.get("required", False), f"{where}.required"),
                                          _bool(param.get("list", False), f"{where}.list")))
    ledgers = tuple(_mapping(entry, f"module.ledgers[{i}]")
                    for i, entry in enumerate(_list(top.get("ledgers", []), "module.ledgers")))
    settings = _mapping(top.get("settings", {}), "module.settings")
    for key, value in settings.items():
        if not isinstance(key, str) or isinstance(value, bool) or not isinstance(value, int):
            raise TemplateError(f"module.settings.{key}: must be an integer (checked against the template at "
                                "composition)")
    return ModuleSpec(
        name=name, parameters=tuple(parameters),
        sections=tuple(parse_state_section(s, f"module.sections[{i}]")
                       for i, s in enumerate(_list(top.get("sections", []), "module.sections"))),
        ledgers=ledgers, log_tags=tuple(_strings(top.get("log_tags", []), "module.log_tags")),
        brings_due=_bool(top.get("brings_due", False), "module.brings_due"), settings=dict(settings))


def compose_template(name: str, pack: TypePack, modules: Sequence[ModuleAttachment] = ()) -> ProjectTemplate:
    """The project's template: the core with the pack, each module's sections before Handoff, the tags and registries
    of all three. Raises TemplateError with the reason when the composition is invalid (a parameter missing or
    unknown, a placeholder with no value, a prefix used twice, a setting given two values)."""
    resolved = [_resolve_ledgers(index, attachment, pack) for index, attachment in enumerate(modules)]
    with_due = pack.has_due or any(a.module.brings_due for a in modules)
    sections = [*core_before_pack(pack, with_due=with_due), *pack.sections, *CORE_AFTER_PACK,
                *(s for a in modules for s in a.module.sections), CORE_LAST]
    tags: List[str] = []
    for tag in (*CORE_LOG_TAGS, *pack.log_tags, *(t for a in modules for t in a.module.log_tags)):
        if tag not in tags:
            tags.append(tag)
    settings: Dict[str, int] = {}
    for attachment in modules:
        for key, value in attachment.module.settings.items():
            if settings.setdefault(key, value) != value:
                raise TemplateError(f"settings.{key}: modules set it to {settings[key]} and {value}")
    mapping: Dict[str, Any] = {
        "name": name,
        "type": pack.project_type.value,
        "status_values": list(pack.status_values),
        "state": {"max_chars": pack.max_chars, "sections": [section_mapping(s) for s in sections]},
        "log": {"tags": tags, "line_format": LOG_LINE_FORMAT},
        "ledgers": [ledger_mapping(ledger) for ledger in pack.ledgers] + [entry for group in resolved
                                                                           for entry in group],
    }
    if pack.notes_folder is not None:
        mapping["notes_folder"] = pack.notes_folder
    if settings:
        mapping["settings"] = settings
    return parse_project_template(mapping)


def section_mapping(section: StateSection) -> Dict[str, Any]:
    """A section as the template mapping writes it."""
    entry: Dict[str, Any] = {"heading": section.heading, "class": section.section_class.value}
    if section.id_prefix is not None:
        entry["id_prefix"] = section.id_prefix
        entry["max_items"] = section.max_items
    if section.fields:
        entry["fields"] = [spec.spec_text() for spec in section.fields]
    if section.view is not None:
        entry["view"] = section.view.value
    return entry


def ledger_mapping(ledger: LedgerFile) -> Dict[str, Any]:
    """A registry as the template mapping writes it."""
    entry: Dict[str, Any] = {"path": ledger.path, "id_prefix": ledger.id_prefix}
    if ledger.role is not None:
        entry["role"] = ledger.role.value
    if ledger.fields:
        entry["fields"] = [spec.spec_text() for spec in ledger.fields]
    return entry


# --- the parameters and placeholders ---------------------------------------------------------------------------------

def _resolve_ledgers(index: int, attachment: ModuleAttachment, pack: TypePack) -> List[Dict[str, Any]]:
    module, params = attachment.module, attachment.params
    where = f"modules[{index}] ({module.name})"
    declared = {p.name: p for p in module.parameters}
    for key, value in params.items():
        param = declared.get(key)
        if param is None:
            raise TemplateError(f"{where}: unknown parameter {key!r}; known: {sorted(declared)}")
        if param.is_list != isinstance(value, tuple):
            raise TemplateError(f"{where}: parameter {key!r} must be {'a list' if param.is_list else 'one value'}")
        for text in value if isinstance(value, tuple) else (value,):
            if not isinstance(text, str) or not text.strip() or "\n" in text or not text.isascii():
                raise TemplateError(f"{where}: parameter {key!r} must hold one-line ASCII text")
    for param in module.parameters:
        if param.required and param.name not in params:
            raise TemplateError(f"{where}: parameter {param.name!r} is required")
    lists = {p.name for p in module.parameters if p.is_list}
    return [_fill(entry, params, lists, pack, f"{where}.ledgers[{i}]") for i, entry in enumerate(module.ledgers)]


def _prefix(params: Mapping[str, ParamValue], pack: TypePack) -> Optional[str]:
    given = params.get(_PREFIX_PARAM)
    if isinstance(given, str):
        return given
    kind = params.get(_KIND_PARAM)
    if not isinstance(kind, str):
        return None
    return pack.catalogues.get(kind, kind[:2].upper())


def _substitute(text: str, params: Mapping[str, ParamValue], pack: TypePack, where: str) -> str:
    def value(found: "re.Match[str]") -> str:
        name = found.group(1)
        given = _prefix(params, pack) if name == _PREFIX_PARAM else params.get(name)
        if not isinstance(given, str):
            raise TemplateError(f"{where}: {{{name}}} has no value; give the parameter {name!r}")
        return given
    return _PLACEHOLDER.sub(value, text)


def _fill(entry: Any, params: Mapping[str, ParamValue], lists: Set[str], pack: TypePack, where: str) -> Any:
    """`entry` with its placeholders filled; a list item that is exactly a list parameter's placeholder splices it."""
    if isinstance(entry, str):
        return _substitute(entry, params, pack, where)
    if isinstance(entry, list):
        out: List[Any] = []
        for item in entry:
            whole = _PLACEHOLDER.fullmatch(item) if isinstance(item, str) else None
            if whole is not None and whole.group(1) in lists:
                out.extend(params.get(whole.group(1), ()))
            else:
                out.append(_fill(item, params, lists, pack, where))
        return out
    if isinstance(entry, Mapping):
        return {key: _fill(value, params, lists, pack, f"{where}.{key}") for key, value in entry.items()}
    return entry


# --- shape helpers ---------------------------------------------------------------------------------------------------

def _mapping(value: Any, where: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise TemplateError(f"{where}: must be a mapping")
    return value


def _list(value: Any, where: str) -> List[Any]:
    if not isinstance(value, list):
        raise TemplateError(f"{where}: must be a list")
    return value


def _known(value: Mapping[str, Any], where: str, required: Tuple[str, ...], optional: Tuple[str, ...] = ()) -> None:
    for key in required:
        if key not in value:
            raise TemplateError(f"{where}.{key}: required")
    for key in value:
        if key not in required and key not in optional:
            raise TemplateError(f"{where}.{key}: unknown field")


def _positive(value: Any, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise TemplateError(f"{where}: must be a positive integer")
    return value


def _bool(value: Any, where: str) -> bool:
    if not isinstance(value, bool):
        raise TemplateError(f"{where}: must be true or false")
    return value


def _strings(value: Any, where: str) -> List[str]:
    """A list of text values; their form is checked when the composed template is parsed."""
    items = _list(value, where)
    if not all(isinstance(item, str) for item in items):
        raise TemplateError(f"{where}: must be a list of text values")
    return items

