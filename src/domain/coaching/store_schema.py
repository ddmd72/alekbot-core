"""What the store needs to know of the vocabularies to keep typed fields typed (COACHING_PLATFORM_RFC §5.2.3,
§5.2.8; the P10 note of §13: the adapter encodes the field kinds `date`, `time` and `integer` explicitly and decodes
them back). Pure: stdlib and domain.

Firestore has no calendar-day or time-of-day type, so the store encodes a typed field by its declared kind and decodes
it by the same kind: the kind comes from the field's owner, an attribute (or one of its parts), an evidence kind, a
box's record fields, or a package's plan line fields. A type's names carry its package id, so an attribute, an
evidence kind and a box are named once across all registered types and need no package to be found; a plan's line
fields are the package's (the programme root names it). The kernel's own vocabulary is always in.

A name the schema does not know is a name this version cannot read: the store skips the record (or keeps the entry
raw in a projection document) and counts it, never guesses (§5.2.8).

Public interface:
    StoreSchema.of(descriptors) -> StoreSchema
    schema.attribute(key), schema.value_fields(attribute, key), schema.evidence_fields(kind),
    schema.record_fields(box), schema.line_fields(package)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, Mapping, Optional, Tuple

from .descriptor import TypeDescriptor
from .extension.vocabulary import Attribute, EvidenceKind, FieldSpec, KeyKind
from .kernel_vocabulary import KERNEL_VOCABULARY


@dataclass(frozen=True)
class StoreSchema:
    attributes: Mapping[str, Attribute] = field(default_factory=dict)
    evidence_kinds: Mapping[str, EvidenceKind] = field(default_factory=dict)
    box_fields: Mapping[str, Tuple[FieldSpec, ...]] = field(default_factory=dict)
    plan_line_fields: Mapping[str, Tuple[FieldSpec, ...]] = field(default_factory=dict)

    @classmethod
    def of(cls, descriptors: Iterable[TypeDescriptor] = ()) -> "StoreSchema":
        """The kernel's vocabulary and every registered type's (their names never collide: startup validation)."""
        attributes: Dict[str, Attribute] = {a.key: a for a in KERNEL_VOCABULARY.attributes}
        kinds: Dict[str, EvidenceKind] = {e.id: e for e in KERNEL_VOCABULARY.evidence_kinds}
        boxes: Dict[str, Tuple[FieldSpec, ...]] = {}
        lines: Dict[str, Tuple[FieldSpec, ...]] = {}
        for descriptor in descriptors:
            attributes.update({a.key: a for a in descriptor.vocabulary.attributes})
            kinds.update({e.id: e for e in descriptor.vocabulary.evidence_kinds})
            boxes.update({b.id: b.record_fields for b in descriptor.boxes})
            lines[descriptor.package] = descriptor.vocabulary.plan_fields.line_fields
        return cls(attributes=attributes, evidence_kinds=kinds, box_fields=boxes, plan_line_fields=lines)

    def attribute(self, key: str) -> Optional[Attribute]:
        return self.attributes.get(key)

    def value_fields(self, attribute: str, key: Optional[str] = None) -> Optional[Tuple[FieldSpec, ...]]:
        """The typed fields of a value of `attribute` (of its part `key` for a parts attribute); None for an attribute
        this version does not know."""
        found = self.attributes.get(attribute)
        if found is None:
            return None
        return found.fields_for(key if found.key_kind is KeyKind.PARTS else None)

    def evidence_fields(self, kind: str) -> Optional[Tuple[FieldSpec, ...]]:
        found = self.evidence_kinds.get(kind)
        return found.fields if found is not None else None

    def record_fields(self, box: str) -> Optional[Tuple[FieldSpec, ...]]:
        """A box's record fields ("what was done", a close's and an amendment's); None for an unknown box."""
        return self.box_fields.get(box)

    def line_fields(self, package: str) -> Tuple[FieldSpec, ...]:
        """A package's plan line fields; none for the kernel's own outline or a package that declares none."""
        return self.plan_line_fields.get(package, ())
