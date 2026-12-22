"""The status mirror (COACHING_PLATFORM_RFC §5.4.5, R4): the kernel's status is the one source; for a coaching project
the Passport's `status:` line is its mirror, written by code through the host's public Passport writer
(`ProjectCommandService.passport_status_writer`, injected as a callable) whenever the computed status changes: after
a span write (the write service) and at every run's start, after `settle` (hook 1 and the day task). The fold carries
the line through (`status_owner: coaching`).

The writer compares with the line the Passport already says and writes nothing when it says the same, so calling the
mirror on every run costs about three reads (the project, the live `state.md`, the snapshot's transaction) and no
write; a Passport with no status line yet (a project never folded) is left for
the run after its first fold. The mirror never raises: a failure is logged and the next run writes it.

Public interface:
    StatusMirror(writer, store=None, registry=None)
    mirror(user_id, slug, spans, day) -> None          the status of `spans` on `day`, mirrored
    after_spans(user_id, slug, package, day) -> None   the same after a span write, the spans read first
"""
from datetime import date
from typing import Awaitable, Callable, Iterable, Optional

from ...domain.coaching.breaks import PauseSpan, registered_break_kinds, spans_of
from ...domain.coaching.names import PAUSES
from ...domain.coaching.projection import DocName
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching.status import programme_status
from ...ports.coaching_store_port import CoachingStorePort
from ...utils.logger import logger

PassportWriter = Callable[[str, str, str], Awaitable[None]]


class StatusMirror:
    def __init__(self, writer: PassportWriter, store: Optional[CoachingStorePort] = None,
                 registry: Optional[CoachingRegistry] = None) -> None:
        self._writer = writer
        self._store = store
        self._registry = registry

    async def mirror(self, user_id: str, slug: str, spans: Iterable[PauseSpan], day: date) -> None:
        status = programme_status(tuple(spans), day).value
        try:
            await self._writer(user_id, slug, status)
        except Exception as e:      # the writer logs its own failures; this is the backstop
            logger.error("[CoachingStatus] %s:%s status %s not mirrored: %s: %s", user_id[:8], slug, status,
                         type(e).__name__, e)

    async def after_spans(self, user_id: str, slug: str, package: str, day: date) -> None:
        if self._store is None or self._registry is None:
            return
        try:
            read = await self._store.read_projection(user_id, slug, (PAUSES,))
        except Exception as e:      # the next run's start mirrors it
            logger.error("[CoachingStatus] %s:%s spans not read for the mirror: %s: %s", user_id[:8], slug,
                         type(e).__name__, e)
            return
        doc = read.docs.get(DocName(PAUSES))
        kinds = registered_break_kinds(self._registry.entry(package).descriptor.vocabulary)
        await self.mirror(user_id, slug, spans_of(doc.values if doc is not None else (), kinds), day)
