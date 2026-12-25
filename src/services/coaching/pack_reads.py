"""Parts of the pack copy a programme works by now (COACHING_PLATFORM_RFC §5.5.7), read for a page that shows them and
for the check of a plan that must cover them. The loaded pack may be newer: a running frame keeps its copy's version.

Two steps, neither of them a run's start: the copies' records, then one document per part asked for that the copy in
force (`pack_copies.copy_in_force`) names. A programme with no copy gives nothing. A failed read raises.

Public interface:
    read_copy(store, programme, frame) -> Optional[PackCopy]                  the copy in force
    read_parts(store, programme, copy, names) -> {part: its records}
    read_copy_parts(store, programme, frame, choose) -> {part: its records}   both steps
        choose(names of the parts the copy holds) -> the names to read
"""
from datetime import date
from typing import Any, Callable, Dict, Iterable, Mapping, Optional, Tuple

from ...domain.coaching.extension.services import ProgrammeRef
from ...domain.coaching.names import RecordKind
from ...domain.coaching.pack_copies import copy_in_force
from ...domain.coaching.records import PackCopy
from ...ports.coaching_store_port import CoachingStorePort


async def read_copy(store: CoachingStorePort, programme: ProgrammeRef, frame: Optional[str]) -> Optional[PackCopy]:
    """The copy in force for `frame`; None for a programme that has none."""
    copies = (await store.records_on(programme.user_id, programme.slug, RecordKind.PACK_COPY, date.min)).records
    return copy_in_force(tuple(c for c in copies if isinstance(c, PackCopy)), frame)


async def read_parts(store: CoachingStorePort, programme: ProgrammeRef, copy: PackCopy,
                     names: Iterable[str]) -> Dict[str, Tuple[Mapping[str, Any], ...]]:
    """The named parts of `copy`, one document each; one its record does not name is not asked for."""
    parts: Dict[str, Tuple[Mapping[str, Any], ...]] = {}
    for name in (n for n in names if n in copy.parts):
        part = await store.read_pack_part(programme.user_id, programme.slug, copy.envelope.id, name)
        if part is not None:
            parts[name] = part.records
    return parts


async def read_copy_parts(store: CoachingStorePort, programme: ProgrammeRef, frame: Optional[str],
                          choose: Callable[[Tuple[str, ...]], Iterable[str]]
                          ) -> Dict[str, Tuple[Mapping[str, Any], ...]]:
    """The chosen parts of the copy in force for `frame` (module docstring)."""
    copy = await read_copy(store, programme, frame)
    return await read_parts(store, programme, copy, choose(copy.parts)) if copy is not None else {}
