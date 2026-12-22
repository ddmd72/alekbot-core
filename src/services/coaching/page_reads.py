"""What a type's page reads beside the facts (COACHING_PLATFORM_RFC §5.3.3, §5.5.5; the table is
`domain/coaching/extension/views.py`'s): its declared reads, run only when that page is opened, each with its bound.
No run's start comes here: hook 1 builds the facts and never a page.

A page that declares nothing reads nothing. A limited read asks one more than it may give, so what is left out is
known without counting it. The page's evidence kinds share one query, at the longest of their windows and never
before the programme's first day, and each kind keeps its own window. A failed read raises, as every read of a page.

Public interface:
    read_page_extra(store, services, programme, reads, facts, start_on) -> PageExtra
"""
from datetime import date, timedelta
from typing import Any, Dict, List, Mapping, Optional, Tuple

from ...domain.coaching.extension.services import ProgrammeRef, TypeServices
from ...domain.coaching.extension.views import PAGE_READ_LIMIT, PageExtra, PageRead, PageSource
from ...domain.coaching.facts import Facts
from ...domain.coaching.names import FRAME, RecordKind
from ...domain.coaching.pack_copies import copy_in_force
from ...domain.coaching.records import EvidenceRecord, PackCopy, ValueRecord
from ...ports.coaching_store_port import CoachingStorePort


async def read_page_extra(store: CoachingStorePort, services: Optional[TypeServices], programme: ProgrammeRef,
                          reads: Tuple[PageRead, ...], facts: Facts, start_on: date) -> PageExtra:
    """The reads of one page (module docstring)."""
    values: Dict[str, Tuple[ValueRecord, ...]] = {}
    ledgers: Dict[str, Tuple[Mapping[str, Any], ...]] = {}
    cut: List[str] = []
    for name in (r.name for r in reads if r.source is PageSource.ATTRIBUTE):
        found = await store.values_by_key(programme.user_id, programme.slug, name, PAGE_READ_LIMIT + 1)
        values[name] = found.records[:PAGE_READ_LIMIT]
        if len(found.records) + found.skipped > PAGE_READ_LIMIT:
            cut.append(name)
    for name in (r.name for r in reads if r.source is PageSource.LEDGER):
        if services is None:            # startup refuses such a type (`validation.page_ledgers`)
            raise ValueError(f"no services read the ledger {name!r}")
        rows = await services.ledger(programme, name, PAGE_READ_LIMIT + 1)
        ledgers[name] = rows[:PAGE_READ_LIMIT]
        if len(rows) > PAGE_READ_LIMIT:
            cut.append(name)
    parts = tuple(r.name for r in reads if r.source is PageSource.PACK_PART)
    windows = {r.name: r.days for r in reads if r.source is PageSource.EVIDENCE}
    return PageExtra(values=values, ledgers=ledgers, cut=tuple(cut),
                     evidence=await _evidence(store, programme, windows, facts.day, start_on) if windows else {},
                     parts=await _parts(store, programme, parts, facts) if parts else {})


async def _evidence(store: CoachingStorePort, programme: ProgrammeRef, windows: Mapping[str, int], day: date,
                    start_on: date) -> Dict[str, Tuple[EvidenceRecord, ...]]:
    since = max(start_on, day - timedelta(days=max(windows.values())))
    found = (await store.evidence_since(programme.user_id, programme.slug, since, tuple(windows))).records
    return {kind: tuple(e for e in found if e.evidence_kind == kind
                        and day - timedelta(days=days) <= e.envelope.on <= day) for kind, days in windows.items()}


async def _parts(store: CoachingStorePort, programme: ProgrammeRef, names: Tuple[str, ...],
                 facts: Facts) -> Dict[str, Tuple[Mapping[str, Any], ...]]:
    """The parts the copy in force holds; one it does not hold is left out."""
    copies = (await store.records_on(programme.user_id, programme.slug, RecordKind.PACK_COPY, date.min)).records
    frame = facts.value(FRAME)
    copy = copy_in_force(tuple(c for c in copies if isinstance(c, PackCopy)),
                         str(frame.fields.get("value")) if frame is not None else None)
    parts: Dict[str, Tuple[Mapping[str, Any], ...]] = {}
    for name in names if copy is not None else ():
        part = await store.read_pack_part(programme.user_id, programme.slug, copy.envelope.id, name)
        if part is not None:
            parts[name] = part.records
    return parts
