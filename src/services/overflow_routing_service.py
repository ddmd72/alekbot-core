"""
OverflowRoutingService — queues the batch that leaves a session's sliding window for Alek's consolidation pipeline, and
the task that processes it.

Every session routes the same way: the text tutor's own extraction pipeline, which used to take a bound companion
channel's overflow, is gone (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §8).
"""
from __future__ import annotations

from typing import List, Optional

from ..domain.consolidation import ConsolidationBatch, handoff_key
from ..domain.consolidation_serialization import serialize_messages_for_consolidation
from ..domain.llm import Message
from ..ports.consolidation_queue import ConsolidationQueue
from ..ports.task_queue import TaskQueue
from ..utils.logger import logger


class OverflowRoutingService:

    def __init__(
        self,
        consolidation_queue: Optional[ConsolidationQueue],
        task_queue: TaskQueue,
    ) -> None:
        self._consolidation_queue = consolidation_queue
        self._task_queue = task_queue

    async def route_overflow(self, user_id: str, session_id: str, messages: List[Message]) -> None:
        """Queue one overflow batch and its task. Raises (logged) when the batch or its task could not be queued: the
        session store then keeps the messages and hands them off again at the next append. The batch id is
        `handoff_key` of the messages and the queue is create-if-absent, so a repeated hand-off keeps the first record as
        stored (owner decision O2)."""
        try:
            await self._route_to_alek(user_id, session_id, messages)
        except Exception as e:
            logger.error(
                f"❌ Error in overflow routing for user={user_id[:8]} "
                f"session={session_id[:16]}: {e} — the batch stays in the session",
                exc_info=True,
            )
            raise

    async def _route_to_alek(self, user_id: str, session_id: str, messages: List[Message]) -> None:
        serialized = serialize_messages_for_consolidation(messages)
        batch = ConsolidationBatch(batch_id=f"batch_{handoff_key(session_id, messages)}", user_id=user_id,
                                   session_id=session_id, messages=serialized)

        if self._consolidation_queue:
            batch_id = await self._consolidation_queue.enqueue_batch(batch)
            logger.info(f"📦 [Overflow] Created batch {batch_id} for user {user_id[:8]}")
            await self._task_queue.enqueue_consolidation_task(user_id=user_id)
            logger.info(f"📬 [Overflow] Consolidation task enqueued for user {user_id[:8]}")
        else:
            logger.warning("⚠️ Consolidation queue not initialized, overflow batch lost!")
