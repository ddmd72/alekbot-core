"""Enqueues the project fold (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.5, Triggers).

- After every stored owner turn: the idle fold, delayed by `PROJECT_FOLD_IDLE_S` (default 7500 s, 2 h 05 min: past
  the two hours the cache keep-alive keeps the prefix warm, so a pause inside them stays in one generation and the fold
  still reads a warm prefix); on arrival it answers `superseded` when a later owner turn started. And, when the prompt
  of the turn's last model call was larger than `PROJECT_FOLD_CEILING_TOKENS` (default 150000, below the price steps
  some providers apply to long prompts), the ceiling fold at once, which never checks supersession.
- `$new` in the owner's project channel, and `$project off` before it unbinds (C2): a fold at once, keyed by the last
  allocated seq.

Both values come in through the constructor: composition reads the two knobs (`project_setup.py`, REQ-ARCH-17 keeps
environment reads out of services). Every enqueue carries the fold's dispatch
deadline and a dedup key per record, generation, trigger and seq. Nothing here raises: a failed enqueue is logged at
ERROR and the turn goes on (a fold that never runs loses nothing: the session keeps growing).
"""
from ..domain.project_fold_task_keys import FOLD_DEADLINE_S, FOLD_TASK, FoldTrigger, fold_dedup_key
from ..domain.project import ProjectTurn, project_record_id
from ..ports.project_store_port import ProjectStorePort
from ..ports.task_queue import TaskQueue
from ..utils.logger import logger

DEFAULT_IDLE_S = 7500
DEFAULT_CEILING_TOKENS = 150_000


class ProjectFoldScheduler:
    """Raises the fold's triggers; see the module docstring."""

    def __init__(self, task_queue: TaskQueue, store: ProjectStorePort, *, idle_s: int = DEFAULT_IDLE_S,
                 ceiling_tokens: int = DEFAULT_CEILING_TOKENS) -> None:
        self._queue = task_queue
        self._store = store
        self._idle_s = idle_s
        self._ceiling_tokens = ceiling_tokens

    async def after_owner_turn(self, user_id: str, slug: str, turn: ProjectTurn) -> None:
        """The idle fold of the stored owner turn, and the ceiling fold when its prompt was over the ceiling (no
        `prompt_tokens`, e.g. an unanswered turn: no ceiling)."""
        seq, prompt_tokens = turn.seq, turn.prompt_tokens
        try:
            project = await self._store.get_project(user_id, slug)
        except Exception:
            logger.error("[ProjectFold] %s: project not read; no fold enqueued", slug, exc_info=True)
            return
        if project is None:
            return
        generation = project.session.generation
        await self._enqueue(user_id, slug, generation, FoldTrigger.IDLE, seq, self._idle_s)
        if prompt_tokens is not None and prompt_tokens > self._ceiling_tokens:
            await self._enqueue(user_id, slug, generation, FoldTrigger.CEILING, seq, 0)

    async def request(self, user_id: str, slug: str, trigger: FoldTrigger) -> bool:
        """A fold now (`new`, `unbind`, `close`), keyed by the last allocated seq; True when enqueued (or already
        queued)."""
        try:
            project = await self._store.get_project(user_id, slug)
        except Exception:
            logger.error("[ProjectFold] %s: project not read; no fold enqueued", slug, exc_info=True)
            return False
        if project is None:
            return False
        state = project.session
        return await self._enqueue(user_id, slug, state.generation, trigger, max(state.next_seq - 1, 0), 0)

    async def _enqueue(self, user_id: str, slug: str, generation: int, trigger: FoldTrigger, seq: int,
                       delay_s: int) -> bool:
        try:
            await self._queue.enqueue_worker_task(
                FOLD_TASK, {"user_id": user_id, "slug": slug, "generation": generation, "trigger": trigger.value,
                            "seq": seq},
                delay_seconds=delay_s,
                deadline_seconds=FOLD_DEADLINE_S,
                dedup_key=fold_dedup_key(project_record_id(user_id, slug), generation, trigger, seq))
        except Exception:
            logger.error("[ProjectFold] %s: %s fold not enqueued (gen=%d seq=%d)", slug, trigger.value, generation,
                         seq, exc_info=True)
            return False
        logger.info("[ProjectFold] %s: %s fold enqueued (gen=%d seq=%d delay=%ds)", slug, trigger.value, generation,
                    seq, delay_s)
        return True
