"""The types' after-write calls (COACHING_PLATFORM_RFC §5.5.8, AR F28): what a type's `after_write` receives, and when.

A type subscribes to the attributes whose writes it mirrors elsewhere (Learning's stage mirror writes the host's mode
when a unit plan comes into force). The write service calls `dispatch` after an item's transaction committed, outside
it but awaited inside the tool call, never as a background task: Cloud Run throttles the CPU once the response is
sent, so a task left running would stall or die. The type may call host ports and its own ledgers, never the kernel's
tool, so it cannot loop. A failure is logged and the write stands; `settle`, which hook 1 runs at every run start,
replays the subscribed attributes' values in force (`replay`), so a lost call lags until the programme's next run.

Public interface:
    AfterWriteDispatch(services)
    dispatch(package, programme, written)               the committed records of one item of that programme
    replay(store, user_id, slug, package)               the subscribed attributes' values in force
"""
from typing import Iterable, Mapping, Tuple

from ...domain.coaching.extension.services import ProgrammeRef, TypeServices
from ...domain.coaching.records import ValueRecord
from ...ports.coaching_store_port import CoachingStorePort
from ...utils.logger import logger


class AfterWriteDispatch:
    def __init__(self, services: Mapping[str, TypeServices]) -> None:
        self._services = dict(services)

    async def dispatch(self, package: str, programme: ProgrammeRef, written: Iterable[object]) -> None:
        """The type's `after_write` for the value records of its subscribed attributes among `written`; nothing when it
        subscribed to none of them. Never raises."""
        services = self._services.get(package)
        if services is None:
            return
        subscribed = services.after_write_kinds
        values = tuple(r for r in written if isinstance(r, ValueRecord) and r.attribute in subscribed)
        if values:
            await self._call(package, services, programme, tuple(sorted({v.attribute for v in values})), values)

    async def replay(self, store: CoachingStorePort, user_id: str, slug: str, package: str) -> None:
        """The type's `after_write` once more over the values in force of every attribute it subscribed to (`settle`'s
        replay, §5.3.2). A failed read is logged; never raises."""
        services = self._services.get(package)
        if services is None or not services.after_write_kinds:
            return
        kinds = tuple(services.after_write_kinds)
        try:
            read = await store.read_projection(user_id, slug, kinds)
        except Exception as e:
            logger.error("[CoachingAfterWrite] %s:%s replay not read: %s: %s", user_id[:8], slug, type(e).__name__, e)
            return
        values = tuple(v for doc in read.docs.values() for v in doc.values)
        if values:
            await self._call(package, services, ProgrammeRef(user_id, slug), kinds, values)

    @staticmethod
    async def _call(package: str, services: TypeServices, programme: ProgrammeRef, kinds: Tuple[str, ...],
                    values: Tuple[ValueRecord, ...]) -> None:
        try:
            await services.after_write(programme, kinds, values)
        except Exception as e:      # the write stands; settle replays it (§5.5.8)
            logger.error("[CoachingAfterWrite] %s after_write failed for %s: %s: %s", package,
                         ", ".join(v.envelope.id for v in values), type(e).__name__, e, exc_info=True)
