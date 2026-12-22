"""The sitting interface a type's tools and services open and close sittings through (COACHING_PLATFORM_RFC §5.3.2).
Pure: a protocol and its answer. The kernel's tool opens no sitting: a type's opener raises one here and the kernel's
`SittingService` answers; composition injects it into the type's services, and a type reaches it through
`src/domain/coaching/api.py`.

Every call names the run it belongs to (`CoachingRun`: whose programme, when, by whom), since a type's handlers are
bound to one run. An answer is a `SittingAnswer`, or a sentence saying why nothing was done, which the type's tool
passes on to the coach. What each call does to the open sitting, the pointer and the line is the table of
`sittings.py`.

This module holds one protocol and its answer's shape, waiving the one-public-class rule (RFC §4.1).

Public interface:
    SittingAnswer(record, opened, view, pointer)
    SittingInterface.open, .close, .report, .settle
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Mapping, Optional, Protocol, Tuple, Union

from .extension.boxes import SittingView
from .records import SittingLine, SittingRecord
from .run import CoachingRun
from .store_calls import PointerMark


@dataclass(frozen=True)
class SittingAnswer:
    """What a call did: the sitting as stored; `opened`, whether this call wrote it as a new one (False: it was open
    already, and an opener that did not open it leaves its close to whoever did); at a close, an amendment and a late
    report, the `view` its rule judged (what the outcome rests on, for the type to say what is still missing), and the
    `pointer` when the call moved it (its line None: none is left)."""

    record: SittingRecord
    opened: bool = False
    view: Optional[SittingView] = None
    pointer: Optional[PointerMark] = None


class SittingInterface(Protocol):
    async def open(self, run: CoachingRun, box: str, origin: str, line: Union[SittingLine, str],
                   performed_on: date) -> Union[SittingAnswer, str]:
        """The box's open record, fed or new, or why none opens."""

    async def close(self, run: CoachingRun, box: str, closer: str,
                    record_fields: Mapping[str, Any]) -> Union[SittingAnswer, str]:
        """The box's open record, closed with what the coach reports, or why there is none to close."""

    async def report(self, run: CoachingRun, box: str, closer: str, performed_on: date,
                     record_fields: Mapping[str, Any], why: str, origin: str,
                     line: Union[SittingLine, str]) -> Union[SittingAnswer, str]:
        """A client day's latest record of the box, amended, or closed while it is open; a new record of that day when
        there is none; or why it is refused."""

    async def settle(self, run: CoachingRun) -> Tuple[SittingRecord, ...]:
        """The sittings closed because their client day ended."""
