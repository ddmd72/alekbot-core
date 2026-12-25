"""A language's course pack as records (COACHING_PLATFORM_RFC §5.6.4). Pure: stdlib only.

`pack_parse.py` builds a `Pack` from the files of `packs/<code>/` in the record layout; `pack_use.py` gives the kernel
what its `pack` point asks for. This module holds the records of one family on purpose, waiving the one-public-class
rule (RFC §4.1).

- **Ids.** `PACK_ID`: one to three capitals, two to four digits, an optional small letter. The capitals say what a
  record is: G grammar, S a sound to produce, H a sound to recognise, F a phrase block (the four kinds of course item);
  CD a can-do, XL a typical transfer error, CHK a check task; FG a function group, FN a function, NE a vocabulary area,
  NG a general notion, OR spelling, TG a text genre (the lists). A group is `FG<n>` and a cell `FG<n>.<level>`.
  A step of the order inside a half-level is `ST<half><nn>`: the half-level's place in `HALVES`, A1 at 1, and the step's
  number, `ST103` for the third step of A1 and `ST100` for what goes on along every step of it. Code makes it, no file writes it and
  `ids.lock` does not list it: it names a place in this version's order, not a record that keeps its meaning.
- **Halves.** `HALVES` is the scale: every half-level there is, in its order, which is the common framework's and so the same
  for every language. **A pack has the ones it has something to teach at** (`Pack.halves`; of a copy, `halves_of` its parts'
  names): one may start at A0, have no B2+ or end above C2, and "the next half-level" is the next one of that pack. Places in
  `HALVES` compare, and no more than that: they stand in the ids of steps, so a new half-level never moves an old one.
  `LEVELS` are the whole levels a course aims at: a half-level with a plus belongs to its level, and A0, what is learnt
  from nothing, is the first part of A1 (`level_of`). A file and a stored part spell `A1+` as `a1plus`.
- **Fields.** What code reads of a line has a name here; the rest of the line stays in `fields` as text (its source,
  `see`, `split from`, a field this version does not know). `retired` is why a record is no longer taught: it stays in the
  pack and in a copy, since what was stored under its id must stay readable, and no plan is asked to cover it.

**The stored form** (`parts_of`): a pack's records by part, the names of `PACK_PARTS`, each record as a map of its
fields under the names below with the empty ones left out; a list's entry is in `registers` by its register's own line
and in `lists-<half>` by what a half-level says of it. `order-<half>` holds the steps a half-level is taught in, one
record each. These names are stored in every copy
(`coaching_code_pack_copies/{pc-N}/parts/{part}`): they are frozen as every stored name is.

Public interface:
    ID, PACK_ID, HALVES, LEVELS, PACK_PARTS
    half_slug(half), level_of(half), halves_of(names of parts) -> the half-levels they teach, in order
    PackItem, CanDo, CheckTask, L1Error, ListEntry, OrderStep, Layer, Pack
    parts_of(pack) -> {part: records as maps}
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, fields
from typing import Any, Dict, Final, Iterable, List, Mapping, Optional, Tuple

ID: Final[str] = r"[A-Z]{1,3}\d{2,4}[a-z]?"
PACK_ID: Final = re.compile(ID)
HALVES: Final[Tuple[str, ...]] = ("A0", "A1", "A1+", "A2", "A2+", "B1", "B1+", "B2", "B2+", "C1", "C2", "C2+")
LEVELS: Final[Tuple[str, ...]] = ("A1", "A2", "B1", "B2", "C1", "C2")
# A stored part's name, or its shape: a copy holds one document per half-level where the angle brackets say so, so that
# none comes near a document's size limit.
PACK_PARTS: Final[Tuple[str, ...]] = ("grammar-<half>", "sounds", "phrases", "cando-<half>", "errors-<layer>-<half>",
                                      "checks", "lists-<half>", "registers", "order-<half>")
GRAMMAR, SOUND_PRODUCE, SOUND_RECOGNISE, PHRASE = "grammar", "sound_produce", "sound_recognise", "phrase"
_TEACHING: Final[Tuple[str, ...]] = ("grammar", "cando", "order")      # the parts that show a half-level is taught


def half_slug(half: str) -> str:
    """A half-level as a file and a part spell it: `A1+` is `a1plus`."""
    return half.lower().replace("+", "plus")


def level_of(half: str) -> str:
    """The whole level a half-level is part of (module docstring)."""
    return "A1" if half == "A0" else half.rstrip("+")


def halves_of(parts: Iterable[str]) -> Tuple[str, ...]:
    """The half-levels the named parts teach, in order. A list or an error of a half-level is no sign that it is taught."""
    named = {name.rpartition("-")[2] for name in parts if name.partition("-")[0] in _TEACHING}
    return tuple(half for half in HALVES if half_slug(half) in named)


@dataclass(frozen=True)
class PackItem:
    """One course item: `part` is its kind, `half` the half-level whose file places it, `correct_from` the level from
    which a mistake on it is corrected (None when its line names none)."""

    id: str
    part: str
    half: str
    text: str
    correct_from: Optional[str] = None
    check: str = ""
    retired: str = ""
    fields: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class CanDo:
    """One can-do of one skill at one half-level. `prompts` are the kinds of task that show it (`p1`…) with their words;
    `cells` the function cells it counts for, `genres` the texts it is about, `uses` the course items it needs."""

    id: str
    skill: str
    half: str
    text: str
    cells: Tuple[str, ...] = ()
    genres: Tuple[str, ...] = ()
    prompts: Tuple[Tuple[str, str], ...] = ()
    uses: Tuple[str, ...] = ()
    life: str = ""
    source: str = ""
    retired: str = ""
    fields: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class CheckTask:
    """One kind of check task: `kind` is where it is used (`level`, `block` or `both`), `covers` the can-dos it judges
    (none for a task of form alone)."""

    id: str
    kind: str
    text: str
    covers: Tuple[str, ...] = ()
    retired: str = ""
    fields: Mapping[str, str] = field(default_factory=dict)


SHOWS_IN, SPEECH = "shows in", "speech"


@dataclass(frozen=True)
class L1Error:
    """One typical transfer error of a first-language layer. `languages` are those that make it (the layer's own when
    the line names none), `item` the course item it belongs to, `half` that item's half-level, or without an item the
    level its line says it appears at. Its field `SHOWS_IN`, when the line has it, says `SPEECH`: the mistake comes out only
    when the learner reads or speaks aloud (an error whose item is a sound says it by its item)."""

    id: str
    layer: str
    languages: Tuple[str, ...]
    half: str
    text: str
    item: Optional[str] = None
    correct_from: Optional[str] = None
    counts_from: Optional[str] = None
    retired: str = ""
    fields: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ListEntry:
    """One checklist entry: the register's own line (`half` None), or what a half-level's file says of it there."""

    id: str
    text: str
    half: Optional[str] = None


@dataclass(frozen=True)
class OrderStep:
    """One step of the order a half-level is taught in: `items` are the course items and list entries it teaches,
    `can_dos` what it builds toward, `text` its own words up to its reason (which form of an item, in which task)."""

    id: str
    half: str
    text: str
    items: Tuple[str, ...] = ()
    can_dos: Tuple[str, ...] = ()
    reason: str = ""


@dataclass(frozen=True)
class Layer:
    """One first-language layer of the manifest: the languages it serves and its file."""

    name: str
    languages: Tuple[str, ...]
    file: str


@dataclass(frozen=True)
class Pack:
    """A language's pack in the record layout: its folder's code, its version (raised on every change), the names its
    language goes by (case folded), its first-language layers and its records, each tuple in file order."""

    code: str
    version: int
    names: Tuple[str, ...]
    layers: Tuple[Layer, ...]
    items: Tuple[PackItem, ...]
    can_dos: Tuple[CanDo, ...]
    errors: Tuple[L1Error, ...]
    checks: Tuple[CheckTask, ...]
    lists: Tuple[ListEntry, ...]
    order: Tuple[OrderStep, ...] = ()

    @property
    def halves(self) -> Tuple[str, ...]:
        """The half-levels it has something to teach at, in order."""
        taught = {record.half for family in (self.items, self.can_dos, self.order) for record in family}
        return tuple(half for half in HALVES if half in taught)

    @property
    def cells(self) -> Tuple[str, ...]:
        """Every function cell the can-dos count for, in order."""
        return tuple(sorted({cell for can_do in self.can_dos for cell in can_do.cells}))


def _stored(record: Any) -> Dict[str, Any]:
    """A record as a copy keeps it: its fields by name, the empty ones left out, a prompt as `{kind, text}`."""
    out: Dict[str, Any] = {}
    for f in fields(record):
        value = getattr(record, f.name)
        if not value:
            continue
        if f.name == "prompts":
            out[f.name] = [{"kind": kind, "text": text} for kind, text in value]
        else:
            out[f.name] = list(value) if isinstance(value, tuple) else dict(value) if f.name == "fields" else value
    return out


def parts_of(pack: Pack) -> Dict[str, Tuple[Dict[str, Any], ...]]:
    """The pack's records by stored part, each part in file order; a part with no record is not there."""
    parts: Dict[str, List[Dict[str, Any]]] = {}

    def add(part: str, record: Any) -> None:
        parts.setdefault(part, []).append(_stored(record))

    for item in pack.items:
        add({GRAMMAR: f"grammar-{half_slug(item.half)}", PHRASE: "phrases"}.get(item.part, "sounds"), item)
    for can_do in pack.can_dos:
        add(f"cando-{half_slug(can_do.half)}", can_do)
    for error in pack.errors:
        add(f"errors-{error.layer}-{half_slug(error.half)}", error)
    for check in pack.checks:
        add("checks", check)
    for entry in pack.lists:
        add("registers" if entry.half is None else f"lists-{half_slug(entry.half)}", entry)
    for step in pack.order:
        add(f"order-{half_slug(step.half)}", step)
    return {part: tuple(records) for part, records in parts.items()}
