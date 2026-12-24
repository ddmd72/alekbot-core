"""The programme a run is bound to, handed to the type's own tools (COACHING_PLATFORM_RFC §5.3.2, §5.7). Pure.

The kernel's hook 1 builds one per run once the programme's record was read: the run, and the coaching tool's write
bound to it. A type's tool that records evidence through this write is counted on the run's line, noted and refused as
the coaching tool itself is, so the record has one door whoever knocks. A run with no programme, or one whose record
could not be read, has none, and a type's tool then writes nothing of the programme's.

Public interface:
    BoundProgramme(run, write, facts)       facts: what the run's start read, as it stood then
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Mapping

from .facts import Facts
from .run import CoachingRun
from .write_call import WriteAnswer


@dataclass(frozen=True)
class BoundProgramme:
    run: CoachingRun
    write: Callable[[Mapping[str, Any]], Awaitable[WriteAnswer]]
    facts: Facts
