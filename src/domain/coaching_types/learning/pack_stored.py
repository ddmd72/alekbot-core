"""A language's pack as the store keeps it, and back (decisions/coaching_packs_in_firestore.md). Pure.

`stored_of` and `pack_of` are inverse: a pack read from the store equals the one its files parse to, so whatever is built
from it is the same. The records are those a course's copy holds (`pack.parts_of`); beside them stand
- the first-language layers, in `about`;
- `ids`, every record's id in the pack's order. The parts lose that order where a file does not hold its records by
  half-level (the typical errors), and the order shows: a refusal lists the ids closest to a wrong one in it. A list's
  entry is there once, by its register's line; a step of the order is not, its id names a place and not a record.

**`PACK_LAYOUT`** is the number of this shape. Raise it when a pack may hold what the code before the change cannot read:
a field, a part or a half-level it does not know, another shape of an id. Code reads every layout up to its own, for an
older version may still be in force: the records of 1 have the shape of 2, which added half-levels (A0, and those above B2)
and ids of four digits. `test_pack_stored.py` pins the shape to the number.

Public interface:
    PACK_LAYOUT
    stored_of(pack) -> StoredPack
    pack_of(stored) -> Pack       ValueError naming what this code cannot read
"""
from __future__ import annotations

from dataclasses import fields
from typing import Any, Dict, Final, List, Mapping, Tuple

from ...coaching.api import StoredPack
from .pack import CanDo, CheckTask, L1Error, Layer, ListEntry, OrderStep, Pack, PackItem, parts_of

PACK_LAYOUT: Final[int] = 2
LAYERS: Final[str] = "layers"
_KIND: Final[Mapping[str, type]] = {            # by a part's name up to its first dash
    "grammar": PackItem, "sounds": PackItem, "phrases": PackItem, "cando": CanDo, "errors": L1Error,
    "checks": CheckTask, "registers": ListEntry, "lists": ListEntry, "order": OrderStep}
_MAY_BE_EMPTY: Final[Tuple[str, ...]] = ("text", "kind")      # fields a record must have, left out when their text is empty


def stored_of(pack: Pack) -> StoredPack:
    ids = [record.id for family in (pack.items, pack.can_dos, pack.errors, pack.checks) for record in family]
    ids += [entry.id for entry in pack.lists if entry.half is None]
    layers = [{"name": layer.name, "languages": list(layer.languages), "file": layer.file} for layer in pack.layers]
    return StoredPack(code=pack.code, version=pack.version, names=pack.names, layout=PACK_LAYOUT,
                      about={LAYERS: layers}, ids=tuple(ids), parts=parts_of(pack))


def _record(kind: type, stored: Mapping[str, Any], where: str) -> Any:
    """The record of a stored map: a list is a tuple again, and a field left out is empty (`pack._stored`)."""
    known = {f.name: f for f in fields(kind)}
    unknown = sorted(set(stored) - set(known))
    if unknown:
        raise ValueError(f"{where}: a record holds {unknown[0]!r}, which this version does not know")
    values: Dict[str, Any] = {name: "" for name in _MAY_BE_EMPTY if name in known}
    for name, value in stored.items():
        if name == "prompts":
            value = tuple((prompt["kind"], prompt["text"]) for prompt in value)
        values[name] = tuple(value) if isinstance(value, list) else value
    return kind(**values)


def pack_of(stored: StoredPack) -> Pack:
    where = f"{stored.code}, version {stored.version}"
    if stored.layout > PACK_LAYOUT:
        raise ValueError(f"{where}: stored in layout {stored.layout}, this code reads up to {PACK_LAYOUT}")
    try:
        return _pack(stored, where)
    except (KeyError, TypeError) as e:
        raise ValueError(f"{where}: not the shape of layout {stored.layout}: {e!r}") from e


def _pack(stored: StoredPack, where: str) -> Pack:
    read: Dict[type, List[Any]] = {kind: [] for kind in _KIND.values()}
    for part, records in stored.parts.items():
        kind = _KIND[part.partition("-")[0]]
        read[kind] += [_record(kind, record, f"{where}, {part}") for record in records]
    place = {id_: n for n, id_ in enumerate(stored.ids)}
    one_each = [record.id for kind in (PackItem, CanDo, L1Error, CheckTask) for record in read[kind]]
    one_each += [entry.id for entry in read[ListEntry] if entry.half is None]
    if sorted(one_each) != sorted(stored.ids):
        odd = sorted(set(one_each) ^ set(stored.ids)) or ["one twice"]
        raise ValueError(f"{where}: its ids and its records differ: {', '.join(odd)}")

    def in_place(kind: type) -> Tuple[Any, ...]:
        return tuple(sorted(read[kind], key=lambda record: place[record.id]))

    layers = tuple(Layer(layer["name"], tuple(layer["languages"]), layer["file"]) for layer in stored.about[LAYERS])
    return Pack(code=stored.code, version=stored.version, names=stored.names, layers=layers, items=in_place(PackItem),
                can_dos=in_place(CanDo), errors=in_place(L1Error), checks=in_place(CheckTask),
                lists=tuple(read[ListEntry]), order=tuple(read[OrderStep]))
