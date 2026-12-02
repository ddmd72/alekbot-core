"""Enqueues the project fold (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.5, Triggers).

- After every stored owner turn: the idle fold, delayed by `PROJECT_FOLD_IDLE_S` (default 3300 s); on arrival it
  answers `superseded` when a later owner turn started. And, when the prompt of the turn's last model call was larger
  than `PROJECT_FOLD_CEILING_TOKENS` (default 150000, below the price steps some providers apply to long prompts),
  the ceiling fold at once, which never checks supersession.
- `$new` in the owner's project channel, and `$project off` before it unbinds (C2): a fold at once, keyed by the last
  allocated seq.

Both knobs are read at the call (`os.getenv`), so a change needs no code. Every enqueue carries the fold's dispatch
deadline and a dedup key per record, generation, trigger and seq. Nothing here raises: a failed enqueue is logged at
ERROR and the turn goes on (a fold that never runs loses nothing: the session keeps growing).
"""
import os
from ..domain.project_fold_task_keys import FOLD_DEADLINE_S, FOLD_TASK, FoldTrigger, fold_dedup_key
from ..domain.project import ProjectTurn, project_record_id
from ..ports.project_store_port import ProjectStorePort
from ..ports.task_queue import TaskQueue
from ..utils.logger import logger

IDLE_ENV = "PROJECT_FOLD_IDLE_S"
CEILING_ENV = "PROJECT_FOLD_CEILING_TOKENS"
DEFAULT_IDLE_S = 3300
DEFAULT_CEILING_TOKENS = 150_000


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    try:
        value = int(raw) if raw not in (None, "") else default
    except ValueError:
        logger.warning("[ProjectFold] %s=%r is not a whole number; %d is used", name, raw, default)
        return default
    return value if value >= 0 else default


class ProjectFoldScheduler:
    """Raises the fold's triggers; see the module docstring."""

    def __init__(self, task_queue: TaskQueue, store: ProjectStorePort) -> None:
        self._queue = task_queue
        self._store = store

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
        await self._enqueue(user_id, slug, generation, FoldTrigger.IDLE, seq, _int_env(IDLE_ENV, DEFAULT_IDLE_S))
        ceiling = _int_env(CEILING_ENV, DEFAULT_CEILING_TOKENS)
        if prompt_tokens is not None and prompt_tokens > ceiling:
            await self._enqueue(user_id, slug, generation, FoldTrigger.CEILING, seq, 0)

    async def request(self, user_id: str, slug: str, trigger: FoldTrigger) -> bool:
        """A fold now (`new`, `unbind`), keyed by the last allocated seq; True when enqueued (or already queued)."""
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
