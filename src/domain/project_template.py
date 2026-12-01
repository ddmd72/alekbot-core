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
    state:
      max_chars: <positive int>
      sections:                       # in the order they appear in state.md
        - heading: <text>
          class: regenerated | itemised | owner_only
          id_prefix: <A-Z, 1-3 letters>  # itemised only
          max_items: <positive int>      # itemised only
    log:
      tags: [<tag>, ...]              # must hold `retired` when a section is itemised
      line_format: "<text with {date}, {tag} and {text} once each>"
    ledgers:                          # optional
      - path: <file>.md
        id_prefix: <A-Z, 1-3 letters>
"""
import re
from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Any, Dict, List, Mapping, Optional, Tuple

STATE_FILE = "state.md"
LOG_FILE = "log.md"
SECTION_HEADING_PREFIX = "## "
RETIRED_TAG = "retired"

_SLUG = re.compile(r"[a-z0-9][a-z0-9-]*")
_ID_PREFIX = re.compile(r"[A-Z]{1,3}")
_TAG = re.compile(r"[a-z][a-z0-9_-]*")
_LEDGER_PATH = re.compile(r"[a-z0-9][a-z0-9_-]*\.md")
_PLACEHOLDERS = ("date", "tag", "text")
_PLACEHOLDER_RE = re.compile(r"\{(date|tag|text)\}")


class TemplateError(ValueError):
    """A `template.yaml` that does not describe a usable template; the message starts with the field's path."""


class SectionClass(str, Enum):
    """How the fold treats a `state.md` section: rewrite it whole, merge its items by id, or never touch it."""

    REGENERATED = "regenerated"
    ITEMISED = "itemised"
    OWNER_ONLY = "owner_only"


@dataclass(frozen=True)
class StateSection:
    """One `## heading` section of `state.md`; `id_prefix` and `max_items` are set for an itemised section only."""

    heading: str
    section_class: SectionClass
    id_prefix: Optional[str] = None
    max_items: Optional[int] = None

    def item_id_pattern(self) -> "re.Pattern[str]":
        """An item line of this section: the id first (`T07 ...`), after an optional `- ` or `* ` bullet; group 1 is
        the id, group 2 the rest of the line. Only for an itemised section."""
        if self.id_prefix is None:
            raise ValueError(f"section {self.heading!r} is not itemised")
        return re.compile(rf"\s*(?:[-*]\s+)?({re.escape(self.id_prefix)}\d+)(?:\s+(.*?))?\s*")


@dataclass(frozen=True)
class LedgerFile:
    """A ledger the agent writes while working: one record per line with a leading id of `id_prefix`."""

    path: str
    id_prefix: str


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


def parse_project_template(raw: Any) -> ProjectTemplate:
    """`raw` (the loaded YAML mapping) as a template; raises TemplateError naming the first bad field."""
    top = _mapping(raw, "template")
    _known_keys(top, "template", required=("name", "state", "log"), optional=("ledgers",))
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
    return ProjectTemplate(name=name, sections=sections, state_max_chars=max_chars, log_tags=tags,
                           log_line_format=line_format, ledgers=ledgers)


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


def _sections(raw: Any) -> Tuple[StateSection, ...]:
    items = _list(raw, "state.sections")
    if not items:
        raise TemplateError("state.sections: must hold at least one section")
    sections: List[StateSection] = []
    for index, item in enumerate(items):
        field = f"state.sections[{index}]"
        entry = _mapping(item, field)
        _known_keys(entry, field, required=("heading", "class"), optional=("id_prefix", "max_items"))
        heading = _text(entry["heading"], f"{field}.heading").strip()
        if heading.startswith("#"):
            raise TemplateError(f"{field}.heading: the text only, without '#'")
        if any(s.heading == heading for s in sections):
            raise TemplateError(f"{field}.heading: {heading!r} is already a section")
        try:
            section_class = SectionClass(entry["class"])
        except ValueError:
            allowed = ", ".join(c.value for c in SectionClass)
            raise TemplateError(f"{field}.class: must be one of {allowed}") from None
        if section_class is SectionClass.ITEMISED:
            for key in ("id_prefix", "max_items"):
                if key not in entry:
                    raise TemplateError(f"{field}.{key}: required for an itemised section")
            sections.append(StateSection(heading=heading, section_class=section_class,
                                         id_prefix=_id_prefix(entry["id_prefix"], f"{field}.id_prefix"),
                                         max_items=_positive_int(entry["max_items"], f"{field}.max_items")))
        else:
            for key in ("id_prefix", "max_items"):
                if key in entry:
                    raise TemplateError(f"{field}.{key}: only an itemised section has one")
            sections.append(StateSection(heading=heading, section_class=section_class))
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
        field = f"ledgers[{index}]"
        entry = _mapping(item, field)
        _known_keys(entry, field, required=("path", "id_prefix"))
        path = _text(entry["path"], f"{field}.path")
        if not _LEDGER_PATH.fullmatch(path) or path in (STATE_FILE, LOG_FILE):
            raise TemplateError(f"{field}.path: must be a file name like 'records.md', not state.md or log.md")
        if any(ledger.path == path for ledger in ledgers):
            raise TemplateError(f"{field}.path: {path!r} is listed twice")
        ledgers.append(LedgerFile(path=path, id_prefix=_id_prefix(entry["id_prefix"], f"{field}.id_prefix")))
    return tuple(ledgers)


def _unique_prefixes(sections: Tuple[StateSection, ...], ledgers: Tuple[LedgerFile, ...]) -> None:
    """Every id prefix names one home, so an id tells which section or ledger it belongs to."""
    seen: Dict[str, str] = {}
    owners = [(f"state.sections[{i}].id_prefix", s.id_prefix) for i, s in enumerate(sections)]
    owners += [(f"ledgers[{i}].id_prefix", ledger.id_prefix) for i, ledger in enumerate(ledgers)]
    for field, prefix in owners:
        if prefix is None:
            continue
        if prefix in seen:
            raise TemplateError(f"{field}: {prefix!r} is already the prefix of {seen[prefix]}")
        seen[prefix] = field
