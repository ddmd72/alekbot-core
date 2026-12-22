"""Extension point 8, `services`: the type's I/O half, as protocols (COACHING_PLATFORM_RFC §5.5.8). Pure shapes.

Implemented in the type's services package and built by its `services(deps)` in composition, once for the whole
process: one instance serves every programme of the type, so each call names the programme it is about first
(`ProgrammeRef`) and the instance keeps nothing of it. Here: the fact provider (called once per run by the fixed
reader, after the kernel's facts and before any due kind or the day plan; it reads only the kernel's facts and the
type's own ledgers, and for the same inputs and day returns the same facts; `fact_names` is what it may return, checked
against the vocabulary at startup), and `after_write` for the kinds the type subscribes to (awaited inside the tool
call after the write commits, outside its transaction; it never calls the kernel tool, so it cannot loop; `settle`
replays it), and `ledger`, the type's own ledgers its pages read (`ledger_names`, checked at startup against the
pages' declared reads; asked only when such a page is opened).

This module holds the point's shapes, waiving the one-public-class rule (RFC §4.1).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Mapping, Protocol, Tuple

from ..facts import Facts, TypeFacts
from ..records import ValueRecord


@dataclass(frozen=True)
class ProgrammeRef:
    """The programme a call is about: its user and its project's slug, which every ledger and host port is keyed by."""

    user_id: str
    slug: str


class TypeServices(Protocol):
    @property
    def fact_names(self) -> Tuple[str, ...]:
        """The typed facts `facts` may return, each declared in the type's vocabulary."""

    @property
    def after_write_kinds(self) -> Tuple[str, ...]:
        """The attributes whose writes the type's `after_write` receives."""

    @property
    def ledger_names(self) -> Tuple[str, ...]:
        """The type's own ledgers a page may read."""

    async def facts(self, programme: ProgrammeRef, kernel_facts: Facts, day: date) -> TypeFacts:
        """The type facts of `programme` for `day` (the fact provider's contract, module docstring)."""

    async def after_write(self, programme: ProgrammeRef, kinds: Tuple[str, ...],
                          written: Tuple[ValueRecord, ...]) -> None:
        """The type's own I/O after a write of a subscribed kind committed in `programme`."""

    async def ledger(self, programme: ProgrammeRef, name: str, limit: int) -> Tuple[Mapping[str, Any], ...]:
        """The first rows, at most `limit`, of the type's own ledger `name` in `programme`, for a page."""
