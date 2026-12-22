"""The parsed `template.yaml` of a project template package (PROJECT_CHANNELS_RFC §5.7). Pure: stdlib only, no I/O.

A project's `state.md` is written by the fold only (§5.5), and the fold is checked by code against this spec: the
sections in fixed order, each with its class, the item id prefix and cap of every itemised section, the size cap of
`state.md`, the log tag vocabulary and line format, and the ledger files the agent writes while working. The loader
(composition) reads the YAML file; `parse_project_template` takes the already-loaded mapping, so this module never
touches a file. Every validation error names the field it is about (`state.sections[2].max_items: ...`), because the
author of a template reads it at startup.

Structure is ASCII English (headings, ids, tags, keys, dates); content is in the language of the work (§5.7).

The module holds several small types of one concept (the template spec) on purpose, waiving the one-public-class rule.

Shape of the mapping (unknown keys are refused, so a typo never passes silently)::

    name: <slug>
    type: goal | work | area | case | learning   # optional; a composed template carries it (project_composition)
    status_values: [<word>, ...]        # optional; required with `type`: the values the fold may propose
    close_statuses: [<word>, ...]       # optional: statuses of `status_values` only the owner's close sets
    status_owner: coaching              # optional, with a type: a coaching programme keeps the Passport's status line,
                                        # so the fold carries it through and proposes none (project_fold)
    notes_folder: <slug>                # optional: the type's append-only notes folder (Goal: notes, Area: topics)
    settings: {<key>: <int>, ...}       # optional; keys in TEMPLATE_SETTINGS (a module's numbers, e.g. Learning's)
    state:
      max_chars: <positive int>
      sections:                       # in the order they appear in state.md
        - heading: <text>
          class: regenerated | itemised | owner_only
          id_prefix: <A-Z, 1-3 letters>  # itemised only
          max_items: <positive int>      # itemised only
          fields: [<field spec>, ...]    # itemised only, optional: the item line's fields after the id
          view: passport | due | gaps | recurring_mistakes   # regenerated only, optional: written by code
          max_lines: <positive int>      # regenerated and model-written only, optional: the most non-blank lines
    log:
      tags: [<tag>, ...]              # must hold `retired` when a section is itemised
      line_format: "<text with {date}, {tag} and {text} once each>"
    ledgers:                          # optional: the registries (§5.7)
      - path: <file>.md
        id_prefix: <A-Z, 1-3 letters>
        role: catalogue | review | mistakes | chronology | words | blocks   # optional: which generic checks and
                                                                            # views apply
        fields: [<field spec>, ...]                        # optional: the record's fields after the id
        writer: tool                                       # optional, with fields: only a tool writes its records;
                                                           # the workspace tool's text writes to it are refused
        rules: <a LedgerRules object>                      # optional, with fields: a type's rules for the line
                                                           # (`LedgerRules`); the template loader puts them here from
                                                           # the name the type's `template.yaml` gives

A field spec is `name` (text), `name:date` (ISO date), `name:int`, `name:cadence` (`<n>d`, `<n>w` or `<n>m`),
`name:time` (`HH:MM`, 24 hours) or `name:a|b|c` (one of the words). A record or item line is its id followed by its fields, each led by ` · `
(`CH3 · Name one · - · active`); `-` stands for an empty field. A `status` field never is empty, and its value
`merged` is written `merged→<id>`, naming the record it was merged into.

A registry is a keyed file outside `state.md` (§5.7): one record per line led by its id, edited in place by id, never
deleted. Its role picks the generic code that runs on it: a catalogue's duplicate-name check, review's Leitner step
(code owns its `box`, `due` and `lapses`), the mistakes and review lines of the Recurring mistakes view, and the
chronology's append-only rows and Gaps view; Learning's words, and the blocks of its topics, whose status code
computes from the words (`topic_map`). A ledger with no fields is a reserved prefix only (the B1 shape).

A ledger may carry a type's rules for its line (`LedgerRules`, COACHING_PLATFORM_RFC §6.2 row 11): the fields it must
declare with their kinds, the fields only code writes, the value code gives such a field on a new line, and what keeps
a line whose fields parse from being a record. The registry code reads them whoever calls (the fold, a record tool, a
reader), and the generic defaults hold for a ledger without them. The format stays on the type's side: Learning's
words line is `coaching_types/learning/ledger_rules.py`, which its `template.yaml` names and the template loader
resolves, so this module names no type's format.

A registry may grow optional fields at the end of its declaration: a line written before reads the fields it lacks as
empty (`read_record_fields`), so a template that grows does not turn the lines already written into unparsed ones; the
next write of the line writes it whole.
"""
import re
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from datetime import date
from enum import Enum
from typing import Any, Awaitable, Callable, Dict, List, Mapping, Optional, Protocol, Tuple, runtime_checkable

STATE_FILE = "state.md"
LOG_FILE = "log.md"
RULES_FILE = "rules.md"     # the owner's own lines: no registry may point at it (only the owner writes it)
SECTION_HEADING_PREFIX = "## "
RETIRED_TAG = "retired"
QUARANTINED_TAG = "quarantined"  # code moves a registry line it cannot read to the log under this tag
MODE_TAG = "mode"  # code writes one line per confirmed mode change (never in a template's `log_tags`)
SUBPROJECT_TAG = "subproject"  # code writes one line per confirmed change of the project's subprojects (never listed)
CODE_ONLY_TAGS = frozenset({QUARANTINED_TAG, MODE_TAG, SUBPROJECT_TAG})  # tags a log line may carry without the template listing them
FIELD_SEPARATOR = " · "
EMPTY_FIELD = "-"
MERGED_STATUS = "merged"
MERGED_MARK = "→"
STATUS_FIELD = "status"
# The class every coaching type is in (a type pack's `coaching: true`, `project_composition`): what a system skill's
# `project_types` names to reach every coaching type without naming one, and the owner a pack's `mode_owner` names
# (COACHING_PLATFORM_RFC §5.7). No `ProjectType` has this value.
COACHING_CLASS = "coaching"
TOOL_WRITER = "tool"      # a registry's `writer: tool`: only a tool writes its records, never a text write
# The numbers a module may set on a template, with the floor each must meet.
TEMPLATE_SETTINGS: Mapping[str, int] = {"review_window_days": 0, "leech_lapses": 1}

_SLUG = re.compile(r"[a-z0-9][a-z0-9-]*")
_ID_PREFIX = re.compile(r"[A-Z]{1,3}")
_TAG = re.compile(r"[a-z][a-z0-9_-]*")
_LEDGER_PATH = re.compile(r"[a-z0-9][a-z0-9_-]*\.md")
_FIELD_NAME = re.compile(r"[a-z][a-z0-9_]*")
_CHOICE = re.compile(r"[a-z][a-z0-9_-]*")
_CADENCE = re.compile(r"([1-9]\d*)([dwm])")
_TIME = re.compile(r"(\d{2}):(\d{2})")
_ANY_ID = re.compile(r"[A-Z]{1,3}\d+")
_CANONICAL_ID = re.compile(r"[A-Z]{1,3}[1-9]\d*")
REQUIRED_MARK = "!"
_PLACEHOLDERS = ("date", "tag", "text")
_PLACEHOLDER_RE = re.compile(r"\{(date|tag|text)\}")


class TemplateError(ValueError):
    """A `template.yaml` that does not describe a usable template; the message starts with the field's path."""


class SectionClass(str, Enum):
    """How the fold treats a `state.md` section: rewrite it whole, merge its items by id, or never touch it."""

    REGENERATED = "regenerated"
    ITEMISED = "itemised"
    OWNER_ONLY = "owner_only"


class CodeView(str, Enum):
    """A regenerated section whose text code derives from dates, counts or registries; the model never writes it."""

    PASSPORT = "passport"
    DUE = "due"
    GAPS = "gaps"
    RECURRING_MISTAKES = "recurring_mistakes"


class ProjectType(str, Enum):
    """The shape of the work (§5.7): what the project mainly holds; each has its own Due view and checks."""

    GOAL = "goal"
    WORK = "work"
    AREA = "area"
    CASE = "case"
    LEARNING = "learning"


class RegistryRole(str, Enum):
    """Which generic code the fold core runs on a registry (a module brings no code of its own)."""

    CATALOGUE = "catalogue"
    REVIEW = "review"
    MISTAKES = "mistakes"
    CHRONOLOGY = "chronology"
    WORDS = "words"            # Learning's words: its line's format is the ledger's rules (`LedgerFile.rules`)
    BLOCKS = "blocks"          # Learning's topic map: one record per block of a topic; its status is code's (`topic_map`)


class FieldKind(str, Enum):
    """The value a field holds; code reads the typed ones (dates for Due, ints for Leitner) and checks them."""

    TEXT = "text"
    DATE = "date"
    INT = "int"
    CADENCE = "cadence"
    TIME = "time"
    CHOICE = "choice"


@dataclass(frozen=True)
class FieldSpec:
    """One field of an item or record line; `choices` is set for a CHOICE field only; a `required` field is never
    empty (written `name!` or `name:kind!`)."""

    name: str
    kind: FieldKind = FieldKind.TEXT
    choices: Tuple[str, ...] = ()
    required: bool = False

    def spec_text(self) -> str:
        """The field as written in a template (`due:date`, `status:active|inactive|merged`, `target:date!`)."""
        mark = REQUIRED_MARK if self.required else ""
        if self.kind is FieldKind.TEXT:
            return self.name + mark
        if self.kind is FieldKind.CHOICE:
            return f"{self.name}:{'|'.join(self.choices)}{mark}"
        return f"{self.name}:{self.kind.value}{mark}"

    def accepts(self, value: str) -> bool:
        """Whether `value` (empty for `-`) is valid here. A `status` field and a required one must hold something."""
        if not value:
            return self.name != STATUS_FIELD and not self.required
        if self.kind is FieldKind.DATE:
            return parse_iso_date(value) is not None
        if self.kind is FieldKind.INT:
            return value.isascii() and value.isdigit()
        if self.kind is FieldKind.CADENCE:
            return _CADENCE.fullmatch(value) is not None
        if self.kind is FieldKind.TIME:
            return parse_clock_time(value) is not None
        if self.kind is FieldKind.CHOICE:
            if value in self.choices and value != MERGED_STATUS:
                return True
            target = merged_target(value)
            return target is not None and MERGED_STATUS in self.choices
        return True


def parse_iso_date(text: str) -> Optional[date]:
    """`YYYY-MM-DD` as a date, or None (any other form, including a datetime, is refused)."""
    if len(text) != 10:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def parse_clock_time(text: str) -> Optional[Tuple[int, int]]:
    """`HH:MM` (24 hours, two digits each) as (hour, minute), or None."""
    found = _TIME.fullmatch(text)
    if found is None:
        return None
    hour, minute = int(found.group(1)), int(found.group(2))
    return (hour, minute) if hour < 24 and minute < 60 else None


def is_canonical_id(text: str) -> bool:
    """An id in its one written form: prefix and a number with no leading zero (`D1`, never `D01`)."""
    return _CANONICAL_ID.fullmatch(text) is not None


def canonical_id(text: str) -> str:
    """The canonical form of an id (`D01` -> `D1`), so two spellings of one number are one id."""
    found = re.fullmatch(r"([A-Z]+)(\d+)", text)
    return f"{found.group(1)}{int(found.group(2))}" if found else text


def merged_target(value: str) -> Optional[str]:
    """The id a `merged→<id>` status names, or None when `value` is not that form."""
    head, mark, target = value.partition(MERGED_MARK)
    if head == MERGED_STATUS and mark and _ANY_ID.fullmatch(target):
        return target
    return None


def cadence_parts(text: str) -> Optional[Tuple[int, str]]:
    """The (count, unit) of a cadence (`2w` -> (2, 'w')), or None."""
    found = _CADENCE.fullmatch(text)
    return (int(found.group(1)), found.group(2)) if found else None


def breaks_fields(value: str) -> bool:
    """Whether `value` (stripped) cannot stand as one field of a line: it holds the separator ` · `, ends with ` ·`
    (which runs into the separator after it) or begins with `·` (which `split_fields` drops from a line's first field).
    A `·` anywhere else (`3·4`, `a ·b`) reads back intact, since `split_fields` splits on ` · ` only."""
    text = value.strip()
    return FIELD_SEPARATOR in text + " " or text.startswith(FIELD_SEPARATOR.strip())


def split_fields(rest: str) -> List[str]:
    """The field texts of the part of a line after its id (`· a · - · c` -> ['a', '', 'c']); `-` reads as empty."""
    text = rest.strip()
    if text.startswith(FIELD_SEPARATOR.strip()):
        text = text[1:].strip()
    if not text:
        return []
    return ["" if part.strip() == EMPTY_FIELD else part.strip() for part in text.split(FIELD_SEPARATOR)]


def join_fields(record_id: str, values: List[str]) -> str:
    """A line of an id and its fields, each led by ` · `, an empty field written `-`."""
    return record_id + "".join(FIELD_SEPARATOR + (value or EMPTY_FIELD) for value in values)


def read_fields(rest: str, specs: Tuple[FieldSpec, ...]) -> Optional[Dict[str, str]]:
    """The fields of a line's rest by name, or None when the count differs or a value is invalid for its kind."""
    values = split_fields(rest)
    if len(values) != len(specs):
        return None
    if not all(spec.accepts(value) for spec, value in zip(specs, values)):
        return None
    return {spec.name: value for spec, value in zip(specs, values)}


def record_values(rest: str, specs: Tuple[FieldSpec, ...]) -> Optional[List[str]]:
    """The field texts of a registry line's rest, one per declared field, or None when the count cannot fit: more
    values than fields, or fewer when a field the line lacks may not be empty. A line written before its registry grew
    optional fields at the end reads them as empty."""
    values = split_fields(rest)
    missing = specs[len(values):]
    if len(values) > len(specs) or not all(spec.accepts("") for spec in missing):
        return None
    return values + [""] * len(missing)


def read_record_fields(rest: str, specs: Tuple[FieldSpec, ...]) -> Optional[Dict[str, str]]:
    """`read_fields` for a registry line (`record_values`): trailing optional fields the line lacks read as empty."""
    values = record_values(rest, specs)
    if values is None or not all(spec.accepts(value) for spec, value in zip(specs, values)):
        return None
    return {spec.name: value for spec, value in zip(specs, values)}


@dataclass(frozen=True)
class StateSection:
    """One `## heading` section of `state.md`; `id_prefix`, `max_items` and `fields` are set for an itemised section
    only, `view` for a regenerated section that code writes, `max_lines` for a regenerated section the fold writes
    whose text holds at most that many non-blank lines (the core's Next step: a Now list of three)."""

    heading: str
    section_class: SectionClass
    id_prefix: Optional[str] = None
    max_items: Optional[int] = None
    fields: Tuple[FieldSpec, ...] = ()
    view: Optional[CodeView] = None
    max_lines: Optional[int] = None

    def item_id_pattern(self) -> "re.Pattern[str]":
        """An item line of this section: the id first (`T07 ...`), after an optional `- ` or `* ` bullet; group 1 is
        the id, group 2 the rest of the line. Only for an itemised section."""
        if self.id_prefix is None:
            raise ValueError(f"section {self.heading!r} is not itemised")
        return re.compile(rf"\s*(?:[-*]\s+)?({re.escape(self.id_prefix)}\d+)(?:\s+(.*?))?\s*")


BLOCK_TOPIC_FIELD, BLOCK_NAME_FIELD, BLOCK_PLAN_FIELD = "topic", "name", "plan"   # a topic block's fields
BLOCK_PLANS: Tuple[str, ...] = ("open", "complete", "dropped")                    # a block's plan, the model's word
_ROLE_FIELDS: Mapping[RegistryRole, Tuple[Tuple[str, FieldKind], ...]] = {
    RegistryRole.CATALOGUE: (("name", FieldKind.TEXT), ("aliases", FieldKind.TEXT), (STATUS_FIELD, FieldKind.CHOICE)),
    RegistryRole.REVIEW: (("box", FieldKind.INT), ("due", FieldKind.DATE), ("last_reviewed", FieldKind.DATE),
                          ("last_result", FieldKind.CHOICE), ("lapses", FieldKind.INT)),
    RegistryRole.MISTAKES: (("what", FieldKind.TEXT), ("times_seen", FieldKind.INT), (STATUS_FIELD, FieldKind.CHOICE)),
    RegistryRole.CHRONOLOGY: (("event_date", FieldKind.DATE),),
    RegistryRole.BLOCKS: ((BLOCK_TOPIC_FIELD, FieldKind.TEXT), (BLOCK_NAME_FIELD, FieldKind.TEXT),
                          (BLOCK_PLAN_FIELD, FieldKind.CHOICE)),
}
_ROLE_CHOICES: Mapping[Tuple[RegistryRole, str], Tuple[str, ...]] = {
    (RegistryRole.CATALOGUE, STATUS_FIELD): ("active", "inactive", MERGED_STATUS),
    (RegistryRole.REVIEW, "last_result"): ("pass", "partial", "fail"),
    (RegistryRole.MISTAKES, STATUS_FIELD): ("open", "fixed"),
    (RegistryRole.BLOCKS, BLOCK_PLAN_FIELD): BLOCK_PLANS,
}
REVIEW_CODE_FIELDS = ("box", "due", "lapses")
# The fields only code writes, by role (the fold never writes one; the record tool computes them). A ledger with rules
# takes its code fields from them (`LedgerRules.code_fields`).
_CODE_FIELDS: Mapping[RegistryRole, Tuple[str, ...]] = {
    RegistryRole.REVIEW: REVIEW_CODE_FIELDS,
}


@runtime_checkable
class LedgerRules(Protocol):
    """A type's rules for the line of one of its ledgers (module docstring; COACHING_PLATFORM_RFC §6.2 row 11). The
    registry code reads them whoever calls; a ledger without rules gets the generic defaults."""

    @property
    def fields(self) -> Tuple[Tuple[str, FieldKind], ...]:
        """The fields the ledger must declare, each with its kind (checked when the template is parsed)."""

    @property
    def code_fields(self) -> Tuple[str, ...]:
        """The fields only code writes: the fold never writes one, and the model never gives one."""

    def initial(self, name: str, today: date) -> str:
        """The value code gives the code field `name` of a new line written on `today`."""

    def problem(self, fields: Mapping[str, str]) -> Optional[str]:
        """What keeps a line whose fields parse from being a record (it stays as written, out of the views); None
        when nothing does."""


@dataclass(frozen=True)
class LedgerFile:
    """A registry the agent writes while working: one record per line with a leading id of `id_prefix`, then the
    `fields`. With no fields it only reserves its prefix (no record is read or checked). `rules`: the type's rules for
    its line (`LedgerRules`), None for the generic defaults. `tool`: the type's own record tool that writes it, put on
    the ledger by `ProjectPackages.compose` from what the type package declares (`TypePackage.tool_roles`); None
    (never parsed from a template) leaves it to the host's general record tools (`project_catalogue_write`)."""

    path: str
    id_prefix: str
    role: Optional[RegistryRole] = None
    fields: Tuple[FieldSpec, ...] = ()
    writer: Optional[str] = None     # `TOOL_WRITER`: only a tool writes its records (the workspace tool is refused)
    rules: Optional[LedgerRules] = None
    tool: Optional[str] = None

    @property
    def tool_written(self) -> bool:
        """Only a tool writes this registry's records: a text write of the workspace tool to it is refused."""
        return self.writer == TOOL_WRITER

    @property
    def append_only(self) -> bool:
        """Rows are never edited once written (the chronology): the fold may only add."""
        return self.role is RegistryRole.CHRONOLOGY

    @property
    def code_fields(self) -> Tuple[str, ...]:
        """Fields only code writes: the rules' when the ledger has them (a word's clock), else the role's (review's
        box, due and lapses: the effect of a review result is code's)."""
        if self.rules is not None:
            return self.rules.code_fields
        return _CODE_FIELDS.get(self.role, ()) if self.role is not None else ()

    @property
    def statuses(self) -> Tuple[str, ...]:
        """The status vocabulary (the `status` field's choices), empty when the record has no status."""
        spec = self.field(STATUS_FIELD)
        return spec.choices if spec is not None else ()

    def field(self, name: str) -> Optional[FieldSpec]:
        """The field of that name, or None."""
        return next((spec for spec in self.fields if spec.name == name), None)

    def record_pattern(self) -> "re.Pattern[str]":
        """A record line: the id first, after an optional `- ` or `* ` bullet; group 1 the id, group 2 the rest."""
        return re.compile(rf"\s*(?:[-*]\s+)?({re.escape(self.id_prefix)}\d+)(?:\s+(.*?))?\s*")


@dataclass(frozen=True)
class LogLineFormat:
    """The line format of `log.md`, a text with `{date}`, `{tag}` and `{text}` each once (`- {date} [{tag}] {text}`)."""

    template: str
    pattern: "re.Pattern[str]"

    def render(self, day: date, tag: str, text: str) -> str:
        """One log line in this format."""
        values = {"date": day.isoformat(), "tag": tag, "text": text}
        return _PLACEHOLDER_RE.sub(lambda m: values[m.group(1)], self.template)

    def match(self, line: str) -> Optional[Tuple[str, str, str]]:
        """The raw (date, tag, text) of a line in this format, or None. The date and tag are not validated here."""
        found = self.pattern.fullmatch(line)
        if found is None:
            return None
        return found.group("date"), found.group("tag"), found.group("text")


@dataclass(frozen=True)
class ProjectTemplate:
    """The spec of one template: `state.md` sections in order, its size cap, the log format and tags, the ledgers."""

    name: str
    sections: Tuple[StateSection, ...]
    state_max_chars: int
    log_tags: Tuple[str, ...]
    log_line_format: LogLineFormat
    ledgers: Tuple[LedgerFile, ...] = ()
    project_type: Optional[ProjectType] = None
    status_values: Tuple[str, ...] = ()
    close_statuses: Tuple[str, ...] = ()   # the statuses only the owner's close sets (a subset of `status_values`)
    status_owner: Optional[str] = None     # `COACHING_CLASS`: the programme keeps the Passport's status line
    notes_folder: Optional[str] = None
    settings: Mapping[str, int] = dataclass_field(default_factory=dict)

    def section_with_prefix(self, prefix: str) -> Optional[StateSection]:
        """The itemised section of that id prefix, or None."""
        return next((s for s in self.itemised_sections() if s.id_prefix == prefix), None)

    def ledger_for_id(self, record_id: str) -> Optional[LedgerFile]:
        """The registry with fields whose prefix this id carries (`CH3` -> the `CH` registry), or None."""
        return next((ledger for ledger in self.registries() if ledger.record_pattern().fullmatch(record_id)), None)

    def registries(self) -> Tuple[LedgerFile, ...]:
        """The ledgers with declared fields: the registries code reads, edits and checks."""
        return tuple(ledger for ledger in self.ledgers if ledger.fields)

    def ledgers_with_role(self, role: RegistryRole) -> Tuple[LedgerFile, ...]:
        """The registries of one role, in order."""
        return tuple(ledger for ledger in self.ledgers if ledger.role is role)

    def headings(self) -> Tuple[str, ...]:
        """The section headings in their required order."""
        return tuple(section.heading for section in self.sections)

    def itemised_sections(self) -> Tuple[StateSection, ...]:
        """The itemised sections, in order."""
        return tuple(s for s in self.sections if s.section_class is SectionClass.ITEMISED)

    def section_for_item_id(self, item_id: str) -> Optional[StateSection]:
        """The itemised section whose prefix this id carries (`T07` -> the `T` section), or None."""
        for section in self.itemised_sections():
            if section.item_id_pattern().fullmatch(item_id):
                return section
        return None


# A project's composed template, for the user (user_id, slug); None when there is no such project (the registry
# guard's `catalogues`, which composition hands to whoever reads a project's template).
TemplateOf = Callable[[str, str], Awaitable[Optional[ProjectTemplate]]]


def parse_project_template(raw: Any) -> ProjectTemplate:
    """`raw` (the loaded YAML mapping) as a template; raises TemplateError naming the first bad field."""
    top = _mapping(raw, "template")
    _known_keys(top, "template", required=("name", "state", "log"),
                optional=("ledgers", "type", "status_values", "close_statuses", "status_owner", "notes_folder",
                          "settings"))
    name = _slug(top["name"], "name")
    state = _mapping(top["state"], "state")
    _known_keys(state, "state", required=("max_chars", "sections"))
    max_chars = _positive_int(state["max_chars"], "state.max_chars")
    sections = _sections(state["sections"])
    log = _mapping(top["log"], "log")
    _known_keys(log, "log", required=("tags", "line_format"))
    tags = _tags(log["tags"], needs_retired=any(s.section_class is SectionClass.ITEMISED for s in sections))
    line_format = _line_format(log["line_format"])
    ledgers = _ledgers(top.get("ledgers"))
    _unique_prefixes(sections, ledgers)
    project_type = _enum(ProjectType, top["type"], "type") if "type" in top else None
    status_values = _words(top["status_values"], "status_values") if "status_values" in top else ()
    if project_type is not None and not status_values:
        raise TemplateError("status_values: required with a type (the fold proposes one of them)")
    close_statuses = _words(top["close_statuses"], "close_statuses") if "close_statuses" in top else ()
    for word in close_statuses:
        if word not in status_values:
            raise TemplateError(f"close_statuses: {word!r} is not one of the status_values")
    status_owner = top.get("status_owner")
    if status_owner is not None and (status_owner != COACHING_CLASS or project_type is None):
        raise TemplateError(f"status_owner: only {COACHING_CLASS!r}, with a type")
    notes_folder = _slug(top["notes_folder"], "notes_folder") if "notes_folder" in top else None
    settings = _settings(top.get("settings"), "settings")
    template = ProjectTemplate(name=name, sections=sections, state_max_chars=max_chars, log_tags=tags,
                               log_line_format=line_format, ledgers=ledgers, project_type=project_type,
                               status_values=status_values, close_statuses=close_statuses, status_owner=status_owner,
                               notes_folder=notes_folder, settings=settings)
    _check_views(template)
    return _check_type(template)


# What each type's code (its Due view, its checks) reads: the section prefix and the typed fields it needs.
_TYPE_SECTIONS: Mapping[ProjectType, Tuple[Tuple[str, Tuple[Tuple[str, FieldKind], ...]], ...]] = {
    ProjectType.GOAL: (("MS", (("target", FieldKind.DATE), (STATUS_FIELD, FieldKind.TEXT))),),
    ProjectType.WORK: (),
    ProjectType.AREA: (("T", ()), ("RC", (("cadence", FieldKind.CADENCE), ("last_done", FieldKind.DATE)))),
    ProjectType.CASE: (("DL", (("date", FieldKind.DATE), (STATUS_FIELD, FieldKind.TEXT))),),
    ProjectType.LEARNING: (),
}
# The registries each type's code reads (Learning's reads its words).
_TYPE_ROLES: Mapping[ProjectType, Tuple[RegistryRole, ...]] = {
    ProjectType.LEARNING: (RegistryRole.WORDS,),
}


def _check_type(template: ProjectTemplate) -> ProjectTemplate:
    """A typed template holds what its type's code reads, so a view or check never meets a missing field. Whether a
    field may be empty is the template's own word (`!`), written beside the type's FOLD.md that tells the model when to
    leave it empty; code never adds it. A view reads what is there: an item without its date is simply not due."""
    if template.project_type is None:
        return template
    where = f"type: {template.project_type.value}"
    for prefix, needs in _TYPE_SECTIONS[template.project_type]:
        section = template.section_with_prefix(prefix)
        if section is None:
            raise TemplateError(f"{where} needs an itemised section with prefix {prefix!r}")
        for field_name, kind in needs:
            spec = next((f for f in section.fields if f.name == field_name), None)
            if spec is None or (kind is not FieldKind.TEXT and spec.kind is not kind):
                raise TemplateError(f"{where} needs field '{field_name}:{kind.value}' in section {section.heading!r}")
    if template.project_type is ProjectType.AREA and template.notes_folder is None:
        raise TemplateError(f"{where} needs notes_folder (the topic notes its Topics items link)")
    if template.project_type is ProjectType.CASE and not template.ledgers_with_role(RegistryRole.CHRONOLOGY):
        raise TemplateError(f"{where} needs a chronology registry")
    for role in _TYPE_ROLES.get(template.project_type, ()):
        if len(template.ledgers_with_role(role)) != 1:
            raise TemplateError(f"{where} needs exactly one {role.value} registry")
    return template


_VIEW_NEEDS: Mapping[CodeView, Tuple[RegistryRole, ...]] = {
    CodeView.GAPS: (RegistryRole.CHRONOLOGY,),
    CodeView.RECURRING_MISTAKES: (RegistryRole.MISTAKES, RegistryRole.REVIEW),
}


def _check_views(template: ProjectTemplate) -> None:
    """Each code view once, and the registries it is computed from present."""
    seen: List[CodeView] = []
    for index, section in enumerate(template.sections):
        if section.view is None:
            continue
        field_path = f"state.sections[{index}].view"
        if section.view in seen:
            raise TemplateError(f"{field_path}: {section.view.value!r} is already a section's view")
        seen.append(section.view)
        needs = _VIEW_NEEDS.get(section.view, ())
        if needs and not any(template.ledgers_with_role(role) for role in needs):
            roles = " or ".join(role.value for role in needs)
            raise TemplateError(f"{field_path}: {section.view.value!r} needs a {roles} registry")


def _mapping(value: Any, field: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise TemplateError(f"{field}: must be a mapping")
    return value


def _list(value: Any, field: str) -> List[Any]:
    if not isinstance(value, list):
        raise TemplateError(f"{field}: must be a list")
    return value


def _known_keys(value: Mapping[str, Any], field: str, required: Tuple[str, ...],
                optional: Tuple[str, ...] = ()) -> None:
    for key in required:
        if key not in value:
            raise TemplateError(f"{field}.{key}: required")
    for key in value:
        if key not in required and key not in optional:
            raise TemplateError(f"{field}.{key}: unknown field")


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise TemplateError(f"{field}: must be non-empty text")
    if "\n" in value or not value.isascii():
        raise TemplateError(f"{field}: must be one line of ASCII")
    return value


def _slug(value: Any, field: str) -> str:
    text = _text(value, field)
    if not _SLUG.fullmatch(text):
        raise TemplateError(f"{field}: must be lower-case letters, digits and hyphens")
    return text


def _positive_int(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise TemplateError(f"{field}: must be a positive integer")
    return value


def _id_prefix(value: Any, field: str) -> str:
    text = _text(value, field)
    if not _ID_PREFIX.fullmatch(text):
        raise TemplateError(f"{field}: must be 1-3 upper-case letters")
    return text


def _enum(kind: Any, value: Any, field_path: str) -> Any:
    try:
        return kind(value)
    except ValueError:
        allowed = ", ".join(member.value for member in kind)
        raise TemplateError(f"{field_path}: must be one of {allowed}") from None


def _words(raw: Any, field_path: str) -> Tuple[str, ...]:
    """A non-empty list of distinct lower-case words (status values, choices)."""
    items = _list(raw, field_path)
    if not items:
        raise TemplateError(f"{field_path}: must hold at least one value")
    words: List[str] = []
    for index, item in enumerate(items):
        word = _text(item, f"{field_path}[{index}]")
        if not _CHOICE.fullmatch(word):
            raise TemplateError(f"{field_path}[{index}]: must be lower-case letters, digits, '_' and '-'")
        if word in words:
            raise TemplateError(f"{field_path}[{index}]: {word!r} is listed twice")
        words.append(word)
    return tuple(words)


def _settings(raw: Any, field_path: str) -> Dict[str, int]:
    if raw is None:
        return {}
    settings: Dict[str, int] = {}
    for key, value in _mapping(raw, field_path).items():
        if key not in TEMPLATE_SETTINGS:
            raise TemplateError(f"{field_path}.{key}: unknown setting; known: {sorted(TEMPLATE_SETTINGS)}")
        floor = TEMPLATE_SETTINGS[key]
        if isinstance(value, bool) or not isinstance(value, int) or value < floor:
            raise TemplateError(f"{field_path}.{key}: must be an integer of at least {floor}")
        settings[key] = value
    return settings


def parse_field_spec(raw: Any, field_path: str) -> FieldSpec:
    """One field spec (`name`, `name:date`, `name:int`, `name:cadence`, `name:a|b|c`, each with an optional `!` for a
    required field); raises TemplateError."""
    text = _text(raw, field_path)
    required = text.endswith(REQUIRED_MARK)
    name, _, kind_text = text.removesuffix(REQUIRED_MARK).partition(":")
    if not _FIELD_NAME.fullmatch(name):
        raise TemplateError(f"{field_path}: the field name must be lower-case letters, digits and '_'")
    if not kind_text:
        return FieldSpec(name, required=required)
    if kind_text in (FieldKind.DATE.value, FieldKind.INT.value, FieldKind.CADENCE.value, FieldKind.TIME.value):
        return FieldSpec(name, FieldKind(kind_text), required=required)
    choices = tuple(kind_text.split("|"))
    if len(choices) < 2 or not all(_CHOICE.fullmatch(c) for c in choices) or len(set(choices)) != len(choices):
        raise TemplateError(f"{field_path}: the kind must be date, int, cadence, time or two or more distinct words "
                            "a|b")
    return FieldSpec(name, FieldKind.CHOICE, choices, required=required)


def _field_specs(raw: Any, field_path: str) -> Tuple[FieldSpec, ...]:
    items = _list(raw, field_path)
    if not items:
        raise TemplateError(f"{field_path}: must hold at least one field")
    specs: List[FieldSpec] = []
    for index, item in enumerate(items):
        spec = parse_field_spec(item, f"{field_path}[{index}]")
        if any(s.name == spec.name for s in specs):
            raise TemplateError(f"{field_path}[{index}]: {spec.name!r} is listed twice")
        specs.append(spec)
    return tuple(specs)


def parse_state_section(raw: Any, field_path: str) -> StateSection:
    """One section entry of `state.sections` (also a type pack's or a module's); raises TemplateError."""
    entry = _mapping(raw, field_path)
    _known_keys(entry, field_path, required=("heading", "class"),
                optional=("id_prefix", "max_items", "fields", "view", "max_lines"))
    heading = _text(entry["heading"], f"{field_path}.heading").strip()
    if heading.startswith("#"):
        raise TemplateError(f"{field_path}.heading: the text only, without '#'")
    section_class = _enum(SectionClass, entry["class"], f"{field_path}.class")
    if section_class is not SectionClass.REGENERATED and "view" in entry:
        raise TemplateError(f"{field_path}.view: only a regenerated section is a code view")
    if "max_lines" in entry and (section_class is not SectionClass.REGENERATED or "view" in entry):
        raise TemplateError(f"{field_path}.max_lines: only a regenerated section the fold writes has one")
    view = _enum(CodeView, entry["view"], f"{field_path}.view") if "view" in entry else None
    if section_class is SectionClass.ITEMISED:
        for key in ("id_prefix", "max_items"):
            if key not in entry:
                raise TemplateError(f"{field_path}.{key}: required for an itemised section")
        fields = _field_specs(entry["fields"], f"{field_path}.fields") if "fields" in entry else ()
        return StateSection(heading=heading, section_class=section_class,
                            id_prefix=_id_prefix(entry["id_prefix"], f"{field_path}.id_prefix"),
                            max_items=_positive_int(entry["max_items"], f"{field_path}.max_items"), fields=fields)
    for key in ("id_prefix", "max_items", "fields"):
        if key in entry:
            raise TemplateError(f"{field_path}.{key}: only an itemised section has one")
    max_lines = _positive_int(entry["max_lines"], f"{field_path}.max_lines") if "max_lines" in entry else None
    return StateSection(heading=heading, section_class=section_class, view=view, max_lines=max_lines)


def _sections(raw: Any) -> Tuple[StateSection, ...]:
    items = _list(raw, "state.sections")
    if not items:
        raise TemplateError("state.sections: must hold at least one section")
    sections: List[StateSection] = []
    for index, item in enumerate(items):
        field_path = f"state.sections[{index}]"
        section = parse_state_section(item, field_path)
        if any(s.heading == section.heading for s in sections):
            raise TemplateError(f"{field_path}.heading: {section.heading!r} is already a section")
        sections.append(section)
    return tuple(sections)


def _tags(raw: Any, needs_retired: bool) -> Tuple[str, ...]:
    items = _list(raw, "log.tags")
    if not items:
        raise TemplateError("log.tags: must hold at least one tag")
    tags: List[str] = []
    for index, item in enumerate(items):
        field = f"log.tags[{index}]"
        tag = _text(item, field)
        if not _TAG.fullmatch(tag):
            raise TemplateError(f"{field}: must be lower-case letters, digits, '_' and '-'")
        if tag in tags:
            raise TemplateError(f"{field}: {tag!r} is listed twice")
        tags.append(tag)
    if needs_retired and RETIRED_TAG not in tags:
        raise TemplateError(f"log.tags: must hold {RETIRED_TAG!r} (an itemised section retires items to the log)")
    return tuple(tags)


def _line_format(raw: Any) -> LogLineFormat:
    field = "log.line_format"
    text = _text(raw, field)
    for name in _PLACEHOLDERS:
        if text.count("{" + name + "}") != 1:
            raise TemplateError(f"{field}: must hold {{{name}}} exactly once")
    if "{" in _PLACEHOLDER_RE.sub("", text) or "}" in _PLACEHOLDER_RE.sub("", text):
        raise TemplateError(f"{field}: only {{date}}, {{tag}} and {{text}} may stand in braces")
    found_all = list(_PLACEHOLDER_RE.finditer(text))
    if any(a.end() == b.start() for a, b in zip(found_all, found_all[1:])):
        raise TemplateError(f"{field}: two placeholders need at least one character between them")
    groups: Dict[str, str] = {"date": r"(?P<date>\d{4}-\d{2}-\d{2})", "tag": r"(?P<tag>\S+?)",
                              "text": r"(?P<text>.*?\S.*?)"}
    parts: List[str] = []
    position = 0
    for found in _PLACEHOLDER_RE.finditer(text):
        parts.append(re.escape(text[position:found.start()]))
        parts.append(groups[found.group(1)])
        position = found.end()
    parts.append(re.escape(text[position:]))
    return LogLineFormat(template=text, pattern=re.compile("".join(parts)))


def _ledgers(raw: Any) -> Tuple[LedgerFile, ...]:
    if raw is None:
        return ()
    ledgers: List[LedgerFile] = []
    for index, item in enumerate(_list(raw, "ledgers")):
        ledger = parse_ledger(item, f"ledgers[{index}]")
        if any(other.path == ledger.path for other in ledgers):
            raise TemplateError(f"ledgers[{index}].path: {ledger.path!r} is listed twice")
        ledgers.append(ledger)
    return tuple(ledgers)


def parse_ledger(raw: Any, field_path: str) -> LedgerFile:
    """One registry entry (`ledgers[i]`, also a type pack's); raises TemplateError naming the field."""
    entry = _mapping(raw, field_path)
    _known_keys(entry, field_path, required=("path", "id_prefix"), optional=("role", "fields", "writer", "rules"))
    path = _text(entry["path"], f"{field_path}.path")
    if not _LEDGER_PATH.fullmatch(path) or path in (STATE_FILE, LOG_FILE, RULES_FILE):
        raise TemplateError(f"{field_path}.path: must be a file name like 'records.md', not state.md, log.md or "
                            "rules.md")
    prefix = _id_prefix(entry["id_prefix"], f"{field_path}.id_prefix")
    role = _enum(RegistryRole, entry["role"], f"{field_path}.role") if "role" in entry else None
    fields = _field_specs(entry["fields"], f"{field_path}.fields") if "fields" in entry else ()
    if role is not None and not fields:
        raise TemplateError(f"{field_path}.fields: required with a role")
    if role is RegistryRole.CATALOGUE and len(prefix) < 2:
        raise TemplateError(f"{field_path}.id_prefix: a catalogue's prefix is at least two letters")
    writer = entry.get("writer")
    if writer is not None and writer != TOOL_WRITER:
        raise TemplateError(f"{field_path}.writer: must be {TOOL_WRITER!r} (only a tool writes the records)")
    if writer is not None and not fields:
        raise TemplateError(f"{field_path}.writer: only a registry with fields has records a tool writes")
    rules = _rules(entry.get("rules"), f"{field_path}.rules") if "rules" in entry else None
    if rules is not None and not fields:
        raise TemplateError(f"{field_path}.rules: only a registry with fields has lines its rules read")
    ledger = LedgerFile(path=path, id_prefix=prefix, role=role, fields=fields, writer=writer, rules=rules)
    status = ledger.field(STATUS_FIELD)
    if status is not None and status.kind is not FieldKind.CHOICE:
        raise TemplateError(f"{field_path}.fields: 'status' must be a choice of words (status:a|b)")
    if role is not None:
        _check_role_fields(ledger, role, field_path)
    if rules is not None:
        _check_rules_fields(ledger, rules, field_path)
    return ledger


def _rules(value: Any, field_path: str) -> LedgerRules:
    """A ledger's `rules`: an object that follows `LedgerRules`, put there by the template loader from the name the
    type's `template.yaml` gives. A name that reaches the parser unresolved, or an object that does not follow the
    protocol, is refused, so no reader ever runs on a ledger whose rules were lost."""
    if isinstance(value, str):
        raise TemplateError(f"{field_path}: {value!r} is a name only the template loader resolves (from the "
                            "package's code); load the package through it")
    if not isinstance(value, LedgerRules):
        raise TemplateError(f"{field_path}: {type(value).__name__} does not follow LedgerRules (fields, code_fields, "
                            "initial, problem)")
    fields = value.fields
    if not isinstance(fields, tuple) or not all(
            isinstance(f, tuple) and len(f) == 2 and isinstance(f[0], str) and isinstance(f[1], FieldKind)
            for f in fields):
        raise TemplateError(f"{field_path}: its fields are (name, FieldKind) pairs")
    code_fields = value.code_fields
    if not isinstance(code_fields, tuple) or not all(isinstance(name, str) for name in code_fields):
        raise TemplateError(f"{field_path}: its code_fields are field names")
    return value


def _check_role_fields(ledger: LedgerFile, role: RegistryRole, field_path: str) -> None:
    """A role's code reads named fields of a known kind; the template must declare them so."""
    for name, kind in _ROLE_FIELDS.get(role, ()):
        spec = ledger.field(name)
        if spec is None or spec.kind is not kind:
            raise TemplateError(f"{field_path}.fields: a {role.value} registry needs '{name}' of kind {kind.value}")
        needed = _ROLE_CHOICES.get((role, name), ())
        if any(choice not in spec.choices for choice in needed):
            raise TemplateError(f"{field_path}.fields: '{name}' of a {role.value} registry needs the choices "
                                f"{list(needed)}")


def _check_rules_fields(ledger: LedgerFile, rules: LedgerRules, field_path: str) -> None:
    """The ledger's rules read named fields of a known kind; the template must declare them so."""
    for name, kind in rules.fields:
        spec = ledger.field(name)
        if spec is None or spec.kind is not kind:
            raise TemplateError(f"{field_path}.fields: its rules need '{name}' of kind {kind.value}")


def _unique_prefixes(sections: Tuple[StateSection, ...], ledgers: Tuple[LedgerFile, ...]) -> None:
    """Every id prefix names one home, so an id tells which section or ledger it belongs to."""
    seen: Dict[str, str] = {}
    owners = [(f"state.sections[{i}].id_prefix", s.id_prefix) for i, s in enumerate(sections)]
    owners += [(f"ledgers[{i}].id_prefix", ledger.id_prefix) for i, ledger in enumerate(ledgers)]
    for owner, prefix in owners:
        if prefix is None:
            continue
        if prefix in seen:
            raise TemplateError(f"{owner}: {prefix!r} is already the prefix of {seen[prefix]}")
        seen[prefix] = owner
