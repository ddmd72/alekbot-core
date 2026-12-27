"""Enqueues the project fold (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.5, Triggers).

- After every stored owner turn: the idle fold; on arrival it answers `superseded` when a later owner turn started.
  Its delay comes from the turn's stored request frame, by the rule the cache keep-alive's chain follows too
  (`domain/project_cache_schedule.py`, decisions/project_cache_keepalive.md): the fold resends that frame, so it runs
  `FOLD_MARGIN_S` before the cache the last ping (or, with the keep-alive off, the turn itself) kept warm cools. Claude
  1 h 45 (0 h 50 with the keep-alive off), OpenAI 2 h 00 (0 h 20). A turn without a frame or whose provider has no
  keep-alive interval (Gemini, Grok, an older OpenAI model, Claude's five-minute entries): `DEFAULT_IDLE_S`
  (7500 s, 2 h 05 min). `PROJECT_FOLD_IDLE_S`, when set, overrides every one of these (a manual lever).
  And, when the prompt of the turn's last model call was larger than `PROJECT_FOLD_CEILING_TOKENS` (default 250000:
  a cached read of a long talk costs less than a fold in the middle of it, and OpenAI doubles its price above 272K), the ceiling fold at once, which never checks
  supersession.
- `$new` in the owner's project channel, and `$project off` before it unbinds (C2): a fold at once, keyed by the last
  allocated seq.

The knobs come in through the constructor: composition reads the two numbers once and passes the keep-alive's kill
switch as a function read at each turn (`project_setup.py`, REQ-ARCH-17 keeps environment reads out of services).
Every enqueue carries the fold's dispatch deadline and a dedup key per record, generation, trigger and seq. Nothing
here raises: a failed enqueue is logged at ERROR and the turn goes on (a fold that never runs loses nothing: the session
keeps growing).
"""
from typing import Callable, Optional

from ..domain.project_cache_schedule import cache_ttl_s, project_cache_schedule
from ..domain.project_fold_task_keys import FOLD_DEADLINE_S, FOLD_TASK, FoldTrigger, fold_dedup_key
from ..domain.project import ProjectTurn, RequestFrame, project_record_id
from ..ports.project_store_port import ProjectStorePort
from ..ports.task_queue import TaskQueue
from ..utils.logger import logger

DEFAULT_IDLE_S = 7500
DEFAULT_CEILING_TOKENS = 250_000


class ProjectFoldScheduler:
    """Raises the fold's triggers; see the module docstring."""

    def __init__(self, task_queue: TaskQueue, store: ProjectStorePort, *, idle_s: Optional[int] = None,
                 ceiling_tokens: int = DEFAULT_CEILING_TOKENS,
                 keepalive_enabled: Callable[[], bool] = lambda: True) -> None:
        """`idle_s`: the `PROJECT_FOLD_IDLE_S` override (None: the delay follows the cache schedule);
        `keepalive_enabled`: the cache keep-alive's kill switch, read at each owner turn."""
        self._queue = task_queue
        self._store = store
        self._idle_s = idle_s
        self._ceiling_tokens = ceiling_tokens
        self._keepalive_enabled = keepalive_enabled

    def idle_delay_s(self, frame: Optional[RequestFrame]) -> int:
        """The idle fold's delay after an owner turn whose stored request frame is `frame` (see the module docstring).
        The keep-alive pings exactly when its scheduler would start a chain: an interval, a generation, the switch
        on."""
        if self._idle_s is not None:
            return self._idle_s
        if frame is None or not frame.keepalive_s:
            return DEFAULT_IDLE_S
        pings = frame.generation is not None and self._keepalive_enabled()
        return project_cache_schedule(cache_ttl_s(frame.keepalive_s), frame.keepalive_s, pings).fold_offset_s

    async def after_owner_turn(self, user_id: str, slug: str, turn: ProjectTurn,
                               frame: Optional[RequestFrame] = None) -> None:
        """The idle fold of the stored owner turn, delayed by `idle_delay_s(frame)` (`frame`: the turn's stored
        request frame, None when none was stored), and the ceiling fold when its prompt was over the ceiling (no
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
        await self._enqueue(user_id, slug, generation, FoldTrigger.IDLE, seq, self.idle_delay_s(frame))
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
