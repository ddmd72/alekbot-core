"""The evidence a step does not end without (`ChecklistItem.held`; COACHING_PLATFORM_RFC §5.3.7 items 5 and 6). Pure.

A belief can be written after one sentence, so an intake held by its beliefs alone ends on its first evening, and the whole
plan rests on that evening. A held item counts what the client did instead. One reading serves the summary's progress
section and the refusal of the write that ends the step, so the two never disagree.

- **What counts** is the item's evidence, managed or not, since the current epoch began: a second intake starts from nothing.
- **Nobody is held for ever.** An item short of its count is closed by its belief, written on a later day than the last thing
  any held item counted, or than the epoch began when nothing was: a value where anything they showed of it is on record
  since the epoch began, `not_shown` with or without. What shows it is wider than what is counted: any evidence whose
  `page_by` field names the belief's key, or that the item counts. One rule for every item and every value. The same evening does not do: a no said late may
  be a yes the next time, and the step would again end in one.
- The belief is looked for in its log, since `not_shown` takes the place of nothing that was found (`merge.py`), and a client
  who showed something and will show no more is then as free to go on as one who showed nothing.

Public interface:
    HeldRead(began, evidence, said)             what the items are counted over; `said`: the log of their beliefs
    HeldStand(item, have, met)                  .words: how it stands, for a line of text
    in_window(env, since) -> bool
    counted(item, descriptor, evidence, since) -> tuple of the evidence that counts for an item
    held_kinds(items, descriptor) -> Tuple[str, ...]        the kinds of evidence it reads
    held_stands(items, descriptor, read) -> Tuple[HeldStand, ...]
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Optional, Tuple

from .anchors import Anchor
from .descriptor import TypeDescriptor
from .evidence_sources import counts
from .extension.steps import ChecklistItem, Held
from .extension.vocabulary import EvidenceKind
from .names import NOT_SHOWN
from .records import EvidenceRecord, ValueRecord


@dataclass(frozen=True)
class HeldRead:
    began: Optional[Anchor] = None              # the epoch's beginning; None: no intake ever began, and nothing counts yet
    evidence: Tuple[EvidenceRecord, ...] = ()
    said: Tuple[ValueRecord, ...] = ()


@dataclass(frozen=True)
class HeldStand:
    item: ChecklistItem
    have: int
    met: bool

    @property
    def words(self) -> str:
        said = f"{self.item.words}, {self.have} of {self.item.count}"
        return f"{said}, and no more is waited for" if self.met and self.have < self.item.count else said


def in_window(env: Any, since: Optional[Anchor]) -> bool:
    return since is None or (env.on, env.at) > (since.on, since.at)


def _keyed(record: EvidenceRecord, kind: EvidenceKind, key: Optional[str], page_by: Optional[str]) -> bool:
    """Whether a record is of the item's key: by the kind's `page_by` field when it declares that field, else by what the
    record is `about`."""
    if key is None:
        return True
    if page_by and any(spec.name == page_by for spec in kind.fields):
        return record.fields.get(page_by) == key
    return key in record.about


def counted(item: ChecklistItem, descriptor: TypeDescriptor, evidence: Iterable[EvidenceRecord],
            since: Optional[Anchor]) -> Tuple[EvidenceRecord, ...]:
    # Registration refuses a checklist's undeclared evidence kind (validation.py), so the kind is declared.
    kind = {k.id: k for k in descriptor.vocabulary.evidence_kinds}[item.name]
    return tuple(e for e in evidence if e.evidence_kind == item.name and in_window(e.envelope, since)
                 and _keyed(e, kind, item.key, descriptor.views.page_by)
                 and counts(kind, e.source.kind, e.source.modality, e.fields))


def held_kinds(items: Iterable[ChecklistItem], descriptor: TypeDescriptor) -> Tuple[str, ...]:
    """The kinds of evidence `held_stands` reads: those counted, and those that can show what a belief is of."""
    counted_ = [item.name for item in items if item.held is not None]
    split = [k.id for k in descriptor.vocabulary.evidence_kinds if any(f.name == descriptor.views.page_by for f in k.fields)]
    return tuple(dict.fromkeys([*counted_, *split])) if counted_ else ()


def _shows(belief: Held, descriptor: TypeDescriptor, read: HeldRead) -> bool:
    """Whether anything on record since the epoch began is of the belief's key."""
    kinds, page_by = {k.id: k for k in descriptor.vocabulary.evidence_kinds}, descriptor.views.page_by
    return belief.key is not None and page_by is not None and any(
        e.fields.get(page_by) == belief.key and in_window(e.envelope, read.began) and e.evidence_kind in kinds
        and counts(kinds[e.evidence_kind], e.source.kind, e.source.modality, e.fields) for e in read.evidence)


def held_stands(items: Iterable[ChecklistItem], descriptor: TypeDescriptor, read: HeldRead) -> Tuple[HeldStand, ...]:
    """How each held item of `items` stands."""
    held = [(item, item.held) for item in items if item.held is not None]
    if read.began is None:
        return tuple(HeldStand(item, 0, False) for item, _ in held)
    found = [counted(item, descriptor, read.evidence, read.began) for item, _ in held]
    last = max([read.began.on, *(e.envelope.on for records in found for e in records)])
    replaced = {v.supersedes for v in read.said if v.supersedes}
    since = [v for v in read.said if v.envelope.on > last and v.envelope.id not in replaced]

    def closed(belief: Held, some: bool) -> bool:
        return any((v.attribute, v.key) == (belief.attribute, belief.key) and (some or v.standing == NOT_SHOWN) for v in since)

    return tuple(HeldStand(item, len(records), len(records) >= item.count or closed(belief, bool(records) or _shows(belief, descriptor, read)))
                 for (item, belief), records in zip(held, found))
