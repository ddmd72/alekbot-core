"""Learning's I/O half, as the kernel calls it (`TypeServices`, COACHING_PLATFORM_RFC §5.5.8, §5.6.1): the facts of a
day and the words a page reads (`fact_provider`), and the stage mirror. One instance serves every course.

**The stage mirror.** `learning:stage` is the course's own word on how the learner speaks now; the host's mode of the
project is its mirror, since the host's moment cards and prompts are chosen by the mode. A new stage is in force from
the next unit planned, so the mirror runs when a unit plan comes into force (`after_write_kinds`) and at every run's
start through `settle`'s replay; whether there is anything to write, and that it is written once, is the kernel's mode
mirror's to decide (`ModeMirror`). With none (no projects store) the stage stays in the records alone.

Public interface:
    MirrorMode                                             (user_id, slug, attribute) -> whether it wrote
    LearningServices(provider, mirror_mode=None)           the kernel's `TypeServices`
"""
from datetime import date
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Mapping, Optional, Tuple

from ....domain.coaching.api import Facts, ProgrammeRef, TypeFacts, ValueRecord
from ....domain.coaching_types.learning.vocabulary import STAGE

if TYPE_CHECKING:
    from .fact_provider import LearningFacts

MirrorMode = Callable[[str, str, str], Awaitable[bool]]


class LearningServices:
    """See the module docstring."""

    after_write_kinds: Tuple[str, ...] = ("unit_plan",)

    def __init__(self, provider: "LearningFacts", mirror_mode: Optional[MirrorMode] = None) -> None:
        self._provider = provider
        self._mirror_mode = mirror_mode
        self.fact_names: Tuple[str, ...] = provider.fact_names
        self.ledger_names: Tuple[str, ...] = provider.ledger_names

    async def facts(self, programme: ProgrammeRef, kernel_facts: Facts, day: date) -> TypeFacts:
        return await self._provider.facts(programme, kernel_facts, day)

    async def after_write(self, programme: ProgrammeRef, kinds: Tuple[str, ...],
                          written: Tuple[ValueRecord, ...]) -> None:
        if self._mirror_mode is not None:
            await self._mirror_mode(programme.user_id, programme.slug, STAGE)

    async def ledger(self, programme: ProgrammeRef, name: str, limit: int) -> Tuple[Mapping[str, Any], ...]:
        return await self._provider.rows(programme, limit)
