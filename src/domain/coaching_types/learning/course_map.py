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
- an item's "correct from" level, when its line writes one in a ` · ` segment `correct from <level>` (`A2`, `B1-B2`):
  the first level written, for a card to render which items this stage corrects. It is read for rendering only: a line
  without one (`never corrected`, `correct from: the PCIC level`) is still an item, with no level.

The module holds the map, its parts and its items on purpose (one concept), waiving the one-public-class
rule.

Public interface:
    COURSE_MAP_FILE, MapItem, MapPart, CourseMap
    parse_course_map(text) -> CourseMap
    correct_from_of(item_text) -> Optional[str]         an item's "correct from" level, for rendering only
    item_id_of(value, course_map) -> Optional[str]      the map's own spelling of an id, matched without case
    CourseMapError
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, Final, List, Optional, Tuple

COURSE_MAP_FILE: Final[str] = "course_map.md"

_PART = re.compile(r"##\s+(?P<name>\S.*?)\s*")
_ITEM = re.compile(r"-\s+(?P<id>[A-Z]{1,3}\d{2,3}[a-z]?)\s+·\s+(?P<text>\S.*?)\s*")
_CORRECT_FROM = re.compile(r"(?:^|·\s+)correct from\s+(?P<level>[ABC][12](?:-[ABC][12])?)(?![\w-])")


class CourseMapError(ValueError):
    """A map text that cannot be the course map: no part with items, or an id written twice."""


@dataclass(frozen=True)
class MapItem:
    """One item of a part: its id, its text (the rest of its line), and its "correct from" level as the line writes
    it (None when the line writes none), for rendering only."""

    item_id: str
    text: str
    correct_from: Optional[str] = None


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


def correct_from_of(item_text: str) -> Optional[str]:
    """The first "correct from" level an item's text writes (`A1`, `B1-B2`), None when it writes none. Read for a card to
    render; never a check: a missing or odd level refuses nothing."""
    found = _CORRECT_FROM.search(item_text)
    return found.group("level") if found is not None else None


def parse_course_map(text: str) -> CourseMap:
    """The map's parts and items. A part without items (guidance text) is left out. CourseMapError when no part holds an
    item or an id is written twice."""
    parts: List[Tuple[str, List[MapItem]]] = []
    seen: Dict[str, int] = {}
    for number, line in enumerate(text.splitlines(), 1):
        part = _PART.fullmatch(line)
        if part is not None:
            parts.append((part.group("name"), []))
            continue
        item = _ITEM.fullmatch(line)
        if item is not None and parts:
            item_id = item.group("id")
            if item_id in seen:
                raise CourseMapError(f"line {number}: item {item_id} is already on line {seen[item_id]}")
            seen[item_id] = number
            parts[-1][1].append(MapItem(item_id, item.group("text"), correct_from_of(item.group("text"))))
    found = tuple(MapPart(name, tuple(items)) for name, items in parts if items)
    if not found:
        raise CourseMapError("no part holds an item: a part is a '## ' heading, an item a line '- <id> · <text>'")
    return CourseMap(found)


def item_id_of(value: str, course_map: CourseMap) -> Optional[str]:
    """The id of the map's item `value` names (case and surrounding spaces ignored), in the map's own spelling; None
    when the map holds no such item."""
    wanted = value.strip().casefold()
    return next((i for i in course_map.item_ids if i.casefold() == wanted), None) if wanted else None
