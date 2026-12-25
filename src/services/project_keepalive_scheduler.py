"""Enqueues the project cache keep-alive's pings (docs/04_solution_strategy/decisions/project_cache_keepalive.md).

The one enqueue site of `project_keepalive`. Two callers:
- whoever stored a turn the talk may go on from, with its answer and its request frame (`after_turn`): the chat handler
  for an owner turn of a project's workroom, `ProjectSessionTarget.keep_warm` for a background one: the first ping, `frame.keepalive_s` after now. A frame without an interval (a provider with
  no cache lifetime to extend: Gemini, Grok, an older OpenAI model on 24-hour retention, Claude's five-minute
  entries) schedules nothing;
- the ping's runner, after a ping (`next_ping`): the next one at the same interval while the turn's cache schedule
  holds one more (`KeepalivePing.has_next`, from `domain/project_cache_schedule.py`, the rule the idle fold's delay
  comes from too: Claude stops after its first ping, OpenAI after its fourth) and it still falls before the chain's
  deadline (the turn's time plus `CHAIN_SPAN`, a backstop).

The kill switch is a function composition passes in (`project_flags.cache_keepalive_enabled`, read at every call, so
REQ-ARCH-17 keeps the environment read out of this service); off, nothing is enqueued. Every enqueue carries the
ping's deadline and its dedup key (`KeepalivePing.dedup_key`). Nothing here raises: a failed enqueue is logged at
WARNING and the turn goes on (a lost ping costs one cache rewrite on the next turn, nothing else).
"""
from datetime import datetime, timezone
from typing import Callable, Optional

from ..domain.project import ProjectTurn, RequestFrame
from ..domain.project_cache_schedule import cache_ttl_s, project_cache_schedule
from ..domain.project_keepalive import KEEPALIVE_DEADLINE_S, KEEPALIVE_TASK, KeepalivePing
from ..ports.task_queue import TaskQueue
from ..utils.logger import logger


def _now() -> datetime:
    return datetime.now(timezone.utc)


class ProjectKeepaliveScheduler:
    """See the module docstring."""

    def __init__(self, task_queue: TaskQueue, enabled: Callable[[], bool]) -> None:
        self._queue = task_queue
        self._enabled = enabled

    def enabled(self) -> bool:
        """The kill switch, read now: the runner sends no ping while it is off."""
        return self._enabled()

    async def after_turn(self, user_id: str, slug: str, turn: ProjectTurn, frame: Optional[RequestFrame]) -> bool:
        """The first ping of a stored, answered turn whose frame is `frame` (the one its caller just stored for
        it); True when enqueued (or already queued). No frame, a frame without its generation (stored before the
        field) or without an interval, a schedule with no ping (a lifetime that outlasts the window by itself), or the
        switch off: nothing."""
        if frame is None or not frame.keepalive_s or frame.generation is None or not self._enabled():
            return False
        schedule = project_cache_schedule(cache_ttl_s(frame.keepalive_s), frame.keepalive_s, keepalive_on=True)
        if not schedule.ping_offsets_s:
            return False
        ping = KeepalivePing.first(user_id=user_id, slug=slug, generation=frame.generation, seq=turn.seq,
                                   provider=frame.provider, model=frame.model, interval_s=frame.keepalive_s,
                                   turn_at=turn.created_at)
        return await self._enqueue(ping)

    async def next_ping(self, ping: KeepalivePing) -> bool:
        """The ping after `ping`, `interval_s` from now, when the schedule holds it and it still falls before the
        deadline; True when enqueued."""
        if not self._enabled() or not ping.has_next() or not ping.due_before_deadline(_now()):
            return False
        return await self._enqueue(ping.next())

    async def _enqueue(self, ping: KeepalivePing) -> bool:
        try:
            await self._queue.enqueue_worker_task(
                KEEPALIVE_TASK, ping.to_payload(), delay_seconds=ping.interval_s,
                deadline_seconds=KEEPALIVE_DEADLINE_S, dedup_key=ping.dedup_key())
        except Exception:
            logger.warning("[ProjectKeepalive] %s: ping %d not enqueued (seq=%d)", ping.slug, ping.ping, ping.seq,
                           exc_info=True)
            return False
        logger.info("[ProjectKeepalive] %s: ping %d enqueued (seq=%d gen=%d delay=%ds)", ping.slug, ping.ping,
                    ping.seq, ping.generation, ping.interval_s)
        return True
