"""The sharded projection: what is in force, and its anchors (COACHING_PLATFORM_RFC §5.2.5, §5.2.6, §5.2.8). Pure.

The projection is a cache of the log, one document per attribute and, for an attribute the vocabulary declares
`keyed: open`, one per key (`coaching_current/{attribute}/keys/{key}`). Every document holds the values in force and
the attribute's anchors (`anchors.py`); a write's transaction reads and rewrites only the documents it touches. The
store folds every value record it appends into its document here, so the projection always equals the fold of the
log (`rebuild_projection`, the script's and the store kit's check).

What is in force (kernel concept §4.2, §4.3):
- one value per key (no key for a single attribute, a part, an entry id, or the keyed attribute's key);
- a record that `supersedes` another takes its place;
- otherwise a new record replaces the value of its key when it is not older (`on`, then `at`: a record written late
  but dated earlier, such as a call review carrying the call's day, stays in the log only), under the attribute's merge
  rule: M1 and M2 always, M3 only when `m3_replaces` says so (a write kept but not applied stays in the log, never in
  force);
- a list attribute keeps its open entries and its `CLOSED_KEPT` most recent closed ones (`ended`, `taken`); every
  entry stays in the log for ever.

Anchors are updated for every value record written, in force or not: an anchor is the latest record a step wrote for
that attribute and key, which is what a due's end reads (§5.2.5). The record-kind exits (the plan record, a sitting's
close, `EXIT_WRITES`) have anchors of their own, written by the store beside the record (`with_exit`): a plan record
anchors its `on` and `at`, a sitting its client day and its `closed_at`. A note is no exit, but its newest one per
step is anchored the same way (`_last_note`): a note-only call is a coaching call the step at work follows.

Unknown content is kept (§5.2.8): a projection document carries `kept`, the stored keys and entries this version
cannot read, which the store writes back unchanged on every read-modify-write.

**Evidence** is superseded too (§5.2.7): a record is in force while no other names it in `supersedes` and it is not
`withdrawn` itself. A correction stands on the day of what it corrects, so the records of a day, or from a day on, hold
every link of a chain and `in_force` needs no other read. Two corrections of one record both stand (a split); the write
path lets the first one through only (`write_ops.py`).

This module holds the frozen shapes and the fold of one concept, the projection, waiving the one-public-class rule
(RFC §4.1).

Public interface:
    CLOSED_KEPT                                         closed list entries kept in a document (50)
    DocName(attribute, key)                             one projection document; `.path` is the `Facts.anchors` key
    ProjectionDoc(name, values, anchors, kept)          one document's content
    doc_name(attribute, record) -> DocName              the document a value record lands in
    fold_value(doc, record, attribute) -> ProjectionDoc
    with_exit(anchors, step, anchor) -> Anchors         a record-kind exit's anchor (the plan, a sitting's close)
    exit_of(record) -> Optional[Anchor]                 the anchor a plan record, a note or a closed sitting gives
    written_order(record) -> tuple                      by client day, instant and id: a correction after what it corrects
    in_force(evidence) -> tuple                         without what a later record supersedes, and what is withdrawn
    with_evidence(latest, record) -> dict               the newest evidence per kind (`_latest_evidence`)
    rebuild_projection(values, attribute_of, plans, sittings, evidence, notes) -> Rebuilt
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Tuple, Union

from .anchors import Anchor, Anchors, with_record
from .extension.vocabulary import Attribute, KeyKind
from .merge import Standing, m3_replaces
from .names import EntryStatus, RecordKind, SittingStatus
from .records import EvidenceRecord, NoteRecord, PlanRecord, SittingRecord, ValueRecord

CLOSED_KEPT = 50
KEYS_SEPARATOR = "/"            # `Facts.anchors` names a keyed document `<attribute>/<key>` (the stored path's shape)
_CLOSED = frozenset({EntryStatus.ENDED.value, EntryStatus.TAKEN.value})


@dataclass(frozen=True)
class DocName:
    """One projection document: an attribute's, or (`keyed: open`) one key's of it."""

    attribute: str
    key: Optional[str] = None

    @property
    def path(self) -> str:
        return self.attribute if self.key is None else f"{self.attribute}{KEYS_SEPARATOR}{self.key}"


@dataclass(frozen=True)
class ProjectionDoc:
    name: DocName
    values: Tuple[ValueRecord, ...] = ()
    anchors: Anchors = Anchors()
    kept: Mapping[str, Any] = field(default_factory=dict)   # stored keys and entries this version cannot read

    def value(self, key: Optional[str] = None) -> Optional[ValueRecord]:
        return next((v for v in self.values if v.key == key), None)


def doc_name(attribute: Attribute, record: ValueRecord) -> DocName:
    """The document `record` lands in: the attribute's, or its key's for a `keyed: open` attribute."""
    if attribute.key_kind is KeyKind.KEYED_OPEN:
        if not record.key:
            raise ValueError(f"a value of the keyed attribute {attribute.key!r} names its key")
        return DocName(attribute.key, record.key)
    return DocName(attribute.key)


def _order(record: ValueRecord) -> Tuple[Any, ...]:
    return record.envelope.on, record.envelope.at


def _standing(record: ValueRecord) -> Standing:
    return Standing(record.standing, record.epoch, record.envelope.by)


def fold_value(doc: ProjectionDoc, record: ValueRecord, attribute: Attribute) -> ProjectionDoc:
    """`doc` after `record` is written (module docstring)."""
    if record.attribute != attribute.key or doc_name(attribute, record) != doc.name:
        raise ValueError(f"{record.envelope.id} of {record.attribute!r} does not land in {doc.name.path!r}")
    anchors = with_record(doc.anchors, record, attribute.anchor_values)
    values: List[ValueRecord] = list(doc.values)
    replaced = next((v for v in values if record.supersedes and v.envelope.id == record.supersedes), None)
    current = next((v for v in values if v.key == record.key), None)
    if replaced is not None:
        values = [v for v in values if v is not replaced and v.key != record.key] + [record]
    elif current is None or (_order(record) >= _order(current)
                             and m3_replaces(attribute, _standing(current), _standing(record))):
        values = [v for v in values if v.key != record.key] + [record]
    if attribute.key_kind is KeyKind.LIST:
        open_now = [v for v in values if v.status not in _CLOSED]
        closed = sorted((v for v in values if v.status in _CLOSED), key=_order, reverse=True)[:CLOSED_KEPT]
        values = open_now + closed
    values.sort(key=lambda v: (v.key or "", _order(v)))
    return replace(doc, values=tuple(values), anchors=anchors)


def with_exit(anchors: Anchors, step: str, anchor: Anchor) -> Anchors:
    """`anchors` with `anchor` as `step`'s, when it is the later one (same-day order is `at`)."""
    old = anchors.by_step.get(step)
    if old is not None and (old.on, old.at) > (anchor.on, anchor.at):
        return anchors
    return Anchors(by_step={**anchors.by_step, step: anchor}, by_value=anchors.by_value)


def exit_of(record: Union[PlanRecord, SittingRecord, NoteRecord]) -> Optional[Anchor]:
    """The anchor a record-kind document gives the step that wrote it: a plan record's or a note's own `on` and `at`
    (a note is no exit: its anchor marks a coaching call, which the step at work follows); a sitting's client day and
    its `closed_at`, once it is closed (an open sitting is no exit)."""
    env = record.envelope
    if isinstance(record, (PlanRecord, NoteRecord)):
        return Anchor(env.id, env.on, env.at)
    if record.status is SittingStatus.CLOSED and record.closed_at is not None:
        return Anchor(env.id, env.on, record.closed_at)
    return None


EXIT_KINDS: Tuple[RecordKind, ...] = (RecordKind.PLAN, RecordKind.SITTING)   # the kinds `EXIT_WRITES` names


def written_order(record: EvidenceRecord) -> Tuple[Any, ...]:
    """Day, instant, then the id's number: a correction keeps the day and instant of what it corrects."""
    number = record.envelope.id.rpartition("-")[2]
    return record.envelope.on, record.envelope.at, int(number) if number.isdigit() else 0


def in_force(evidence: Iterable[EvidenceRecord]) -> Tuple[EvidenceRecord, ...]:
    """The records of `evidence` that count (module docstring), in the order given."""
    held = tuple(evidence)
    superseded = {e.supersedes for e in held if e.supersedes}
    return tuple(e for e in held if not e.withdrawn and e.envelope.id not in superseded)


def with_evidence(latest: Mapping[str, EvidenceRecord], record: EvidenceRecord) -> Dict[str, EvidenceRecord]:
    """The newest evidence per kind after `record` is written (`_latest_evidence`, F9)."""
    out = dict(latest)
    old = out.get(record.evidence_kind)
    if old is None or (old.envelope.on, old.envelope.at) <= (record.envelope.on, record.envelope.at):
        out[record.evidence_kind] = record
    return out


@dataclass(frozen=True)
class Rebuilt:
    """The projection rebuilt from the log: the documents, the record-kind exits' anchors, the newest evidence per
    kind, and how many value records name an attribute this version does not know (skipped, §5.2.8)."""

    docs: Mapping[DocName, ProjectionDoc]
    exits: Mapping[str, Anchors]
    latest_evidence: Mapping[str, EvidenceRecord]
    skipped: int = 0


def rebuild_projection(values: Iterable[ValueRecord], attribute_of: Callable[[str], Optional[Attribute]],
                       plans: Iterable[PlanRecord] = (), sittings: Iterable[SittingRecord] = (),
                       evidence: Iterable[EvidenceRecord] = (), notes: Iterable[NoteRecord] = ()) -> Rebuilt:
    """The fold of the log in written order (`on`, then `at`): what `rebuild_projection(programme)` writes, and what
    the projection the store kept must equal."""
    docs: Dict[DocName, ProjectionDoc] = {}
    skipped = 0
    for record in sorted(values, key=_order):
        attribute = attribute_of(record.attribute)
        if attribute is None:
            skipped += 1
            continue
        name = doc_name(attribute, record)
        docs[name] = fold_value(docs.get(name, ProjectionDoc(name)), record, attribute)
    exits: Dict[str, Anchors] = {}
    kinds: Tuple[Tuple[RecordKind, Iterable[Union[PlanRecord, SittingRecord, NoteRecord]]], ...] = (
        (RecordKind.PLAN, plans), (RecordKind.SITTING, sittings), (RecordKind.NOTE, notes))
    for kind, records in kinds:
        for exit_record in records:
            anchor = exit_of(exit_record)
            if anchor is not None:
                exits[kind.value] = with_exit(exits.get(kind.value, Anchors()), exit_record.envelope.by, anchor)
    latest: Dict[str, EvidenceRecord] = {}
    for item in sorted(in_force(evidence), key=written_order):
        latest = with_evidence(latest, item)
    return Rebuilt(docs=docs, exits=exits, latest_evidence=latest, skipped=skipped)
