"""What the evidence that holds a step is counted over (`domain/coaching/held_evidence.py`): read alike for the summary of a
run and before the write that would end the step.

Public interface:
    latest_epoch(store, user_id, slug, since) -> Optional[EpochRecord]
    read_held(store, user_id, slug, items, descriptor, epoch, evidence=None) -> HeldRead
        `items`: a step's checklist; `evidence`: what a caller has read already, from the epoch's day on or earlier
        (`held_evidence.held_kinds`)
"""
from datetime import date
from typing import List, Optional, Sequence, Tuple

from ...domain.coaching.anchors import Anchor
from ...domain.coaching.descriptor import TypeDescriptor
from ...domain.coaching.extension.steps import ChecklistItem
from ...domain.coaching.held_evidence import HeldRead, held_kinds
from ...domain.coaching.names import RecordKind
from ...domain.coaching.records import EpochRecord, EvidenceRecord, ValueRecord
from ...ports.coaching_store_port import CoachingStorePort


async def latest_epoch(store: CoachingStorePort, user_id: str, slug: str, since: date) -> Optional[EpochRecord]:
    epochs = [r for r in (await store.records_on(user_id, slug, RecordKind.EPOCH, since)).records
              if isinstance(r, EpochRecord)]
    return max(epochs, key=lambda r: (r.envelope.on, r.envelope.at), default=None)


async def read_held(store: CoachingStorePort, user_id: str, slug: str, items: Sequence[ChecklistItem],
                    descriptor: TypeDescriptor, epoch: Optional[EpochRecord], evidence: Optional[Tuple[EvidenceRecord, ...]] = None) -> HeldRead:
    held = [i.held for i in items if i.held is not None]
    if not held or epoch is None:
        return HeldRead()
    began = epoch.envelope
    if evidence is None:
        evidence = (await store.evidence_since(user_id, slug, began.on, held_kinds(items, descriptor))).records
    said: List[ValueRecord] = []
    for attribute in dict.fromkeys(belief.attribute for belief in held):
        said.extend((await store.history(user_id, slug, attribute, since=began.on)).records)
    return HeldRead(Anchor(began.id, began.on, began.at), evidence, tuple(said))
