"""The parser of a pack in the record layout (COACHING_PLATFORM_RFC §5.6.4): the text files of one `packs/<code>/` to a
`Pack`. Pure: stdlib and domain.

**It runs when a pack is uploaded** (`course_pack.parse_packs`, called by `composition/language_pack_setup.py`), never at
a start of the main service, which reads packs already parsed (decisions/coaching_packs_in_firestore.md). What it raises
refuses the upload. It refuses only what would later store or count something wrongly, or leave a line unread; a
reference to an id the pack does not have, which only reads worse, is a test's to find.

| File | Its records |
|---|---|
| `pack.yaml` | `code`, `version`, `names`, `layers: {<layer>: {languages: [...], file: l1/<name>.md}}` |
| `course_map.md` | the course items, full lines: `- G30 · <text> · <field>: <value> · …` |
| `levels/<half>.md`, one for each half-level the pack has (`pack.HALVES`) | can-dos (item shape), the items this half-level teaches (`- G30 · <short name>`), and what it takes from the lists (`- FN001: …`); the order it is taught in (below) |
| `registers.md` | the lists: `- FN001: …`, a function group as `- FG1: …` |
| `l1/<name>.md`, one per layer | the typical transfer errors, item shape |
| `checks.md` | the check tasks, item shape |
| `ids.lock` | every id the pack ever had, one a line (`#` starts a comment); add-only |

**No line is half read.** A line that starts `- <pack id>` is a record: one that is not in its file's shape is refused
with its line number, never skipped. Every other line is the tutor's text. In a record, ` · ` separates segments; a
segment `<field>: <value>` is a field (and `appears A1`, `correct from A1`, `counts from B2`, `recognise from A1`,
`from A2` without the colon, as the course map writes them); any other segment belongs to the one before it.

**The order inside a half-level** is the numbered list under a level file's heading that ends in `Order inside the
half-level`: one step per number, its lines joined. A step's words up to `Reason:` name what it teaches and what it
builds toward: of the ids there, the can-dos (`CD`) are its can-dos and every other is its items, a range (`F01–F04`)
being the pack's ids of that kind between its ends. A `- ` line there is what goes on along every step. It is the tutor's prose, so nothing in it is refused: a file without
the list has no order, and an id the pack does not hold is left out (a test holds every shipped step to its pack).

**What it refuses** (TemplateError naming the file, and the line where there is one):
- a manifest with a missing or unknown key, a code that is not its folder's, a version that is no whole number from 1, a
  first language in two layers, a file missing or that the layout does not know (which half-levels a pack has is its own
  choice, so a level file is never asked for: one that was forgotten leaves its ids in the lock or its items untaught);
- a line that starts as a record and does not read as one of its file, and an id written twice;
- an item no half-level teaches, or two do; an item placed that the map does not hold;
- a can-do of another half-level's file, of no skill, with fewer than two kinds of prompt, for listening or speaking
  without a function cell, for reading or writing without a genre; a check task of no known kind;
- a transfer error whose item the pack does not hold, one with neither an item nor a level it appears at, and one whose
  `correct from` or `counts from` differs from its item's (where both lines write a level), and one whose optional
  `shows in` says anything but `speech` (a mistake that comes out only when the learner reads or speaks aloud);
- an id of `ids.lock` the pack no longer has (a record is retired, never removed or renumbered), and an id of the pack
  the lock does not list (its later removal would go unseen).
A retired record is held to its shape and its place only.

Public interface:
    PACK_FILE, RECORD_KEYS, is_record_file(name)
    parse_pack(code, manifest, files, skills) -> Pack
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, Final, Iterable, List, Mapping, Optional, Set, Tuple

from ...project_template import TemplateError
from .course_map import COURSE_MAP_FILE
from .pack import (GRAMMAR, HALVES, ID, PACK_ID, PHRASE, SHOWS_IN, SOUND_PRODUCE, SOUND_RECOGNISE, SPEECH, CanDo, CheckTask,
                   L1Error, Layer, ListEntry, OrderStep, Pack, PackItem, half_slug)

PACK_FILE: Final[str] = "pack.yaml"
REGISTERS, CHECKS, IDS_LOCK = "registers.md", "checks.md", "ids.lock"
LEVEL_FILES: Final[Mapping[str, str]] = {f"levels/{half_slug(half)}.md": half for half in HALVES}
RECORD_KEYS: Final = frozenset({"code", "version", "layers"})     # the manifest keys only this layout has
MANIFEST_KEYS: Final = RECORD_KEYS | {"names"}
_LAYER_KEYS = frozenset({"languages", "file"})
_LAYER_FILE = re.compile(r"l1/[a-z][a-z0-9_]*\.md")
_LAYER_NAME = re.compile(r"[a-z][a-z0-9_]*")
_FIRST_LANGUAGE = re.compile(r"[a-z]{2,3}")
_NAME = re.compile(r"\w+")

_ITEM_PARTS: Final[Mapping[str, str]] = {"G": GRAMMAR, "S": SOUND_PRODUCE, "H": SOUND_RECOGNISE, "F": PHRASE}
_LISTS = frozenset({"FG", "FN", "NE", "NG", "OR", "TG"})
_CHECK_KINDS = frozenset({"level", "block", "both"})
_BY_CELL, _BY_GENRE = frozenset({"listening", "speaking"}), frozenset({"reading", "writing"})

_RECORD = re.compile(rf"-\s+(?P<id>{ID}|FG\d)\b(?P<rest>.*)")
_LISTED = re.compile(r"(?P<more>(?:, [A-Z]{2}\d{2,4})*): (?P<text>\S.*)")
_FIELD = re.compile(r"(?P<name>[a-z][a-z0-9 ]*):\s+(?P<value>\S.*)")
_BARE = re.compile(r"(?P<name>appears|correct from|counts from|recognise from|from)\s+(?P<value>\S.*)")
_LEVEL = re.compile(r"(?:A0|[ABC][12]\+?)")
_CELL = re.compile(r"FG\d\.(?:A0|[ABC][12])")
_PROMPT = re.compile(r"(?:^|;\s+)(p\d)\s+")
_SEPARATOR = " · "
_ORDER_HEADING = re.compile(r"#+ .*\bOrder inside the half-level")
_STEP = re.compile(r"(?:(\d+)\.|-)\s+(\S.*)")
_NAMED = re.compile(rf"\b({ID})\b(?:\s?[–-]\s?({ID})\b)?")
_CAN_DO = re.compile(r"\bCD\d{2,4}[a-z]?\b")
_REASON = re.compile(r"\breason:\s*", re.IGNORECASE)


def _kind(id_: str) -> str:
    """The capitals of an id: what its record is."""
    return re.sub(r"\d.*", "", id_)


def _place(id_: str) -> Tuple[str, int, str]:
    """Where an id stands among its kind: by its number, then its letter (`G11` comes before `G104`)."""
    digits = "".join(c for c in id_ if c.isdigit())
    return _kind(id_), int(digits), id_.rpartition(digits)[2]


@dataclass(frozen=True)
class _Line:
    """One record line: where it stands, its id, its words and its fields."""

    where: str
    id: str
    text: str
    fields: Mapping[str, str]

    @property
    def kind(self) -> str:
        return _kind(self.id)

    def get(self, name: str) -> str:
        return self.fields.get(name, "")

    def level(self, name: str) -> Optional[str]:
        """The level the field starts with, None when it starts with none (`never corrected`)."""
        found = _LEVEL.match(self.get(name))
        return found.group(0) if found is not None else None

    def rest(self, *read: str) -> Dict[str, str]:
        """The fields code gives no name to."""
        return {k: v for k, v in self.fields.items() if k not in read}

    def refuse(self, why: str) -> TemplateError:
        return TemplateError(f"{self.where}: {self.id} {why}")


def is_record_file(name: str) -> bool:
    """Whether `name`, a path inside a pack's folder, is a file of the record layout alone."""
    return name in LEVEL_FILES or name in (REGISTERS, CHECKS, IDS_LOCK) or _LAYER_FILE.fullmatch(name) is not None


def _record(where: str, id_: str, rest: str) -> _Line:
    """The line's segments, each a field or the end of what came before it; a field written twice keeps both."""
    text, last = "", ""
    found: Dict[str, str] = {}
    for n, segment in enumerate(s.strip() for s in rest.split(_SEPARATOR)):
        field = (_FIELD.fullmatch(segment) or _BARE.fullmatch(segment)) if n else None
        if field is not None:
            last = field.group("name")
            found[last] = _SEPARATOR.join([found[last], field.group("value")] if last in found
                                          else [field.group("value")])
        elif last:
            found[last] += _SEPARATOR + segment
        else:
            text = _SEPARATOR.join([text, segment] if n else [segment])
    return _Line(where, id_, text, found)


def _rows(text: str) -> List[str]:
    """`text`'s lines, split at `\\n` alone (the reader strips a `\\r`): `splitlines` also ends a line at a pasted
    U+2028 or U+0085, and the rest of that record would be dropped unread."""
    return text.split("\n")


class _Reader:
    """One pack's files read into lines; it knows each id once."""

    def __init__(self, code: str, files: Mapping[str, str]) -> None:
        self._code = code
        self._files = files
        self._seen: Dict[str, str] = {}

    def where(self, name: str, number: int = 0) -> str:
        return f"packs/{self._code}/{name}" + (f": line {number}" if number else "")

    def lines(self, name: str) -> Tuple[List[_Line], List[Tuple[str, str]]]:
        """The file's records in the item shape, and its checklist lines as (id, text)."""
        items: List[_Line] = []
        listed: List[Tuple[str, str]] = []
        for number, raw in enumerate(_rows(self._files[name]), 1):
            record = _RECORD.fullmatch(raw.strip())
            if record is None:
                continue
            id_, rest = record.group("id"), record.group("rest")
            where = self.where(name, number)
            entry = _LISTED.fullmatch(rest)
            if entry is not None and _kind(id_) in _LISTS:
                ids = [id_] + [i for i in entry.group("more").split(", ") if i]
                listed += [(i, entry.group("text").strip()) for i in ids]
            elif rest.startswith(_SEPARATOR) and rest[len(_SEPARATOR):].strip():
                items.append(_record(where, id_, rest[len(_SEPARATOR):].strip()))
            else:
                raise TemplateError(f"{where}: {id_} is neither '- <id>{_SEPARATOR}<text>' nor a list's '- <id>: <text>'")
        return items, listed

    def new(self, id_: str, where: str) -> None:
        if id_ in self._seen:
            raise TemplateError(f"{where}: {id_} is already in {self._seen[id_]}")
        self._seen[id_] = where

    def only(self, name: str, *kinds: str) -> List[_Line]:
        """The file's records, all of `kinds` and new to the pack; a checklist line is none of its shape."""
        items, listed = self.lines(name)
        if listed:
            raise TemplateError(f"{self.where(name)}: {listed[0][0]} is a list's entry, not a record of this file")
        for line in items:
            if line.kind not in kinds:
                raise line.refuse(f"is no record of this file ({', '.join(kinds)})")
            self.new(line.id, line.where)
        return items

    def locked(self) -> None:
        """The pack's ids against `ids.lock` (module docstring)."""
        where = self.where(IDS_LOCK)
        ids: Set[str] = set()
        for line in _rows(self._files[IDS_LOCK]):
            id_ = line.split("#", 1)[0].strip()
            if not id_:
                continue
            if not PACK_ID.fullmatch(id_) or id_ in ids:
                raise TemplateError(f"{where}: {id_!r} is no pack id, or is listed twice")
            ids.add(id_)
            if id_ not in self._seen:
                raise TemplateError(f"{where}: {id_} is in no file of the pack: a record is retired, never removed or "
                                    f"renumbered")
        for id_ in self._seen:
            if PACK_ID.fullmatch(id_) and id_ not in ids:
                raise TemplateError(f"{where}: {id_} is not listed; add the pack's new ids")


def _ids(line: _Line, name: str, shape: "re.Pattern[str]") -> Tuple[str, ...]:
    """The ids the field lists, comma-separated; a piece that is none is refused."""
    pieces = [p.strip() for p in line.get(name).split(",") if p.strip()]
    for piece in pieces:
        if not shape.fullmatch(piece):
            raise line.refuse(f"{name}: {piece!r} is no id")
    return tuple(pieces)


def _named(text: str, known: Iterable[str]) -> Tuple[str, ...]:
    """The pack's ids `text` names, each once in its order; a range stands for the ids of its kind between its ends, in the
    order of their numbers."""
    ids = sorted((i for i in known if PACK_ID.fullmatch(i)), key=_place)
    found: List[str] = []
    for first, last in _NAMED.findall(text):
        found += [i for i in ids if _kind(i) == _kind(first) and _place(first) <= _place(i) <= _place(last)] if last else [first]
    return tuple(i for i in dict.fromkeys(found) if i in ids)


def _order(text: str, half: str, known: Iterable[str]) -> List[OrderStep]:
    """A level file's order (module docstring)."""
    steps: List[Tuple[int, List[str]]] = []
    inside = False
    for raw in map(str.strip, _rows(text)):
        if raw.startswith("#"):
            inside = _ORDER_HEADING.fullmatch(raw) is not None
        elif inside and (found := _STEP.fullmatch(raw)):
            steps.append((int(found.group(1) or 0), [found.group(2)]))
        elif inside and steps and raw:
            steps[-1][1].append(raw)
    out: List[OrderStep] = []
    for number, lines in steps:
        words, reason = [*_REASON.split(" ".join(lines), maxsplit=1), ""][:2]
        ids = _named(words, known)
        out.append(OrderStep(f"ST{HALVES.index(half)}{number:02d}", half, words.strip(" ·"),
                             tuple(i for i in ids if _kind(i) != "CD"), tuple(i for i in ids if _kind(i) == "CD"),
                             reason.strip()))
    return out


def _can_do(line: _Line, half: str, skills: Tuple[str, ...]) -> CanDo:
    if line.get("half") != half:
        raise line.refuse(f"is a can-do of {line.get('half') or 'no half-level'} in the file of {half}")
    skill = line.get("skill")
    if skill not in skills:
        raise line.refuse(f"skill: one of {', '.join(skills)}, not {skill!r}")
    cells, genres = _ids(line, "cells", _CELL), _ids(line, "genres", PACK_ID)
    pieces = _PROMPT.split(line.get("prompts"))
    if pieces[0].strip():
        raise line.refuse("prompts: each starts with its kind (p1 …; p2 …)")
    prompts = tuple((kind, text.strip()) for kind, text in zip(pieces[1::2], pieces[2::2]))
    retired = line.get("retired")
    if not retired:
        if len({kind for kind, _ in prompts}) < 2:
            raise line.refuse("has fewer than two kinds of prompt")
        if skill in _BY_CELL and not cells:
            raise line.refuse("is a listening or speaking can-do without a cell")
        if skill in _BY_GENRE and not genres:
            raise line.refuse("is a reading or writing can-do without a genre")
    return CanDo(line.id, skill, half, line.text, cells, genres, prompts, _ids(line, "uses", PACK_ID),
                 line.get("life"), line.get("source"), retired,
                 line.rest("skill", "half", "cells", "genres", "prompts", "uses", "life", "source", "retired"))


def _check_task(line: _Line) -> CheckTask:
    kind = line.get("check")
    covers = tuple(dict.fromkeys(_CAN_DO.findall(line.get("covers"))))
    if kind not in _CHECK_KINDS and not line.get("retired"):
        raise line.refuse(f"check: one of {', '.join(sorted(_CHECK_KINDS))}, not {kind!r}")
    return CheckTask(line.id, kind, line.text, covers, line.get("retired"), line.rest("check", "covers", "retired"))


def _error(line: _Line, layer: Layer, items: Mapping[str, PackItem], full: Mapping[str, _Line],
           halves: Iterable[str]) -> L1Error:
    named = PACK_ID.match(line.get("item"))
    # A list's entry (OR, FN) is no course item: it has no half-level of its own.
    item = named.group(0) if named is not None and _kind(named.group(0)) in _ITEM_PARTS else None
    appears = line.level("appears")
    half: Optional[str] = None
    if item is not None:
        if item not in items:
            raise line.refuse(f"names {item}, no item of the pack")
        half = items[item].half
        for name in ("correct from", "counts from"):
            own, its = line.level(name), full[item].level(name)
            if own is not None and its is not None and own != its and not line.get("retired"):
                raise line.refuse(f"is '{name} {own}' and its item {item} '{name} {its}'")
    elif appears is not None and appears in halves:
        half = appears
    if half is None:
        raise line.refuse("names neither an item of the course nor a level of the course it appears at")
    if line.get(SHOWS_IN) not in ("", SPEECH) and not line.get("retired"):
        raise line.refuse(f"{SHOWS_IN}: {SPEECH}, or no such field, not {line.get(SHOWS_IN)!r}")
    languages = tuple(p.strip() for p in line.get("l1").split(",") if p.strip()) or layer.languages
    return L1Error(line.id, layer.name, languages, half, line.text, item, line.level("correct from"),
                   line.level("counts from"), line.get("retired"), line.rest("l1", "item", "retired"))


def _manifest(code: str, raw: Any) -> Tuple[int, Tuple[str, ...], Tuple[Layer, ...]]:
    where = f"packs/{code}/{PACK_FILE}"

    def bad(why: str) -> TemplateError:
        return TemplateError(f"{where}: {why}")

    if set(raw) != MANIFEST_KEYS:
        raise bad(f"has the keys {sorted(map(str, raw))}, a pack of records has {sorted(MANIFEST_KEYS)}")
    if raw["code"] != code:
        raise bad(f"code: {raw['code']!r} is not its folder's")
    version = raw["version"]
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise bad("version: a whole number from 1")
    names = raw["names"]
    if not isinstance(names, list) or not names or not all(isinstance(n, str) and _NAME.fullmatch(n) for n in names):
        raise bad("names: a list of the one-word names the language goes by")
    if not isinstance(raw["layers"], Mapping):
        raise bad("layers: a mapping of first-language layers")
    layers: List[Layer] = []
    served: Dict[str, str] = {}
    for name, layer in raw["layers"].items():
        at = f"layers.{name}"
        if not _LAYER_NAME.fullmatch(str(name)) or not isinstance(layer, Mapping) or set(layer) != _LAYER_KEYS:
            raise bad(f"{at}: a name of small letters, with {sorted(_LAYER_KEYS)}")
        languages, file = layer["languages"], str(layer["file"])
        if not isinstance(languages, list) or not languages or not all(
                isinstance(x, str) and _FIRST_LANGUAGE.fullmatch(x) for x in languages):
            raise bad(f"{at}.languages: a list of language codes")
        if not _LAYER_FILE.fullmatch(file) or file in [other.file for other in layers]:
            raise bad(f"{at}.file: l1/<name>.md, one per layer")
        for language in languages:
            if language in served:
                raise bad(f"{at}: {language} is already a language of the layer {served[language]}")
            served[language] = str(name)
        layers.append(Layer(str(name), tuple(languages), file))
    return version, tuple(dict.fromkeys(n.casefold() for n in names)), tuple(layers)


def _files_problem(code: str, files: Mapping[str, str], layers: Tuple[Layer, ...]) -> Optional[str]:
    wanted = {PACK_FILE, COURSE_MAP_FILE, REGISTERS, CHECKS, IDS_LOCK, *(layer.file for layer in layers)}
    missing, unknown = sorted(wanted - set(files)), sorted(set(files) - wanted - set(LEVEL_FILES))
    if missing:
        return f"packs/{code}/{missing[0]}: missing"
    return f"packs/{code}/{unknown[0]}: no layer of the manifest names it" if unknown else None


def parse_pack(code: str, manifest: Any, files: Mapping[str, str], skills: Tuple[str, ...]) -> Pack:
    """The pack of folder `code`: its loaded `pack.yaml` mapping, its text files by path inside the folder, and the
    skills a can-do may be of. TemplateError for what the module docstring lists."""
    version, names, layers = _manifest(code, manifest)
    problem = _files_problem(code, files, layers)
    if problem:
        raise TemplateError(problem)
    levels = {name: half for name, half in LEVEL_FILES.items() if name in files}
    reader = _Reader(code, files)
    full = {line.id: line for line in reader.only(COURSE_MAP_FILE, *_ITEM_PARTS)}
    placed: Dict[str, str] = {}
    can_dos: List[CanDo] = []
    lists: List[ListEntry] = []
    others, registered = reader.lines(REGISTERS)
    if others:
        raise others[0].refuse("is no list's entry ('- <id>: <text>')")
    for id_, text in registered:
        reader.new(id_, reader.where(REGISTERS))
        lists.append(ListEntry(id_, text))
    for name, half in levels.items():
        lines, listed = reader.lines(name)
        for line in lines:
            if line.kind == "CD":
                reader.new(line.id, line.where)
                can_dos.append(_can_do(line, half, skills))
            elif line.id not in full:
                raise line.refuse(f"is no item of {COURSE_MAP_FILE}")
            elif line.fields:
                raise line.refuse(f"is placed by its short name alone; its full line is {COURSE_MAP_FILE}'s")
            elif line.id in placed:
                raise line.refuse(f"is taught at {placed[line.id]} already")
            else:
                placed[line.id] = half
        lists += [ListEntry(id_, text, half) for id_, text in listed]
    for id_, line in full.items():
        if id_ not in placed:
            raise line.refuse("is taught at no half-level: no levels/ file places it")
    items = {id_: PackItem(id_, _ITEM_PARTS[line.kind], placed[id_], line.text, line.level("correct from"),
                           line.get("check"), line.get("retired"), line.rest("check", "retired"))
             for id_, line in full.items()}
    errors = [_error(line, layer, items, full, levels.values()) for layer in layers for line in reader.only(layer.file, "XL")]
    checks = [_check_task(line) for line in reader.only(CHECKS, "CHK")]
    reader.locked()
    known = {*items, *(c.id for c in can_dos), *(entry.id for entry in lists)}
    order = [step for name, half in levels.items() for step in _order(files[name], half, known)]
    return Pack(code, version, names, layers, tuple(items.values()), tuple(can_dos), tuple(errors), tuple(checks),
                tuple(lists), tuple(order))
