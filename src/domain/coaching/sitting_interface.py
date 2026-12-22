"""The sitting interface a type's tools and services open and close sittings through (COACHING_PLATFORM_RFC §5.3.2).
Pure: a protocol. The kernel's tool opens no sitting: a type's opener (Learning's start slip, its fallback openers, the
call review) raises one here, and the kernel's `SittingService` answers. Composition injects it into the type's
services; a type reaches it through `src/domain/coaching/api.py`.

Every call names the run it belongs to (`CoachingRun`: whose programme, when, by whom), since a type's handlers are
bound to one run. An answer is the sitting record as stored, or a string saying why nothing was done (a refusal the
type's tool passes on to the coach).
- `open(run, box, origin, line, performed_on)`: the box's open record when one is open (a second opener feeds it);
  otherwise a new record with the next sequence number of that box on that client day. Refused while the programme is
  not active, and for a box that makes no sittings or an origin the box does not take.
- `close(run, box, closer, record_fields)`: the box's open record closed by the box's outcome and record rules over
  what the sitting holds (the evidence of the box's kinds written while it was open, and the closer's fields); the
  pointer moves by the box's `advance`.
- `report(run, box, closer, performed_on, record_fields, why, origin, line)`: a late report of a past client day: an
  amendment of that day's latest record of the box, or a new record opened and closed when there is none.
- `settle(run)`: every sitting still open from a client day that ended, closed by its box's rule, and the type's
  after-write mirrors replayed.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Mapping, Protocol, Tuple, Union

from .records import SittingLine, SittingRecord
from .run import CoachingRun

SittingAnswer = Union[SittingRecord, str]


class SittingInterface(Protocol):
    async def open(self, run: CoachingRun, box: str, origin: str, line: Union[SittingLine, str],
                   performed_on: date) -> SittingAnswer:
        """The box's open record, fed or new, or why none opens."""

    async def close(self, run: CoachingRun, box: str, closer: str,
                    record_fields: Mapping[str, Any]) -> SittingAnswer:
        """The box's open record, closed, or why there is none to close."""

    async def report(self, run: CoachingRun, box: str, closer: str, performed_on: date,
                     record_fields: Mapping[str, Any], why: str, origin: str,
                     line: Union[SittingLine, str]) -> SittingAnswer:
        """A past day's record of the box, amended or opened and closed, or why it is refused."""

    async def settle(self, run: CoachingRun) -> Tuple[SittingRecord, ...]:
        """The sittings closed because their client day ended."""
