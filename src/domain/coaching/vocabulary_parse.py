"""A type's vocabulary from its data (COACHING_PLATFORM_RFC §5.5.1: "data (`coaching/vocabulary.yaml`) joined with pure
parsers"; §5.5.2). Pure: the caller reads the file (`yaml.safe_load`) and hands the mapping in, so the kernel's domain
imports no YAML library.

The mapping mirrors the shapes of `extension/vocabulary.py`, key for key: `attributes`, `evidence_kinds`,
`plan_fields`, `frame_values`, `setting_values`, `sources`, `origins`, `break_kinds`, `type_facts`. A field is
`{name, kind, values}` (`kind` defaults to text; a number may add `minimum` and `maximum`, a text `maximum` and `parted`); an
enumeration is written by its value (`layer: belief`, `key_kind: keyed_open`, `merge: standing`, `practice: none`); a
pair (`anchor_values`) is a two-item list; a standing scheme is `{levels, epoch_steps, override_steps}`; `part_fields`
maps a part to its fields; the plan's `line_needs` maps a line field to the fields it needs beside it; an evidence kind's `sources_by` is `{field: <name>, <value>: [sources], ...}`. An unknown key, a missing required key or a value no enumeration holds raises `ValueError`
naming where, so a type's data fails at startup.

Public interface:
    parse_vocabulary(data) -> Vocabulary
"""
from __future__ import annotations

from dataclasses import MISSING, fields
from enum import Enum
from typing import Any, Callable, Dict, Mapping, Tuple, Type, TypeVar

from .extension.vocabulary import (Attribute, BreakKind, EvidenceKind, FieldKind, FieldSpec, KeyKind, Layer, MergeRule,
                                   Origin, PlanFields, SourcesBy, StandingScheme, TypeFact, TypeFactKind, Vocabulary)
from .names import Practice

T = TypeVar("T")
E = TypeVar("E", bound=Enum)


def _mapping(value: Any, where: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{where}: a mapping, got {value!r}")
    return value


def _list(value: Any, where: str) -> Tuple[Any, ...]:
    if value is None:
        return ()
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"{where}: a list, got {value!r}")
    return tuple(value)


def _strings(value: Any, where: str) -> Tuple[str, ...]:
    items = _list(value, where)
    if not all(isinstance(item, str) for item in items):
        raise ValueError(f"{where}: a list of names, got {value!r}")
    return items


def _enum(kind: Type[E]) -> Callable[[Any, str], E]:
    def parse(value: Any, where: str) -> E:
        try:
            return kind(value)
        except ValueError:
            raise ValueError(f"{where}: {value!r} is none of {', '.join(m.value for m in kind)}") from None
    return parse


def _build(cls: Type[T], data: Any, where: str, parsers: Mapping[str, Callable[[Any, str], Any]]) -> T:
    given = _mapping(data, where)
    known = {f.name: f for f in fields(cls)}   # type: ignore[arg-type]
    unknown = sorted(set(given) - set(known))
    if unknown:
        raise ValueError(f"{where}: unknown key {unknown[0]!r}")
    values: Dict[str, Any] = {}
    for name, spec in known.items():
        if name not in given:
            if spec.default is MISSING and spec.default_factory is MISSING:
                raise ValueError(f"{where}: missing {name!r}")
            continue
        parse = parsers.get(name)
        values[name] = parse(given[name], f"{where}.{name}") if parse else given[name]
    return cls(**values)


def _number(value: Any, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{where}: a number, got {value!r}")
    return value


def _field(data: Any, where: str) -> FieldSpec:
    return _build(FieldSpec, data, where, {"kind": _enum(FieldKind), "values": _strings, "minimum": _number,
                                           "maximum": _number})


def _fields(data: Any, where: str) -> Tuple[FieldSpec, ...]:
    return tuple(_field(item, f"{where}[{i}]") for i, item in enumerate(_list(data, where)))


def _pairs(data: Any, where: str) -> Tuple[Tuple[str, str], ...]:
    pairs = []
    for i, item in enumerate(_list(data, where)):
        pair = _strings(item, f"{where}[{i}]")
        if len(pair) != 2:
            raise ValueError(f"{where}[{i}]: a field and a value, got {item!r}")
        pairs.append((pair[0], pair[1]))
    return tuple(pairs)


def _standing(data: Any, where: str) -> StandingScheme:
    return _build(StandingScheme, data, where, {"levels": _strings, "epoch_steps": _strings,
                                                "override_steps": _strings})


def _part_fields(data: Any, where: str) -> Tuple[Tuple[str, Tuple[FieldSpec, ...]], ...]:
    return tuple((str(part), _fields(specs, f"{where}.{part}")) for part, specs in _mapping(data, where).items())


def _attribute(data: Any, where: str) -> Attribute:
    return _build(Attribute, data, where, {
        "layer": _enum(Layer), "key_kind": _enum(KeyKind), "parts": _strings, "fields": _fields,
        "merge": _enum(MergeRule), "anchor_values": _pairs, "standing": _standing, "concluders": _strings,
        "part_fields": _part_fields})


def _sources_by(data: Any, where: str) -> SourcesBy:
    given = _mapping(data, where)
    name = given.get("field")
    if not isinstance(name, str):
        raise ValueError(f"{where}: missing 'field'")
    return SourcesBy(name, tuple((str(value), _strings(sources, f"{where}.{value}"))
                                 for value, sources in given.items() if value != "field"))


def _evidence_kind(data: Any, where: str) -> EvidenceKind:
    return _build(EvidenceKind, data, where, {"fields": _fields, "sources": _strings, "modalities": _strings,
                                               "sources_by": _sources_by})


def _line_needs(data: Any, where: str) -> Tuple[Tuple[str, Tuple[str, ...]], ...]:
    return tuple((str(name), _strings(needed, f"{where}.{name}")) for name, needed in _mapping(data, where).items())


def _plan_fields(data: Any, where: str) -> PlanFields:
    return _build(PlanFields, data, where, {"unit_kinds": _strings, "line_fields": _fields,
                                             "line_needs": _line_needs, "line_at_hand": _strings,
                                             "kept": _strings})


def _origin(data: Any, where: str) -> Origin:
    return _build(Origin, data, where, {})


def _break_kind(data: Any, where: str) -> BreakKind:
    return _build(BreakKind, data, where, {"practice": _enum(Practice)})


def _type_fact(data: Any, where: str) -> TypeFact:
    return _build(TypeFact, data, where, {"kind": _enum(TypeFactKind)})


def _each(parse: Callable[[Any, str], T]) -> Callable[[Any, str], Tuple[T, ...]]:
    def parse_all(data: Any, where: str) -> Tuple[T, ...]:
        return tuple(parse(item, f"{where}[{i}]") for i, item in enumerate(_list(data, where)))
    return parse_all


def parse_vocabulary(data: Mapping[str, Any]) -> Vocabulary:
    """The `Vocabulary` a type's `coaching/vocabulary.yaml` declares (module docstring)."""
    return _build(Vocabulary, data, "vocabulary", {
        "attributes": _each(_attribute), "evidence_kinds": _each(_evidence_kind), "plan_fields": _plan_fields,
        "frame_values": _strings, "setting_values": _strings, "sources": _strings, "origins": _each(_origin),
        "break_kinds": _each(_break_kind), "type_facts": _each(_type_fact)})
