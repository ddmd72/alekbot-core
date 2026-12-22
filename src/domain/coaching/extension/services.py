"""Extension point 8, `services`: the type's I/O half, as protocols (COACHING_PLATFORM_RFC §5.5.8). Pure shapes.

Implemented in the type's services package and built by its `services(deps)` in composition. Here: the fact provider
(called once per run by the fixed reader, after the kernel's facts and before any due kind or the day plan; it reads
only the kernel's facts and the type's own ledgers, and for the same inputs and day returns the same facts;
`fact_names` is what it may return, checked against the vocabulary at startup), and `after_write` for the kinds the
type subscribes to (awaited inside the tool call after the write commits, outside its transaction; it never calls the kernel tool, so it cannot loop; `settle` replays it). The tools' handlers bound to a
run and the lifecycle and feed parts of hooks 5 and 6 join this protocol with the PRs that call them (P11, P12).
"""
from __future__ import annotations

from datetime import date
from typing import Protocol, Tuple

from ..facts import Facts, TypeFacts
from ..records import ValueRecord


class TypeServices(Protocol):
    @property
    def fact_names(self) -> Tuple[str, ...]:
        """The typed facts `facts` may return, each declared in the type's vocabulary."""

    @property
    def after_write_kinds(self) -> Tuple[str, ...]:
        """The attributes whose writes the type's `after_write` receives."""

    async def facts(self, kernel_facts: Facts, day: date) -> TypeFacts:
        """The type facts for `day` (the fact provider's contract, module docstring)."""

    async def after_write(self, kinds: Tuple[str, ...], written: Tuple[ValueRecord, ...]) -> None:
        """The type's own I/O after a write of a subscribed kind committed."""
