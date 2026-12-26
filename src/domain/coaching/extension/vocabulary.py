"""Extension point 1, `vocabulary`: what a type stores (COACHING_PLATFORM_RFC §5.5.2; kernel concept §8.1). Pure.

Attributes with their stored key, layer, key kind, parts, typed fields, merge rule, anchor values, standing scheme,
concluders, `no_replan`, page and source; evidence kinds with their typed fields and the sources and modalities they
allow (`evidence_sources.py` holds the rule); the plan's fields; the frame and setting values; the sources and origins the type adds (an origin may override
its box's `activity` and `presence`); break kinds of its own; and the type facts its fact provider may return. The
kernel declares its own attributes with the same shapes (`kernel_vocabulary.py`).

Merge rules (kernel concept §4.2): M1 `replace` (the old value stays readable, I3), M2 `accumulate` (a list, each entry
keyed), M3 `standing` (within an epoch a value is replaced only by one of equal or stronger standing).

This module holds the frozen shapes of one extension point, waiving the one-public-class rule (RFC §4.1).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from enum import Enum
from typing import Any, Mapping, Optional, Tuple

from ..names import Practice


class FieldKind(str, Enum):
    TEXT = "text"
    ENUM = "enum"
    NUMBER = "number"
    INTEGER = "integer"
    DATE = "date"        # a calendar day, never an instant
    TIME = "time"        # a time of day
    FLAG = "flag"
    IDS = "ids"


# Where a field's values come from when they are not a fixed list: a set the registry holds, which the write tool checks
# (P11) since `field_problems` has no registry. Beside these, a type may name sets of its own (`TypeDescriptor.value_sets`).
FROM_STEPS, FROM_FRAMES, FROM_SETTINGS = "steps", "frame_values", "setting_values"
FROM_UNIT_KINDS, FROM_BREAK_KINDS = "unit_kinds", "break_kinds"


@dataclass(frozen=True)
class FieldSpec:
    """One typed field: its stored name, its kind and, for an enumeration (or a list of ids drawn from one), its fixed
    values, or `values_from`, the registered set its values come from; for a number, the least and the greatest value it
    takes (`minimum`, `maximum`; both ends included); for a text, `maximum` is its greatest length in characters, and `parted`
    the mark between its parts when it is a list written in one text: such a text is cut between two parts."""

    name: str
    kind: FieldKind = FieldKind.TEXT
    values: Tuple[str, ...] = ()
    values_from: str = ""
    minimum: Optional[float] = None
    maximum: Optional[float] = None
    parted: str = ""


TEXT_FIELD = FieldSpec("text")   # a text attribute has one field `text` (§5.2.3)
VALUE_FIELD = "value"             # a one-enumeration attribute's one field (the tool's `value`, §5.3.1)


def _within(value: float, spec: FieldSpec) -> bool:
    return ((spec.minimum is None or value >= spec.minimum) and (spec.maximum is None or value <= spec.maximum))


def _taken(spec: FieldSpec) -> str:
    """What the field takes beyond its kind, in words: its values, or its bounds."""
    bounds = [f"{word} {bound:g}" for word, bound in (("from", spec.minimum), ("to", spec.maximum))
              if bound is not None]
    unit = " characters" if bounds and spec.kind is FieldKind.TEXT else ""
    return (f" of {', '.join(spec.values)}" if spec.values else "") + "".join(f" {bound}" for bound in bounds) + unit


def _of_kind(value: Any, spec: FieldSpec) -> bool:
    if spec.kind is FieldKind.TEXT:
        return isinstance(value, str) and (spec.maximum is None or len(value) <= spec.maximum)
    if spec.kind is FieldKind.ENUM:
        return isinstance(value, str) and (not spec.values or value in spec.values)
    if spec.kind is FieldKind.NUMBER:
        return isinstance(value, (int, float)) and not isinstance(value, bool) and _within(value, spec)
    if spec.kind is FieldKind.INTEGER:
        return isinstance(value, int) and not isinstance(value, bool) and _within(value, spec)
    if spec.kind is FieldKind.DATE:
        return isinstance(value, date) and not isinstance(value, datetime)
    if spec.kind is FieldKind.TIME:
        return isinstance(value, time)
    if spec.kind is FieldKind.FLAG:
        return isinstance(value, bool)
    return (isinstance(value, (tuple, list)) and all(isinstance(v, str) for v in value)
            and (not spec.values or set(value) <= set(spec.values)))


def field_problems(specs: Tuple[FieldSpec, ...], values: Mapping[str, Any]) -> Tuple[str, ...]:
    """What is wrong with `values` against the declared fields: an undeclared name, or a value not of its field's kind
    (an enumeration with declared values takes only those, bounds hold a number or a text's length). A field left out is not a problem; `None` clears one."""
    by_name = {spec.name: spec for spec in specs}
    problems = []
    for name, value in values.items():
        spec = by_name.get(name)
        if spec is None:
            problems.append(f"field '{name}' is not declared")
        elif value is not None and not _of_kind(value, spec):
            problems.append(f"field '{name}' takes {spec.kind.value}{_taken(spec)}, got {value!r}")
    return tuple(problems)


class Layer(str, Enum):
    DOMAIN = "domain"
    BELIEF = "belief"
    GIVEN = "given"
    PROCESS = "process"


class KeyKind(str, Enum):
    SINGLE = "single"
    PARTS = "parts"
    LIST = "list"
    KEYED_OPEN = "keyed_open"   # `keyed: open`: one projection document per key (§5.2.6)


class MergeRule(str, Enum):
    REPLACE = "replace"         # M1
    ACCUMULATE = "accumulate"   # M2
    STANDING = "standing"       # M3


@dataclass(frozen=True)
class StandingScheme:
    """A belief's ordered standings, weakest first, between the kernel's two ends (`provisional` below them,
    `not_shown` apart); the steps that open an epoch, and those whose conclusion replaces whatever the standing."""

    levels: Tuple[str, ...]
    epoch_steps: Tuple[str, ...] = ()
    override_steps: Tuple[str, ...] = ()


@dataclass(frozen=True)
class Attribute:
    key: str
    layer: Layer
    key_kind: KeyKind = KeyKind.SINGLE
    parts: Tuple[str, ...] = ()
    fields: Tuple[FieldSpec, ...] = (TEXT_FIELD,)
    merge: MergeRule = MergeRule.REPLACE
    anchor_values: Tuple[Tuple[str, str], ...] = ()   # (field, value): the latest record holding that value is kept
    standing: Optional[StandingScheme] = None
    concluders: Tuple[str, ...] = ()
    no_replan: bool = False
    page: str = ""
    source: str = "store"                              # the store, or a named type ledger
    id_prefix: str = ""                                # a list attribute's entry ids
    part_fields: Tuple[Tuple[str, Tuple[FieldSpec, ...]], ...] = ()   # a part's own fields, else `fields`
    due_field: str = ""                                # keyed_open: the date a value is due again, kept for a query
    due_unless: str = ""                               # keyed_open: the flag that takes a value out of what falls due

    def fields_for(self, part: Optional[str] = None) -> Tuple[FieldSpec, ...]:
        """The typed fields of a value of this attribute, or of one of its parts."""
        return dict(self.part_fields).get(part, self.fields) if part is not None else self.fields


@dataclass(frozen=True)
class SourcesBy:
    """One enumerated field of an evidence kind and, for the values that need it, the sources a record holding that
    value may come from; the kind's own `sources` hold for its other values."""

    field: str
    sources: Tuple[Tuple[str, Tuple[str, ...]], ...]


@dataclass(frozen=True)
class EvidenceKind:
    """`by_code`: code alone writes it; the coach's tool declares none of its fields and refuses it."""

    id: str
    fields: Tuple[FieldSpec, ...]
    sources: Tuple[str, ...]
    modalities: Tuple[str, ...] = ()                   # of a turn's words; empty: any
    sources_by: Optional[SourcesBy] = None
    by_code: bool = False


@dataclass(frozen=True)
class PlanFields:
    """`line_needs`: a line field, and the others a line that has it is to have too. A plan is saved without them, and its
    answer names them. `line_at_hand`: the fields the summary shows of the line at hand alone, not of the one that comes
    after the day's sitting. `kept`: the fields lines were once written with and no line gets now. They stay declared, since
    stored lines hold them and a line taken over from an older version brings them along; the tool does not offer them, and
    one sent is left out with a word."""

    unit_kinds: Tuple[str, ...] = ()
    size_unit: str = ""
    line_fields: Tuple[FieldSpec, ...] = ()
    line_needs: Tuple[Tuple[str, Tuple[str, ...]], ...] = ()
    line_at_hand: Tuple[str, ...] = ()
    kept: Tuple[str, ...] = ()


@dataclass(frozen=True)
class Origin:
    """An origin a type registers; `None` takes its box's flag."""

    id: str
    activity: Optional[bool] = None
    presence: Optional[bool] = None


@dataclass(frozen=True)
class BreakKind:
    """A registered kind of pause (§5.4.5): its default practice and whether the client's word may change it, PP-9's
    note after 30 days (`open_note`), and the text id of its one reply when a span opens."""

    id: str
    practice: Practice
    practice_may_change: bool
    open_note: bool
    reply: Optional[str] = None


class TypeFactKind(str, Enum):
    FLAG = "flag"
    NUMBER = "number"
    DATE = "date"
    IDS = "ids"


@dataclass(frozen=True)
class TypeFact:
    name: str
    kind: TypeFactKind


@dataclass(frozen=True)
class Vocabulary:
    attributes: Tuple[Attribute, ...] = ()
    evidence_kinds: Tuple[EvidenceKind, ...] = ()
    plan_fields: PlanFields = PlanFields()
    frame_values: Tuple[str, ...] = ()
    setting_values: Tuple[str, ...] = ()
    sources: Tuple[str, ...] = ()
    origins: Tuple[Origin, ...] = ()
    break_kinds: Tuple[BreakKind, ...] = ()
    type_facts: Tuple[TypeFact, ...] = ()

    def attribute(self, key: str) -> Optional[Attribute]:
        return next((a for a in self.attributes if a.key == key), None)

    def evidence_kind(self, kind: str) -> Optional[EvidenceKind]:
        return next((e for e in self.evidence_kinds if e.id == kind), None)
