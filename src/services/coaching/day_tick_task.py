"""The `coaching_day_tick` `/worker` task (COACHING_PLATFORM_RFC §5.4.1): the hourly fan-out that claims each
programme's client day and enqueues one `coaching_day` task for it.

Run by the scheduler job `alek-bot-dev-coaching-day` (`22 * * * *`). With no registered coaching type it answers at
once and reads nothing. Otherwise, for every active user (read fresh: a lock that landed
since the list is honoured; the payload names no user, so the `/worker` blueprint cannot check one, and the task does)
with an account, and each of their projects whose type is a registered coaching type and which is neither closed nor
unbound (ruling 15: no workroom, no day run):
1. reads `availability` (one projection read); a programme with no `window` part has no day run (the client's window
   is when the day fires; with none set there is no time to fire it, as the learning clock skipped one);
2. the client day of the tick (their zone, `day.cutoff_hour`) fires once the tick is at or past that day's window
   start (`client_day.window_start`); before it, nothing, and nothing from the day's latest hour on
   (`client_day.message_until`): the day then passes with no message;
3. leaves a day unspent while something holds its message (`day_hold.py`: a sitting of today still open, the client in
   the talk): nothing is claimed, and the next tick of the same client day looks again;
   Before that, a text a closed sitting keeps and whose look was lost gets another (`KeptTexts.look_again`), so only in
   the hours of the day; a failure there is logged and the day goes on;
4. claims the day forward-only (`claim_day`, one transaction): a day already claimed, or one before the last claimed
   day, is refused and nothing more happens, so the claim, not the tick's timing, makes the day run once; a tick that
   fails or a claim released by a failed enqueue is taken by the next tick of the same client day;
5. enqueues `coaching_day` with the payload `{user_id, account_id, slug, day}` under the dedup key
   `coaching_day:<user>:<slug>:<day>`, from the claim's second attempt on with `:<attempt>` after it: the queue holds a
   name for about an hour after its task ran, which would swallow the second look of a day the task gave back. The
   claim, never the name, keeps two tasks of one day from posting twice;
   a failed enqueue moves the claim `claimed → released`, and so does an enqueue the queue answers with no task (the
   name is taken, see `_programme`), so a later tick enqueues again.
Before any of this, and for the programmes and the users it passes over too (closed, unbound, locked), the turns a type kept
to read after a fold are looked after (`talks`, `talk_keeper.py`): nothing else would delete those of a task that was lost.
A failure of one programme is logged and the others go on. Answers the counts, 200.

Public interface:
    DayTickTask(users, projects, store, registry, dispatch, deadline_seconds, clock, kept_texts, talks)
    __call__(payload, headers) -> (counts, 200)
"""
from datetime import date, datetime, time, timezone
from typing import Any, Callable, Dict, Optional, Protocol, Tuple

from ...domain.coaching.client_day import client_day, message_until, window_start
from ...domain.coaching.day_hold import holds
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


class LooksAgain(Protocol):
    async def look_again(self, user_id: str, slug: str, day: date) -> None: ...


class KeepsTalks(Protocol):
    async def sweep(self, user_id: str, project: Project) -> None: ...


def day_dedup_key(user_id: str, slug: str, day: str, attempt: int = 1) -> str:
    return f"{DAY_TASK}:{user_id}:{slug}:{day}" + (f":{attempt}" if attempt > 1 else "")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class DayTickTask:
    def __init__(self, users: UserRepository, projects: ProjectStorePort, store: CoachingStorePort,
                 registry: CoachingRegistry, dispatch: Dispatch, deadline_seconds: int,
                 clock: Callable[[], datetime] = _utc_now, kept_texts: Optional[LooksAgain] = None,
                 talks: Optional[KeepsTalks] = None) -> None:
        self._users = users
        self._projects = projects
        self._store = store
        self._registry = registry
        self._dispatch = dispatch
        self._deadline_seconds = deadline_seconds
        self._clock = clock
        self._kept_texts = kept_texts
        self._talks = talks

    async def __call__(self, payload: Dict[str, Any], headers: Dict[str, Any]) -> Tuple[Dict[str, Any], int]:
        if not self._registry.descriptors():
            return {"skipped": "no_coaching_type"}, 200
        now = self._clock()
        counts = {"programmes": 0, "enqueued": 0, "claimed_before": 0, "not_yet": 0, "too_late": 0, "no_window": 0,
                  "held": 0, "name_taken": 0, "failed": 0}
        for listed in await self._users.list_users():
            user = await self._users.get_user(listed.user_id)      # fresh: the lock may have landed since the list
            await self._look_after_talks(listed.user_id)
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

    async def _look_after_talks(self, user_id: str) -> None:
        """Every coaching project of the user's; what fails is the next tick's, and never the day's."""
        if self._talks is None:
            return
        try:
            projects = [p for p in await self._projects.list_projects(user_id) if self._registry.is_coaching(p.template)]
        except Exception as e:
            logger.error("[CoachingTick] %s kept turns not looked after: %s: %s", user_id[:8], type(e).__name__, e)
            return
        for project in projects:
            try:
                await self._talks.sweep(user_id, project)
            except Exception as e:
                logger.error("[CoachingTick] %s:%s kept turns not looked after: %s: %s", user_id[:8], project.slug,
                             type(e).__name__, e, exc_info=True)

    async def _programme(self, user: UserProfile, project: Project, now: datetime) -> str:
        who = f"{user.user_id[:8]}:{project.slug}"
        switches = self._registry.entry(project.template).switches
        cutoff = switches.day_cutoff_hour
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
        if now >= message_until(day, window, zone, switches.day_latest_hour, cutoff):
            return "too_late"
        if self._kept_texts is not None:
            try:
                await self._kept_texts.look_again(user.user_id, project.slug, day)
            except Exception as e:
                logger.error("[CoachingTick] %s: kept texts not looked after: %s: %s", who, type(e).__name__, e, exc_info=True)
        held = holds(day, now, project.session.last_owner_turn_started_at,
                     (await self._store.open_sittings(user.user_id, project.slug)).records, switches.day_quiet_minutes)
        if held is not None:
            logger.info("[CoachingTick] %s: day %s waits, %s", who, day.isoformat(), held.value)
            return "held"
        claim = await self._store.claim_day(user.user_id, project.slug, day, now,
                                            task=day_dedup_key(user.user_id, project.slug, day.isoformat()))
        if claim is None:
            return "claimed_before"
        key = day_dedup_key(user.user_id, project.slug, day.isoformat(), claim.attempt)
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
            # The queue already holds this attempt's name: an enqueue it repeated on its own. Release, so a later tick
            # enqueues the next attempt; a task still queued finds the claim released and posts nothing, so the day
            # posts at most once whichever runs.
            logger.warning("[CoachingTick] %s: the day %s's task name is taken; released for a later tick", who,
                           day.isoformat())
            await self._store.mark_day(user.user_id, project.slug, day, ClaimState.CLAIMED, ClaimState.RELEASED)
            return "name_taken"
        logger.info("[CoachingTick] %s: day %s enqueued (attempt %d)", who, day.isoformat(), claim.attempt)
        return "enqueued"
