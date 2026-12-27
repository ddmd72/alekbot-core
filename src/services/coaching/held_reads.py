"""What the evidence that holds a step is counted over (`domain/coaching/held_evidence.py`): read alike for the summary of a
run and before the write that would end the step.

Public interface:
    latest_epoch(store, user_id, slug, since) -> Optional[EpochRecord]
    read_held(store, user_id, slug, items, epoch, evidence=None) -> HeldRead
        `items`: a step's checklist; `evidence`: what a caller has read already, from the epoch's day on or earlier
"""
from datetime import date
from typing import Iterable, List, Optional, Tuple

from ...domain.coaching.anchors import Anchor
from ...domain.coaching.extension.steps import ChecklistItem
from ...domain.coaching.held_evidence import HeldRead
from ...domain.coaching.names import RecordKind
from ...domain.coaching.records import EpochRecord, EvidenceRecord, ValueRecord
from ...ports.coaching_store_port import CoachingStorePort


async def latest_epoch(store: CoachingStorePort, user_id: str, slug: str, since: date) -> Optional[EpochRecord]:
    epochs = [r for r in (await store.records_on(user_id, slug, RecordKind.EPOCH, since)).records
              if isinstance(r, EpochRecord)]
    return max(epochs, key=lambda r: (r.envelope.on, r.envelope.at), default=None)


async def read_held(store: CoachingStorePort, user_id: str, slug: str, items: Iterable[ChecklistItem],
                    epoch: Optional[EpochRecord], evidence: Optional[Tuple[EvidenceRecord, ...]] = None) -> HeldRead:
    held = [(i.name, i.held) for i in items if i.held is not None]
    if not held or epoch is None:
        return HeldRead()
    began = epoch.envelope
    if evidence is None:
        kinds = tuple(dict.fromkeys(name for name, _ in held))
        evidence = (await store.evidence_since(user_id, slug, began.on, kinds)).records
    said: List[ValueRecord] = []
    for attribute in dict.fromkeys(belief.attribute for _, belief in held):
        said.extend((await store.history(user_id, slug, attribute, since=began.on)).records)
    return HeldRead(Anchor(began.id, began.on, began.at), evidence, tuple(said))
