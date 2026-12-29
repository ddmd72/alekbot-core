"""What a type's page reads beside the facts (COACHING_PLATFORM_RFC §5.3.3, §5.5.5; the table is
`domain/coaching/extension/views.py`'s): its declared reads, run only when that page is opened, each with its bound.
Hook 1 builds no page.

A page that declares nothing reads nothing. A limited read asks one more than it may give, so what is left out is
known without counting it. The page's evidence kinds share one query, at the longest of their windows and never
before the programme's first day, and each read keeps its own window. A failed read raises, as every read of a page.

What a chat's summary needs of the type (`strands.state_reads`) is read by the same rules at the run's start
(`ProgrammeReader`), but all at once, since the client waits for it, and each read fails alone (`read_state`).

**One call may open many pages** (a search of a folder). What its pages share is read once: they are given one `Once`,
which keeps each read's answer until the call ends; a page opened alone has a `Once` of its own. Nothing is kept from
one call to the next, so a page always shows what is stored now.

Public interface:
    Once()                                       `await once(name, read)`: the answer of `read`, asked for once
    read_page_extra(store, services, programme, reads, facts, start_on, once) -> PageExtra       raises
    read_state(store, services, programme, reads, facts, start_on) -> PageExtra                  a failed read: `unread`
"""
import asyncio
from datetime import date, timedelta
from functools import partial
from typing import Any, Awaitable, Callable, Dict, List, Mapping, Optional, Tuple, TypeVar

from ...domain.coaching.extension.services import ProgrammeRef, TypeServices
from ...domain.coaching.extension.views import DUE_READ_LIMIT, PAGE_READ_LIMIT, PageExtra, PageRead, PageSource
from ...domain.coaching.facts import Facts
from ...domain.coaching.names import FRAME
from ...domain.coaching.records import EvidenceRecord, PackCopy, ValueRecord
from ...ports.coaching_store_port import CoachingStorePort
from ...utils.logger import logger
from .pack_reads import read_copy, read_parts

T = TypeVar("T")
_EVIDENCE = frozenset({PageSource.EVIDENCE, PageSource.LINE_EVIDENCE})       # one query serves them


class Once:
    """The reads the pages of one call share (module docstring). For one call's own use, page after page; a read that
    failed is not kept."""

    def __init__(self) -> None:
        self._held: Dict[Tuple[str, ...], Any] = {}

    async def __call__(self, name: Tuple[str, ...], read: Callable[[], Awaitable[T]]) -> T:
        if name not in self._held:
            self._held[name] = await read()
        return self._held[name]


async def read_page_extra(store: CoachingStorePort, services: Optional[TypeServices], programme: ProgrammeRef,
                          reads: Tuple[PageRead, ...], facts: Facts, start_on: date, once: Once) -> PageExtra:
    """The reads of one page (module docstring)."""
    values: Dict[str, Tuple[ValueRecord, ...]] = {}
    ledgers: Dict[str, Tuple[Mapping[str, Any], ...]] = {}
    cut: List[str] = []
    partly: List[str] = []
    for read in (r for r in reads if r.keys is not None):       # a line's own: it cannot be cut
        page = await store.values_of(programme.user_id, programme.slug, read.name, read.keys or ())
        values[read.answer] = page.records
        if page.skipped:
            partly.append(read.answer)
    for name in (r.name for r in reads if r.source is PageSource.ATTRIBUTE and r.keys is None):
        found = await once(("values", name), partial(
            store.values_by_key, programme.user_id, programme.slug, name, PAGE_READ_LIMIT + 1))
        values[name] = found.records[:PAGE_READ_LIMIT]
        if len(found.records) + found.skipped > PAGE_READ_LIMIT:
            cut.append(name)
    for name in (r.name for r in reads if r.source is PageSource.DUE_VALUES):
        due = await store.values_due(programme.user_id, programme.slug, name, DUE_READ_LIMIT + 1)
        values[name] = due.records[:DUE_READ_LIMIT]
        if len(due.records) + due.skipped > DUE_READ_LIMIT:
            cut.append(name)
    for name in (r.name for r in reads if r.source is PageSource.LEDGER):
        if services is None:            # startup refuses such a type (`validation.page_ledgers`)
            raise ValueError(f"no services read the ledger {name!r}")
        rows = await services.ledger(programme, name, PAGE_READ_LIMIT + 1)
        ledgers[name] = rows[:PAGE_READ_LIMIT]
        if len(rows) > PAGE_READ_LIMIT:
            cut.append(name)
    parts = tuple(r.name for r in reads if r.source is PageSource.PACK_PART)
    evidence = tuple(r for r in reads if r.source in _EVIDENCE)
    copy = await _copy(store, programme, facts, once) if parts else None
    return PageExtra(values=values, ledgers=ledgers, cut=tuple(cut), partly=tuple(partly),
                     evidence=await _evidence(store, programme, evidence, facts.day, start_on, once) if evidence else {},
                     parts=await read_parts(store, programme, copy, parts) if copy is not None else {},
                     held_parts=copy.parts if copy is not None else None)


async def read_state(store: CoachingStorePort, services: Optional[TypeServices], programme: ProgrammeRef,
                     reads: Tuple[PageRead, ...], facts: Facts, start_on: date) -> PageExtra:
    """The reads of a chat's strands, at once; the evidence kinds share one query, so they fail together."""
    evidence = tuple(r for r in reads if r.source in _EVIDENCE)
    groups = [*([evidence] if evidence else []), *((r,) for r in reads if r.source not in _EVIDENCE)]

    async def alone(group: Tuple[PageRead, ...]) -> PageExtra:
        try:
            return await read_page_extra(store, services, programme, group, facts, start_on, Once())
        except Exception as e:      # its strand says so; the others, and the rest of the summary, still show
            names = tuple(r.answer for r in group)
            logger.error("[CoachingRead] %s:%s %s not read: %s: %s", programme.user_id[:8], programme.slug,
                         ", ".join(names), type(e).__name__, e, exc_info=True)
            return PageExtra(unread=names)

    found = await asyncio.gather(*(alone(group) for group in groups))
    return PageExtra(values={k: v for e in found for k, v in e.values.items()},
                     evidence={k: v for e in found for k, v in e.evidence.items()},
                     parts={k: v for e in found for k, v in e.parts.items()},
                     held_parts=next((e.held_parts for e in found if e.held_parts is not None), None),
                     ledgers={k: v for e in found for k, v in e.ledgers.items()},
                     cut=tuple(n for e in found for n in e.cut), unread=tuple(n for e in found for n in e.unread),
                     partly=tuple(n for e in found for n in e.partly))


async def _evidence(store: CoachingStorePort, programme: ProgrammeRef, reads: Tuple[PageRead, ...], day: date,
                    start_on: date, once: Once) -> Dict[str, Tuple[EvidenceRecord, ...]]:
    since, kinds = max(start_on, day - timedelta(days=max(r.days for r in reads))), tuple(dict.fromkeys(r.name for r in reads))
    found = (await once(("evidence", since.isoformat(), *kinds), partial(
        store.evidence_since, programme.user_id, programme.slug, since, kinds))).records
    return {r.answer: tuple(e for e in found if e.evidence_kind == r.name
                            and day - timedelta(days=r.days) <= e.envelope.on <= day) for r in reads}


async def _copy(store: CoachingStorePort, programme: ProgrammeRef, facts: Facts, once: Once) -> Optional[PackCopy]:
    """The copy in force, whose record names the parts it holds."""
    frame = facts.value(FRAME)
    return await once(("copy",), partial(
        read_copy, store, programme, str(frame.fields.get("value")) if frame is not None else None))
