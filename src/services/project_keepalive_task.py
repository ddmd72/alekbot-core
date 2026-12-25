"""The `project_keepalive` `/worker` task: one ping of a project's prompt cache
(docs/04_solution_strategy/decisions/project_cache_keepalive.md).

Public interface:
    ProjectKeepaliveTask(store, users, long_turns, scheduler, run_ping)
        __call__(payload, headers) -> (body, status)        # a WorkerTask
    RunPing = (user_id, account_id, slug, seq, generation) -> AgentResponse   # result: the call's `UsageMetadata`

A ping reads the cached prefix the next owner turn will read, so its lifetime starts again (`ProjectKeepaliveAgent`
builds the request). It is worth sending only while that turn would still read the same prefix, so every delivery
first checks, in this order, and sends nothing (200, one `[ProjectKeepalive]` INFO line naming why) when:
- the kill switch is off (`disabled`);
- the chain's deadline has passed (`past_deadline`);
- the user is unknown, inactive or without an account (`user_inactive`; the `/worker` route refuses a locked user
  before this, the profile is read fresh here too, as every entry point does);
- the project is gone (`no_project`), closed (`archived`) or has no channel (`unbound`);
- the session was cut since (`stale_generation`: a fold ran, the system prompt changed);
- a later owner turn is stored or under way (`superseded`: it scheduled its own chain);
- a long turn of the user runs (`long_turn_active`: the next turn offers `cancel_long_turn`, so its tools differ);
- the frame is not this turn's (a later turn the talk may go on from left its own), or the project's provider or model changed since (`stale_frame`, decided by the
  agent with no call; `no_project` when the agent found the project gone).
Otherwise it sends ONE ping. A ping that failed (`failed`) or that read less than it wrote or sent uncached
(`missed`: the prefix was gone or no longer matches) ends the chain: a ping that misses writes the whole prefix, and a
chain of them would cost more than it saves. After a hit the next ping is enqueued at the same interval when it still
falls before the deadline (`ProjectKeepaliveScheduler.next_ping`).

Deliveries. Every outcome answers 200 (a malformed body 400): a failed ping is not retried, the chain just ends, and the
next owner turn starts a new one. The task name is deterministic per turn and ping index, so a redelivered ping
does not enqueue its successor twice; a name dedupes only for about an hour (`decisions/worker_task_dedup.md`), and a
late redelivery past that costs one more cache read at most per ping index, because the deadline and the stored owner
turn bound the chain whatever a name does. Nothing is stored or delivered: the answer is discarded.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, Tuple

from ..domain.agent import AgentResponse, AgentStatus
from ..domain.llm import UsageMetadata
from ..domain.project_fold_task_keys import OWNER_TURN_STALE
from ..domain.project_keepalive import (
    KEEPALIVE_NO_PROJECT,
    KeepalivePing,
    KeepaliveStatus,
    is_cache_miss,
)
from ..ports.long_turn_registry import LongTurnRegistry
from ..ports.project_store_port import ProjectStorePort
from ..ports.user_repository import UserRepository
from ..utils.logger import logger

if TYPE_CHECKING:
    from .project_keepalive_scheduler import ProjectKeepaliveScheduler

RunPing = Callable[[str, str, str, int, int], Awaitable[AgentResponse]]


def _now() -> datetime:
    return datetime.now(timezone.utc)


class ProjectKeepaliveTask:
    """Runs one ping; a `WorkerTask`. See the module docstring."""

    def __init__(self, *, store: ProjectStorePort, users: UserRepository, long_turns: LongTurnRegistry,
                 scheduler: "ProjectKeepaliveScheduler", run_ping: RunPing) -> None:
        self._store = store
        self._users = users
        self._long_turns = long_turns
        self._scheduler = scheduler
        self._run_ping = run_ping

    async def __call__(self, payload: Dict[str, Any], headers: Dict[str, Any]) -> Tuple[Dict[str, Any], int]:
        """400 for a malformed payload; else 200 with the status. A store or registry error raises (Cloud Tasks
        retries the delivery; nothing was sent)."""
        ping = KeepalivePing.from_payload(payload)
        if ping is None:
            logger.warning("[ProjectKeepalive] malformed payload refused")
            return {"error": "malformed project_keepalive payload"}, 400
        status, usage, chained = await self._run(ping)
        logger.info(
            "[ProjectKeepalive] user=%s slug=%s gen=%d seq=%d ping=%d provider=%s status=%s read=%d written=%d "
            "uncached=%d next=%s", ping.user_id[:8], ping.slug, ping.generation, ping.seq, ping.ping, ping.provider,
            status.value, usage.cache_read_tokens, usage.cache_creation_tokens, usage.prompt_tokens,
            "yes" if chained else "no")
        return {"status": status.value}, 200

    async def _run(self, ping: KeepalivePing) -> Tuple[KeepaliveStatus, UsageMetadata, bool]:
        none = UsageMetadata()
        status, account_id = await self._precheck(ping)
        if status is not None:
            return status, none, False
        response = await self._run_ping(ping.user_id, account_id, ping.slug, ping.seq, ping.generation)
        if response.status != AgentStatus.SUCCESS:
            error = response.error or ""
            if error.startswith(KEEPALIVE_NO_PROJECT):
                return KeepaliveStatus.NO_PROJECT, none, False
            if error.startswith("keepalive_"):
                return KeepaliveStatus.STALE_FRAME, none, False
            logger.warning("[ProjectKeepalive] %s: ping %d failed: %s", ping.slug, ping.ping, error[:300])
            return KeepaliveStatus.FAILED, none, False
        usage = response.result if isinstance(response.result, UsageMetadata) else none
        if is_cache_miss(usage.cache_read_tokens, usage.cache_creation_tokens, usage.prompt_tokens):
            logger.warning("[ProjectKeepalive] %s: ping %d missed the cache (read=%d written=%d uncached=%d); the "
                           "chain ends", ping.slug, ping.ping, usage.cache_read_tokens, usage.cache_creation_tokens,
                           usage.prompt_tokens)
            return KeepaliveStatus.MISSED, usage, False
        return KeepaliveStatus.PINGED, usage, await self._scheduler.next_ping(ping)

    async def _precheck(self, ping: KeepalivePing) -> Tuple[KeepaliveStatus | None, str]:
        """Why this ping sends nothing (None: send it), and the account it is billed to."""
        if not self._scheduler.enabled():
            return KeepaliveStatus.DISABLED, ""
        now = _now()
        if ping.past_deadline(now):
            return KeepaliveStatus.PAST_DEADLINE, ""
        profile = await self._users.get_user(ping.user_id)
        if profile is None or not profile.is_active or not profile.account_id:
            return KeepaliveStatus.USER_INACTIVE, ""
        project = await self._store.get_project(ping.user_id, ping.slug)
        if project is None:
            return KeepaliveStatus.NO_PROJECT, ""
        if project.archived is not None:
            return KeepaliveStatus.ARCHIVED, ""
        if not project.bound_channel:
            return KeepaliveStatus.UNBOUND, ""
        state = project.session
        if state.generation != ping.generation:
            return KeepaliveStatus.STALE_GENERATION, ""
        if (state.last_owner_seq or 0) > ping.seq or state.owner_turn_in_progress(now, OWNER_TURN_STALE):
            return KeepaliveStatus.SUPERSEDED, ""
        if await self._long_turns.list_running(ping.user_id):
            return KeepaliveStatus.LONG_TURN_ACTIVE, ""
        return None, profile.account_id
