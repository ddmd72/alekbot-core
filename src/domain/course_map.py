"""A Learning project's course map, `course_map.md` (alek-ops `designs/learning_cycle_plan.md` §1, unit Ю1). Pure: stdlib
only.

The map is a project file the bot reads: the course of one language, part by part (grammar, sounds, phrases), each
part's items in the order they are served. It is copied into the project from the language's pack
(`course_pack`), so the learner's errors never rebuild it: they decide only whether to correct now, whether an item is
passed or needs another round, and whether a dated situation's phrases go ahead of the queue. Everything in the file is
text for the model, except what this module reads:

- a part is a `## ` heading; the items under it belong to it, in file order (that order is the part's queue);
- an item is a line `- <id> · <the item's text>`, its id a capital letter or three, two or three digits and an optional
  lower-case letter (`G01`, `G09a`, `S02c`, `F13`); an id is the map's own spelling and appears once in the file;
- an item's states are the lines under it that code writes, one per state recorded, in the order written:
  `  - <YYYY-MM-DD> · <state> · <reason>`, and ` · next check <YYYY-MM-DD>` when a day was given. The last one is the
  item's state now; the earlier ones stay as its history, so a later session sees each round an item took;
- an item's "correct from" level, when its line writes one in a ` · ` segment `correct from <level>` (`A2`, `B1-B2`):
  the first level written, for a card to render which items this stage corrects. It is read for rendering only: a line
  without one (`never corrected`, `correct from: the PCIC level`) is still an item, with no level.

The states (the model's judgement, with its reason): `passed` (the item's check showed it), `another_round` (practised,
not yet shown), `too_early` (not ready, or its "correct from" level is above the learner's stage) and `assumed` (before
the learner's starting point, until a check shows otherwise). Code never computes a position, a rank or a next item:
the model reads the map and judges; code holds only that a state or a target names an item of this map.

The module holds the map, its parts, its items and their states on purpose (one concept), waiving the one-public-class
rule.

Public interface:
    COURSE_MAP_FILE, ITEM_STATES, ItemState, MapItem, MapPart, CourseMap
    parse_course_map(text) -> CourseMap
    correct_from_of(item_text) -> Optional[str]         an item's "correct from" level, for rendering only
    item_id_of(value, course_map) -> Optional[str]      the map's own spelling of an id, matched without case
    with_item_state(text, item_id, state, reason, next_check, today) -> str
    CourseMapError
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Dict, Final, List, Optional, Tuple

COURSE_MAP_FILE: Final[str] = "course_map.md"
ITEM_STATES: Final[Tuple[str, ...]] = ("passed", "another_round", "too_early", "assumed")
STATE_SEPARATOR: Final[str] = " · "
NEXT_CHECK_LABEL: Final[str] = "next check "

_PART = re.compile(r"##\s+(?P<name>\S.*?)\s*")
_ITEM = re.compile(r"-\s+(?P<id>[A-Z]{1,3}\d{2,3}[a-z]?)\s+·\s+(?P<text>\S.*?)\s*")
_CORRECT_FROM = re.compile(r"(?:^|·\s+)correct from\s+(?P<level>[ABC][12](?:-[ABC][12])?)(?![\w-])")
_STATE = re.compile(r"(?P<indent>[ \t]+)-\s+(?P<day>\d{4}-\d{2}-\d{2})\s+·\s+(?P<state>[a-z_]+)\s+·\s+(?P<rest>\S.*?)\s*")


class CourseMapError(ValueError):
    """A map text that cannot be the course map: no part with items, or an id written twice."""


@dataclass(frozen=True)
class ItemState:
    """One state recorded on an item: the day code wrote it, the state, the model's reason and the next check's day."""

    day: date
    state: str
    reason: str
    next_check: Optional[date] = None


@dataclass(frozen=True)
class MapItem:
    """One item of a part: its id, its text (the rest of its line), its states in the order written, and its "correct
    from" level as the line writes it (None when the line writes none), for rendering only."""

    item_id: str
    text: str
    states: Tuple[ItemState, ...] = ()
    correct_from: Optional[str] = None

    @property
    def state(self) -> Optional[ItemState]:
        """The item's state now (the last one written), None when none was written yet."""
        return self.states[-1] if self.states else None


@dataclass(frozen=True)
class MapPart:
    """One part of the course (a `## ` heading) and its items in file order: the part's queue."""

    name: str
    items: Tuple[MapItem, ...]


@dataclass(frozen=True)
class CourseMap:
    """The parts that hold items, in file order."""

    parts: Tuple[MapPart, ...]

    @property
    def item_ids(self) -> Tuple[str, ...]:
        """Every item id, part by part, in file order."""
        return tuple(item.item_id for part in self.parts for item in part.items)

    def item(self, item_id: str) -> Optional[MapItem]:
        """The item of that exact id, or None."""
        return next((i for p in self.parts for i in p.items if i.item_id == item_id), None)


def _state_of(found: "re.Match[str]") -> Optional[ItemState]:
    try:
        day = date.fromisoformat(found.group("day"))
    except ValueError:
        return None
    if found.group("state") not in ITEM_STATES:
        return None
    reason, next_check = found.group("rest"), None
    head, sep, tail = reason.rpartition(STATE_SEPARATOR)
    if sep and tail.startswith(NEXT_CHECK_LABEL):
        try:
            next_check = date.fromisoformat(tail[len(NEXT_CHECK_LABEL):].strip())
            reason = head
        except ValueError:
            next_check = None
    return ItemState(day, found.group("state"), reason.strip(), next_check)


def correct_from_of(item_text: str) -> Optional[str]:
    """The first "correct from" level an item's text writes (`A1`, `B1-B2`), None when it writes none. Read for a card to
    render; never a check: a missing or odd level refuses nothing."""
    found = _CORRECT_FROM.search(item_text)
    return found.group("level") if found is not None else None


def parse_course_map(text: str) -> CourseMap:
    """The map's parts, items and states. A part without items (guidance text) is left out; a line under an item that
    is not a state line ends the item's states. CourseMapError when no part holds an item or an id is written twice."""
    parts: List[Tuple[str, List[MapItem]]] = []
    seen: Dict[str, int] = {}
    current: Optional[Tuple[str, str, List[ItemState]]] = None

    def close_item() -> None:
        nonlocal current
        if current is not None and parts:
            parts[-1][1].append(MapItem(current[0], current[1], tuple(current[2]), correct_from_of(current[1])))
        current = None

    for number, line in enumerate(text.splitlines(), 1):
        part = _PART.fullmatch(line)
        if part is not None:
            close_item()
            parts.append((part.group("name"), []))
            continue
        item = _ITEM.fullmatch(line)
        if item is not None and parts:
            close_item()
            item_id = item.group("id")
            if item_id in seen:
                raise CourseMapError(f"line {number}: item {item_id} is already on line {seen[item_id]}")
            seen[item_id] = number
            current = (item_id, item.group("text"), [])
            continue
        state = _STATE.fullmatch(line) if current is not None else None
        read = _state_of(state) if state is not None else None
        if read is not None and current is not None:
            current[2].append(read)
            continue
        if line.strip():
            close_item()
    close_item()
    found = tuple(MapPart(name, tuple(items)) for name, items in parts if items)
    if not found:
        raise CourseMapError("no part holds an item: a part is a '## ' heading, an item a line '- <id> · <text>'")
    return CourseMap(found)


def item_id_of(value: str, course_map: CourseMap) -> Optional[str]:
    """The id of the map's item `value` names (case and surrounding spaces ignored), in the map's own spelling; None
    when the map holds no such item."""
    wanted = value.strip().casefold()
    return next((i for i in course_map.item_ids if i.casefold() == wanted), None) if wanted else None


def _state_line(today: date, state: str, reason: str, next_check: Optional[date]) -> str:
    line = f"  - {today.isoformat()}{STATE_SEPARATOR}{state}{STATE_SEPARATOR}{reason}"
    return line + (f"{STATE_SEPARATOR}{NEXT_CHECK_LABEL}{next_check.isoformat()}" if next_check is not None else "")


def with_item_state(text: str, item_id: str, state: str, reason: str, next_check: Optional[date],
                    today: date) -> str:
    """`text` with one state line written under the item `item_id` (the map's own spelling), after the states it
    already holds; the same state, reason and next check written again on the same day changes nothing. ValueError when
    the state is not one of `ITEM_STATES`, the reason is empty or breaks the line, or the map holds no such item."""
    if state not in ITEM_STATES:
        raise ValueError(f"state is one of {', '.join(ITEM_STATES)}")
    reason = " ".join(reason.split())
    if not reason or STATE_SEPARATOR in reason + " " or reason.startswith(STATE_SEPARATOR.strip()):
        raise ValueError("reason is one line without ' · '")
    lines = text.split("\n")
    at = next((n for n, line in enumerate(lines)
               if (found := _ITEM.fullmatch(line)) is not None and found.group("id") == item_id), None)
    if at is None:
        raise ValueError(f"{item_id} is not an item of the map")
    end = at + 1
    while end < len(lines) and (found := _STATE.fullmatch(lines[end])) is not None and _state_of(found) is not None:
        end += 1
    line = _state_line(today, state, reason, next_check)
    if any(existing.strip() == line.strip() for existing in lines[at + 1:end]):
        return text
    return "\n".join([*lines[:end], line, *lines[end:]])
