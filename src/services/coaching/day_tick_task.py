"""The `coaching_day_tick` `/worker` task (COACHING_PLATFORM_RFC §5.4.1): the hourly fan-out that claims each
programme's client day and enqueues one `coaching_day` task for it.

Run by the scheduler job `alek-bot-dev-coaching-day` (`22 * * * *`). With no registered coaching type it answers at
once and reads nothing (the platform ships dark). Otherwise, for every active user (read fresh: a lock that landed
since the list is honoured; the payload names no user, so the `/worker` blueprint cannot check one, and the task does)
with an account, and each of their projects whose type is a registered coaching type and which is neither closed nor
unbound (ruling 15: no workroom, no day run):
1. reads `availability` (one projection read); a programme with no `window` part has no day run (the client's window
   is when the day fires; with none set there is no time to fire it, as the learning clock skipped one);
2. the client day of the tick (their zone, `day.cutoff_hour`) fires once the tick is at or past that day's window
   start (`client_day.window_start`); before it, nothing;
3. claims the day forward-only (`claim_day`, one transaction): a day already claimed, or one before the last claimed
   day, is refused and nothing more happens, so the claim, not the tick's timing, makes the day run once; a tick that
   fails or a claim released by a failed enqueue is taken by the next tick of the same client day;
4. enqueues `coaching_day` with the payload `{user_id, account_id, slug, day}` under the dedup key
   `coaching_day:<user>:<slug>:<day>` (a queue call that errored after creating the task cannot yield a second one);
   a failed enqueue moves the claim `claimed → released`, and so does an enqueue the queue answers with no task (the
   name is taken: an earlier attempt's task, see `_programme`), so a later tick enqueues again once the name is free.
A failure of one programme is logged and the others go on. Answers the counts, 200.

Public interface:
    DayTickTask(users, projects, store, registry, dispatch, deadline_seconds, clock)
    __call__(payload, headers) -> (counts, 200)
"""
from datetime import datetime, time, timezone
from typing import Any, Callable, Dict, Optional, Protocol, Tuple

from ...domain.coaching.client_day import client_day, window_start
from ...domain.coaching.names import AVAILABILITY, ClaimState
from ...domain.coaching.projection import DocName
from ...domain.coaching.registry import CoachingRegistry
from ...domain.project import Project
from ...domain.user import UserProfile
from ...ports.coaching_store_port import CoachingStorePort
from ...ports.project_store_port import ProjectStorePort
from ...ports.user_repository import UserRepository
from ...utils.logger import logger

DAY_TASK = "coaching_day"
WINDOW_PART = "window"


class Dispatch(Protocol):
    async def enqueue_worker_task(self, task_type: str, payload: Dict[str, Any], delay_seconds: int = 0,
                                  deadline_seconds: Optional[int] = None,
                                  dedup_key: Optional[str] = None) -> Optional[str]: ...


def day_dedup_key(user_id: str, slug: str, day: str) -> str:
    return f"{DAY_TASK}:{user_id}:{slug}:{day}"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class DayTickTask:
    def __init__(self, users: UserRepository, projects: ProjectStorePort, store: CoachingStorePort,
                 registry: CoachingRegistry, dispatch: Dispatch, deadline_seconds: int,
                 clock: Callable[[], datetime] = _utc_now) -> None:
        self._users = users
        self._projects = projects
        self._store = store
        self._registry = registry
        self._dispatch = dispatch
        self._deadline_seconds = deadline_seconds
        self._clock = clock

    async def __call__(self, payload: Dict[str, Any], headers: Dict[str, Any]) -> Tuple[Dict[str, Any], int]:
        if not self._registry.descriptors():
            return {"skipped": "no_coaching_type"}, 200
        now = self._clock()
        counts = {"programmes": 0, "enqueued": 0, "claimed_before": 0, "not_yet": 0, "no_window": 0, "name_taken": 0,
                  "failed": 0}
        for listed in await self._users.list_users():
            user = await self._users.get_user(listed.user_id)      # fresh: the lock may have landed since the list
            if user is None or not user.is_active or not user.account_id:
                continue
            for project in await self._projects.list_projects(user.user_id):
                if (not self._registry.is_coaching(project.template) or project.archived is not None
                        or not project.bound_channel):
                    continue
                counts["programmes"] += 1
                try:
                    outcome = await self._programme(user, project, now)
                except Exception as e:
                    outcome = "failed"
                    logger.error("[CoachingTick] %s:%s failed: %s: %s", user.user_id[:8], project.slug,
                                 type(e).__name__, e, exc_info=True)
                counts[outcome] += 1
        logger.info("[CoachingTick] pass %s", counts)
        return counts, 200

    async def _programme(self, user: UserProfile, project: Project, now: datetime) -> str:
        who = f"{user.user_id[:8]}:{project.slug}"
        cutoff = self._registry.entry(project.template).switches.day_cutoff_hour
        read = await self._store.read_projection(user.user_id, project.slug, (AVAILABILITY,))
        doc = read.docs.get(DocName(AVAILABILITY))
        value = doc.value(WINDOW_PART) if doc is not None else None
        window = value.fields.get("value") if value is not None else None
        if not isinstance(window, time):
            return "no_window"
        zone = user.config.timezone
        day = client_day(now, zone, cutoff)
        if now < window_start(day, window, zone, cutoff):
            return "not_yet"
        key = day_dedup_key(user.user_id, project.slug, day.isoformat())
        claim = await self._store.claim_day(user.user_id, project.slug, day, now, task=key)
        if claim is None:
            return "claimed_before"
        try:
            name = await self._dispatch.enqueue_worker_task(
                "coaching_day",
                {"user_id": user.user_id, "account_id": user.account_id, "slug": project.slug,
                 "day": day.isoformat()},
                deadline_seconds=self._deadline_seconds, dedup_key=key)
        except Exception as e:
            logger.error("[CoachingTick] %s: the day %s was claimed but not enqueued: %s: %s", who, day.isoformat(),
                         type(e).__name__, e, exc_info=True)
            await self._store.mark_day(user.user_id, project.slug, day, ClaimState.CLAIMED, ClaimState.RELEASED)
            return "failed"
        if name is None:
            # The queue already holds the name (it dedupes a name for about an hour after its task ran): the task of
            # an earlier attempt, which found the claim released and did nothing, or one still queued. Release again,
            # so a later tick re-enqueues once the name is free; a task still queued finds the claim released and
            # posts nothing, so the day posts at most once whichever runs.
            logger.warning("[CoachingTick] %s: the day %s's task name is taken; released for a later tick", who,
                           day.isoformat())
            await self._store.mark_day(user.user_id, project.slug, day, ClaimState.CLAIMED, ClaimState.RELEASED)
            return "name_taken"
        logger.info("[CoachingTick] %s: day %s enqueued (attempt %d)", who, day.isoformat(), claim.attempt)
        return "enqueued"
