"""Call-local tools: tools a voice call's relay answers itself, at once, from the call's session config
(COACHING_PLATFORM_RFC §6.6). Pure: stdlib only.

The relay is a separate deploy unit that never meets a project type: the main service builds the call's config, and
puts into it, under `CALL_LOCAL_TOOLS_FIELD`, each call-local tool's declaration and everything its answers need. The
relay knows only the two kinds below and answers from the config alone; nothing is recorded and nothing is delegated.
A call has a tool exactly when its config carries it.

- `serve_list` (`ServeList`): a list drawn when the call starts, served a few items per ask. The config carries the
  declaration; the list's day; the items in serving order, each with a key and its fields (text values; a `days_back`
  field holds a `YYYY-MM-DD` day); the fields an answer shows; the filters, each an argument name, a field and a match
  kind; a cap per answer; and every answer text. The relay answers in this order of checks, each outcome with its text
  from the config: no items (`none`); a `days_back` argument that is not a whole number of days, 0 or more (that
  filter's `bad_argument`); no item whose field matches a `folded` filter's value (that filter's `no_match`, listing
  the values the items hold, each once, at most `values_shown`, then `values_more`; `no_values` when no item holds a
  value); none in a `days_back` window (that filter's `no_match`); every match already served in this call
  (`all_given`); else the matches not served yet, at most the cap, followed by `more_left` or `none_left`. The session
  remembers the keys it served (folded), so asking again brings the next items.
- `collect` (`Collect`): a note the call keeps. The config carries the declaration, the fields to parse and a fixed
  acknowledgement. The relay answers the acknowledgement at once, parses the arguments against the fields and keeps the
  parsed note in the call's state, sending it on with the call as its other notes go.

Match kinds: `folded` keeps the items whose field equals the argument ignoring case and runs of spaces (an absent or
blank argument filters nothing); `days_back` keeps the items whose field's day is on or after the list's day minus N
days (an absent or empty argument filters nothing).

`tools_from_config` reads the config's list strictly: an entry of any other shape is refused whole and named in the
problems, never repaired, and its tool is not answered in that call.

The module holds the two kinds and their parts on purpose (one concept: the call-local tool), waiving the
one-public-class rule.

Public interface:
    CALL_LOCAL_TOOLS_FIELD, SERVE_LIST, COLLECT, FOLDED, DAYS_BACK
    ListItem(key, fields), ListFilter(argument, field, match, no_match, ...), ServeList(...), Collect(...)
    CallLocalTool = ServeList | Collect                 .name, .to_config()
    tool_from_config(value) -> Optional[CallLocalTool]
    tools_from_config(value) -> (tools, problems)
    serve(tool, arguments, served) -> (text, keys_served_now)
    collect(tool, arguments) -> Optional[str]
    fold(text) -> str
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Dict, Final, List, Mapping, Optional, Sequence, Set, Tuple, Union

CALL_LOCAL_TOOLS_FIELD: Final[str] = "call_local_tools"
SERVE_LIST: Final[str] = "serve_list"
COLLECT: Final[str] = "collect"
FOLDED: Final[str] = "folded"
DAYS_BACK: Final[str] = "days_back"

_KIND, _DECLARATION, _DAY, _ITEMS, _KEY, _FIELDS, _SHOWN, _FILTERS, _CAP, _TEXTS, _ACK = (
    "kind", "declaration", "day", "items", "key", "fields", "shown", "filters", "cap", "texts", "ack")
_ARGUMENT, _FIELD, _MATCH, _NO_MATCH, _NO_VALUES, _BAD_ARGUMENT, _VALUES_SHOWN, _VALUES_MORE = (
    "argument", "field", "match", "no_match", "no_values", "bad_argument", "values_shown", "values_more")
_NONE, _ALL_GIVEN, _MORE_LEFT, _NONE_LEFT = "none", "all_given", "more_left", "none_left"
_VALUES_SLOT, _MORE_SLOT = "{values}", "{more}"


def fold(text: str) -> str:
    """A text as a `folded` match and the served keys compare it: runs of whitespace as one space, lower case."""
    return " ".join(str(text).split()).lower()


def _one_line(text: str) -> str:
    return " ".join(str(text).split())


def _quoted(text: str) -> str:
    """A value as an answer shows it: one line, JSON-quoted, so it cannot close the answer or pose as a line."""
    return json.dumps(_one_line(text), ensure_ascii=False)


@dataclass(frozen=True)
class ListItem:
    """One item of a served list: the key the call remembers it by, and its fields (name, text value) in order."""

    key: str
    fields: Tuple[Tuple[str, str], ...]

    def get(self, name: str) -> str:
        return next((value for field_name, value in self.fields if field_name == name), "")

    def to_config(self) -> Dict[str, Any]:
        return {_KEY: self.key, _FIELDS: dict(self.fields)}


@dataclass(frozen=True)
class ListFilter:
    """One filter of a served list: the tool argument it reads, the item field it compares, its match kind, and its
    texts. A `folded` filter: `no_match` (with `{values}` and `{more}` slots), `no_values`, `values_shown`,
    `values_more`. A `days_back` filter: `bad_argument`, `no_match`."""

    argument: str
    field: str
    match: str
    no_match: str
    no_values: str = ""
    bad_argument: str = ""
    values_shown: int = 0
    values_more: str = ""

    def to_config(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {_ARGUMENT: self.argument, _FIELD: self.field, _MATCH: self.match,
                               _NO_MATCH: self.no_match}
        if self.match == FOLDED:
            out.update({_NO_VALUES: self.no_values, _VALUES_SHOWN: self.values_shown, _VALUES_MORE: self.values_more})
        else:
            out[_BAD_ARGUMENT] = self.bad_argument
        return out


@dataclass(frozen=True)
class ServeList:
    """A `serve_list` tool (module docstring). `texts` holds `none`, `all_given`, `more_left` and `none_left`."""

    declaration: Mapping[str, Any]
    day: date
    items: Tuple[ListItem, ...]
    shown: Tuple[str, ...]
    filters: Tuple[ListFilter, ...]
    cap: int
    texts: Mapping[str, str] = field(default_factory=dict)

    @property
    def name(self) -> str:
        return str(self.declaration["name"])

    def to_config(self) -> Dict[str, Any]:
        return {_KIND: SERVE_LIST, _DECLARATION: dict(self.declaration), _DAY: self.day.isoformat(),
                _ITEMS: [item.to_config() for item in self.items], _SHOWN: list(self.shown),
                _FILTERS: [f.to_config() for f in self.filters], _CAP: self.cap, _TEXTS: dict(self.texts)}


@dataclass(frozen=True)
class Collect:
    """A `collect` tool (module docstring): the fields a call's arguments must carry, and the acknowledgement."""

    declaration: Mapping[str, Any]
    fields: Tuple[str, ...]
    ack: str

    @property
    def name(self) -> str:
        return str(self.declaration["name"])

    def to_config(self) -> Dict[str, Any]:
        return {_KIND: COLLECT, _DECLARATION: dict(self.declaration), _FIELDS: list(self.fields), _ACK: self.ack}


CallLocalTool = Union[ServeList, Collect]


# ----------------------------------------------------------------------------- reading the config, strictly

def _text(value: Any) -> str:
    """A non-empty text, or ValueError."""
    if not isinstance(value, str) or not value:
        raise ValueError("a text is expected")
    return value


def _count(value: Any, least: int) -> int:
    if type(value) is not int or value < least:
        raise ValueError("a whole number is expected")
    return value


def _declaration(value: Any) -> Mapping[str, Any]:
    if not isinstance(value, dict) or not isinstance(value.get("name"), str) or not value["name"]:
        raise ValueError("a declaration with a name is expected")
    return dict(value)


def _filter(value: Any) -> ListFilter:
    if not isinstance(value, dict):
        raise ValueError("a filter is an object")
    match = value.get(_MATCH)
    argument, name, no_match = _text(value.get(_ARGUMENT)), _text(value.get(_FIELD)), _text(value.get(_NO_MATCH))
    if match == FOLDED:
        return ListFilter(argument, name, FOLDED, no_match, no_values=_text(value.get(_NO_VALUES)),
                          values_shown=_count(value.get(_VALUES_SHOWN), 1),
                          values_more=_text(value.get(_VALUES_MORE)))
    if match == DAYS_BACK:
        return ListFilter(argument, name, DAYS_BACK, no_match, bad_argument=_text(value.get(_BAD_ARGUMENT)))
    raise ValueError("unknown match kind")


def _item(value: Any, needed: Set[str], days: Set[str]) -> ListItem:
    if not isinstance(value, dict) or not isinstance(value.get(_FIELDS), dict) or not isinstance(value.get(_KEY), str):
        raise ValueError("an item is a key and its fields")
    fields = value[_FIELDS]
    if not all(isinstance(k, str) and isinstance(v, str) for k, v in fields.items()) or not needed <= set(fields):
        raise ValueError("an item's fields are texts, and hold every field the tool reads")
    for name in days:
        date.fromisoformat(fields[name])
    return ListItem(value[_KEY], tuple(fields.items()))


def _serve_list(value: Dict[str, Any]) -> ServeList:
    shown = value.get(_SHOWN)
    if not isinstance(shown, list) or not shown or not all(isinstance(s, str) and s for s in shown):
        raise ValueError("a served list shows at least one field")
    raw_filters, raw_items, texts = value.get(_FILTERS), value.get(_ITEMS), value.get(_TEXTS)
    if not isinstance(raw_filters, list) or not isinstance(raw_items, list) or not isinstance(texts, dict):
        raise ValueError("a served list's filters, items and texts")
    filters = tuple(_filter(f) for f in raw_filters)
    needed = set(shown) | {f.field for f in filters}
    days = {f.field for f in filters if f.match == DAYS_BACK}
    items = tuple(_item(item, needed, days) for item in raw_items)
    kept = {name: _text(texts.get(name)) for name in (_NONE, _ALL_GIVEN, _MORE_LEFT, _NONE_LEFT)}
    if not isinstance(value.get(_DAY), str):
        raise ValueError("a served list's day")
    return ServeList(declaration=_declaration(value.get(_DECLARATION)), day=date.fromisoformat(value[_DAY]),
                     items=items, shown=tuple(shown), filters=filters, cap=_count(value.get(_CAP), 1), texts=kept)


def _collect(value: Dict[str, Any]) -> Collect:
    fields = value.get(_FIELDS)
    if not isinstance(fields, list) or not fields or not all(isinstance(f, str) and f for f in fields):
        raise ValueError("a collect tool parses at least one field")
    return Collect(declaration=_declaration(value.get(_DECLARATION)), fields=tuple(fields),
                   ack=_text(value.get(_ACK)))


def tool_from_config(value: Any) -> Optional[CallLocalTool]:
    """The tool `to_config` wrote; None for any other shape (never repaired)."""
    if not isinstance(value, dict):
        return None
    try:
        if value.get(_KIND) == SERVE_LIST:
            return _serve_list(value)
        if value.get(_KIND) == COLLECT:
            return _collect(value)
    except (TypeError, ValueError):
        return None
    return None


def tools_from_config(value: Any) -> Tuple[Tuple[CallLocalTool, ...], Tuple[str, ...]]:
    """The call's tools from the config's `CALL_LOCAL_TOOLS_FIELD` list, and a problem line per entry refused (an
    unreadable shape, or a second tool of one name). Not a list: no tool, one problem."""
    if not isinstance(value, list):
        return (), ("the call-local tools are not a list",)
    tools: List[CallLocalTool] = []
    problems: List[str] = []
    for index, raw in enumerate(value):
        tool = tool_from_config(raw)
        if tool is None:
            problems.append(f"call-local tool {index} is unreadable")
        elif any(t.name == tool.name for t in tools):
            problems.append(f"call-local tool {index} repeats the name {tool.name}")
        else:
            tools.append(tool)
    return tuple(tools), tuple(problems)


# ----------------------------------------------------------------------------- answering

def _arguments(arguments: Any) -> Dict[str, Any]:
    if isinstance(arguments, dict):
        return arguments
    if not isinstance(arguments, str) or not arguments.strip():
        return {}
    try:
        parsed = json.loads(arguments)
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _days(raw: Any) -> Tuple[bool, Optional[int]]:
    """(valid, days) of a `days_back` argument: None days when not given."""
    if raw is None or raw == "":
        return True, None
    if isinstance(raw, bool):
        return False, None
    if isinstance(raw, float) and raw.is_integer():
        raw = int(raw)
    if isinstance(raw, str) and raw.strip().isdigit():
        raw = int(raw.strip())
    return (True, raw) if isinstance(raw, int) and raw >= 0 else (False, None)


def _no_value_match(f: ListFilter, items: Sequence[ListItem]) -> str:
    """A `folded` filter's note for a value no item holds: the values the items hold, each once, as data."""
    values: List[str] = []
    for item in items:
        value = item.get(f.field)
        if value and fold(value) not in {fold(v) for v in values}:
            values.append(value)
    if not values:
        return f.no_values
    shown = ", ".join(_quoted(v) for v in values[:f.values_shown])
    more = f.values_more if len(values) > f.values_shown else ""
    return f.no_match.replace(_VALUES_SLOT, shown).replace(_MORE_SLOT, more)


def serve(tool: ServeList, arguments: Any, served: Set[str]) -> Tuple[str, Tuple[str, ...]]:
    """The answer to one call of a `serve_list` tool, and the keys it serves now (folded; the caller adds them to
    `served`, the keys already served in this call, which are not served again). Records nothing."""
    if not tool.items:
        return tool.texts[_NONE], ()
    args = _arguments(arguments)
    windows: List[Tuple[ListFilter, int]] = []
    for f in tool.filters:
        if f.match == DAYS_BACK:
            valid, days = _days(args.get(f.argument))
            if not valid:
                return f.bad_argument, ()
            if days is not None:
                windows.append((f, days))
    matching = list(tool.items)
    for f in tool.filters:
        raw = args.get(f.argument)
        wanted = fold(raw) if f.match == FOLDED and isinstance(raw, str) else ""
        if wanted:
            matching = [item for item in matching if fold(item.get(f.field)) == wanted]
            if not matching:
                return _no_value_match(f, tool.items), ()
    for f, days in windows:
        since = tool.day - timedelta(days=days)
        matching = [item for item in matching if date.fromisoformat(item.get(f.field)) >= since]
        if not matching:
            return f.no_match, ()
    fresh = [item for item in matching if fold(item.key) not in served]
    if not fresh:
        return tool.texts[_ALL_GIVEN], ()
    given = fresh[:tool.cap]
    lines: List[str] = [f"{tool.name}: ["]
    lines += ["    {" + ", ".join(f"{name}: {_quoted(item.get(name))}" for name in tool.shown) + "}" for item in given]
    lines += ["]", tool.texts[_MORE_LEFT] if len(fresh) > len(given) else tool.texts[_NONE_LEFT]]
    return "\n".join(lines), tuple(fold(item.key) for item in given)


def collect(tool: Collect, arguments: Any) -> Optional[str]:
    """The note one call of a `collect` tool carries: its fields' values, stripped, one per line in the tool's order;
    None when `arguments` is not a JSON object string or a field is missing, not a string or blank. The call is
    acknowledged either way; None only means nothing is kept."""
    if not isinstance(arguments, str):
        return None
    try:
        parsed = json.loads(arguments)
    except ValueError:
        return None
    if not isinstance(parsed, dict):
        return None
    values = [parsed.get(name) for name in tool.fields]
    if not all(isinstance(v, str) and v.strip() for v in values):
        return None
    return "\n".join(str(v).strip() for v in values)
