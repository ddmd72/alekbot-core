"""The ids a programme's records know, so that a coach may name them: in the plan of a sitting (`sitting_plan.py`, "An id")
and in what a type writes for one beside it. Pure.

**What is shown by its id is known by it.** The pages and the summary print these ids to the coach, so each reader asks
here, and none keeps a list of its own that one more kind of entry would be missing from: an id refused after it was
shown costs the whole call that named it.

- what a line of the unit's plan names, in any of its versions, and what every line that names nothing works on;
- every entry of the kernel's own lists (`LIST_PREFIXES`): the client's goals, situations, events, requests, wishes,
  material and interests, and the programme's own dates, breaks and points;
- what the type vouches for, since its ledgers and packs are not the kernel's to read.

Public interface:
    ENTRY_LISTS                                         the attributes whose entries go by an id
    nameable(box, versions, entries, vouched=()) -> the ids, each once
"""
from __future__ import annotations

from typing import Any, Callable, Collection, Final, Iterable, Mapping, Tuple

from .extension.boxes import Box, listed
from .names import LIST_PREFIXES
from .records import PlanRecord, ValueRecord

ENTRY_LISTS: Final[Tuple[str, ...]] = tuple(LIST_PREFIXES)


def nameable(box: Box, versions: Iterable[PlanRecord], entries: Callable[[str], Iterable[ValueRecord]],
             vouched: Collection[str] = ()) -> Tuple[str, ...]:
    """`entries`: the entries in force of one of `ENTRY_LISTS`, by its name."""
    nameless: Mapping[str, Any] = (box.rule.by_line.nameless.things
                                   if box.rule is not None and box.rule.by_line is not None else {})
    return tuple(dict.fromkeys((
        *(i for plan in versions for fields in plan.outline for i in box.named.ids(fields)),
        *(i for ids in nameless.values() for i in listed(ids)),
        *(str(entry.key) for name in ENTRY_LISTS for entry in entries(name) if entry.key), *vouched)))
