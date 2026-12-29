"""The `coaching_plan_run` `/worker` task (COACHING_PLATFORM_RFC §5.4.8): a run of the coach's own that makes the
programme's next plan while the client is away. Queued by `PlanRunQueue`. The `/worker` blueprint refuses an inactive
user for a payload that names one; the task reads the user fresh too.

1. **Whether it runs**, over the records as they are now. Nothing (200) while no coaching type is registered, for a
   locked user, a project that is no longer an open coaching programme with a channel, one with no root, when no plan is
   due (the chat made it, a pause began), while the client has a sitting open (the run that ends it asks again), and
   while another task's run is under way. None of these costs a model call.
   A programme plan that waits for a finished sitting to be read (`PlanRunQueue.held`) is not made either: the task ends and leaves the
   mark `done` over that need, by which the day task knows that it has asked (`before_day`).
2. **A talk that is going on.** While a message of the client's is being answered, the task looks again `LOOK_WAIT_S`
   later (`MAX_LOOKS` looks, then it runs all the same: a turn that died is taken for one going on for half an hour).
3. **The run**, under the mark `running`: `notify` with `post=False`, so nothing is sent and no turn is stored, origin
   `COACHING_PLAN_RUN_ORIGIN`, the event naming what is due. Each delivery is a turn of its own (its id): what an earlier
   one wrote stands in the records it reads, and is not taken for its own.
4. **What came of it** is read from the records, never from the answer. Nothing due any more: `done`. Still due: 503, and
   the queue delivers again (every part written stands, so the next try does the rest); the `MAX_RUN_DELIVERIES`-th leaves
   the mark `failed` over that need and answers 200, and from there the chat plans, as it does with no run under way. A
   sitting that opened meanwhile ends it `done`.
5. A store that cannot be read or written answers 500, and the queue delivers again. The tries are the queue's deliveries,
   those of a failed store among them, so a task never pays for more than `MAX_RUN_DELIVERIES` runs: a later delivery only
   reads what the last one left, and leaves the mark as that one would have.

Public interface:
    MAX_RUN_DELIVERIES, MAX_LOOKS
    PlanRunTask(users, projects, store, registry, queue, notify, ensure_agents, clock)
    __call__(payload, headers) -> (answer, status)
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, Mapping, Optional, Tuple, Union

from ...domain.cloud_task_delivery import CloudTaskDelivery
from ...domain.coaching.breaks import registered_break_kinds, spans_of
from ...domain.coaching.client_day import client_day
from ...domain.coaching.descriptor import TypeDescriptor
from ...domain.coaching.facts import Facts
from ...domain.coaching.names import PAUSES
from ...domain.coaching.plan_due import DUE_ATTRIBUTES, PlanDue, plan_due
from ...domain.coaching.plan_run import RunState, left, taken
from ...domain.coaching.plan_run_texts import PLAN_FRAME, plan_event
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching_hooks import COACHING_PLAN_RUN_ORIGIN
from ...domain.notification_kind import NotificationKind
from ...domain.notify_result import NotifyResult, is_empty_answer
from ...domain.turn_event import TurnEvent
from ...domain.project import Project
from ...ports.coaching_store_port import CoachingStorePort
from ...ports.project_store_port import ProjectStorePort
from ...ports.user_repository import UserRepository
from ...utils.logger import logger
from .plan_run_queue import PlanRunQueue, held_open

# Deliveries that may each pay for a run; the last one gives the need back to the chat (the plan check's number).
MAX_RUN_DELIVERIES = 3
MAX_LOOKS = 5
# An owner turn that started this long ago and was never stored no longer holds the run back (the fold's number,
# `project_fold_task_keys.OWNER_TURN_STALE`).
TURN_STALE = timedelta(minutes=30)
ORIGIN_DETAIL = COACHING_PLAN_RUN_ORIGIN.removeprefix("background:")
Answer = Tuple[Dict[str, Any], int]
Notify = Callable[..., Awaitable[NotifyResult]]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class _Run:
    """One run to make: whose it is, the task's key, and the programme it reads."""

    user_id: str
    slug: str
    key: str
    account_id: str
    descriptor: TypeDescriptor
    zone: str
    cutoff: int
    due: PlanDue

    @property
    def who(self) -> str:
        return f"{self.user_id[:8]}:{self.slug}"


class PlanRunTask:
    def __init__(self, users: UserRepository, projects: ProjectStorePort, store: CoachingStorePort,
                 registry: CoachingRegistry, queue: PlanRunQueue, notify: Notify,
                 ensure_agents: Callable[[str], Awaitable[Any]], clock: Callable[[], datetime] = _utc_now) -> None:
        self._users = users
        self._projects = projects
        self._store = store
        self._registry = registry
        self._queue = queue
        self._notify = notify
        self._ensure_agents = ensure_agents
        self._clock = clock

    async def __call__(self, payload: Dict[str, Any], headers: Mapping[str, Any]) -> Answer:
        try:
            user_id, slug, key = str(payload["user_id"]), str(payload["slug"]), str(payload["key"])
            look = int(payload.get("look") or 1)
        except (KeyError, ValueError) as e:
            logger.error("[CoachingPlanRun] malformed payload: %s: %s", type(e).__name__, e)
            return {"error": "malformed payload"}, 400
        if not self._registry.descriptors():
            return {"skipped": "no_coaching_type"}, 200
        delivery = CloudTaskDelivery.from_headers({str(k): str(v) for k, v in headers.items()})
        tries = (delivery.retry_count if delivery is not None and delivery.retry_count is not None else 0) + 1
        try:
            run = await self._ready(user_id, slug, key, look)
            if isinstance(run, str):
                logger.info("[CoachingPlanRun] %s:%s nothing done (%s)", user_id[:8], slug, run)
                await self._leave(user_id, slug, key, RunState.DONE)
                return {"skipped": run}, 200
            if isinstance(run, dict):
                return run, 200
            if tries <= MAX_RUN_DELIVERIES:
                await self._made(run, tries)
            return await self._came_of(run, tries)
        except Exception as e:          # the store: the queue delivers again
            logger.error("[CoachingPlanRun] %s:%s not run: %s: %s", user_id[:8], slug, type(e).__name__, e, exc_info=True)
            return {"error": "store_failed"}, 500

    # ------------------------------------------------------------------------- whether it runs

    async def _ready(self, user_id: str, slug: str, key: str, look: int) -> Union[_Run, str, Dict[str, Any]]:
        """The run to make; why there is none; or the answer when it is not made now: the client is in the talk, or
        a sitting it rests on is still to be read."""
        user = await self._users.get_user(user_id)
        if user is None or not user.is_active:
            return "user_inactive"
        project = await self._projects.get_project(user_id, slug)
        if (project is None or not self._registry.is_coaching(project.template) or project.archived is not None
                or not project.bound_channel):
            return "not_a_running_programme"
        if await self._store.read_root(user_id, slug) is None:
            return "no_programme"
        if held_open((await self._store.open_sittings(user_id, slug)).records):
            return "sitting_open"
        entry = self._registry.entry(project.template)
        zone, cutoff = user.config.timezone, entry.switches.day_cutoff_hour
        due = await self._due(user_id, slug, entry.descriptor, zone, cutoff)
        if due is None:
            return "nothing_due"
        now = self._clock()
        day = client_day(now, zone, cutoff)

        async def held(seen: Project) -> bool:
            return await self._queue.held(user_id, slug, seen.template, seen.session.generation, day, due, seen.session.active_from_seq)
        if await held(project):
            logger.info("[CoachingPlanRun] %s:%s the map waits: a finished sitting is still to be read", user_id[:8], slug)
            await self._leave(user_id, slug, key, RunState.DONE, due.cause)
            now_at = await self._projects.get_project(user_id, slug)
            if now_at is not None and not await held(now_at):   # folded since the look above: the mark still stood, so its ask was refused
                await self._queue.start(user_id, slug, f"after:{key}", due.cause)
            return {"waits": "a sitting is still to be read"}
        if look < MAX_LOOKS and project.session.owner_turn_in_progress(now, TURN_STALE):
            await self._queue.look_again(user_id, slug, key, look + 1)
            return {"waits": "the client is in the talk"}
        if await self._store.move_plan_run(user_id, slug, lambda mark: taken(mark, now, key, due.cause)) is None:
            return "under_way"
        return _Run(user_id, slug, key, user.account_id or "", entry.descriptor, zone, cutoff, due)

    async def _due(self, user_id: str, slug: str, descriptor: TypeDescriptor, zone: str,
                   cutoff: int) -> Optional[PlanDue]:
        read = await self._store.read_projection(user_id, slug, DUE_ATTRIBUTES)
        values = {name.attribute: tuple(doc.values) for name, doc in read.docs.items()}
        facts = Facts(day=client_day(self._clock(), zone, cutoff), values=values,
                      spans=spans_of(values.get(PAUSES, ()), registered_break_kinds(descriptor.vocabulary)))
        return plan_due(facts, descriptor)

    # ------------------------------------------------------------------------- the run

    async def _made(self, run: _Run, tries: int) -> None:
        """The coach's run; whatever stops it, the records say what it wrote."""
        header, lines = plan_event(run.due.need)
        logger.info("[CoachingPlanRun] %s: %s due, run %d of %d", run.who, run.due.need.value, tries, MAX_RUN_DELIVERIES)
        try:
            await self._ensure_agents(run.user_id)
            result = await self._notify(
                user_id=run.user_id, account_id=run.account_id, system_alert=PLAN_FRAME, kind=NotificationKind.REMINDER,
                agent_id_override=f"smart_response_agent_{run.user_id}", suppress_transient_retry=True,
                origin_detail=ORIGIN_DETAIL, project_slug=run.slug, framing_suffix="",
                turn_event=TurnEvent(header, lines), turn_id=f"{ORIGIN_DETAIL}:{run.key}:{tries}", post=False)
            ended = "silent" if is_empty_answer(result) else f"{result.agent_status.value} {result.error or ''}".rstrip()
            logger.info("[CoachingPlanRun] %s: the run ended %s", run.who, ended)
        except Exception as e:
            logger.error("[CoachingPlanRun] %s: the run failed: %s: %s", run.who, type(e).__name__, e, exc_info=True)

    async def _came_of(self, run: _Run, tries: int) -> Answer:
        due = await self._due(run.user_id, run.slug, run.descriptor, run.zone, run.cutoff)
        if due is None:
            await self._leave(run.user_id, run.slug, run.key, RunState.DONE)
            logger.info("[CoachingPlanRun] %s: planned (%s)", run.who, run.due.need.value)
            return {"planned": run.due.need.value}, 200
        if held_open((await self._store.open_sittings(run.user_id, run.slug)).records):
            await self._leave(run.user_id, run.slug, run.key, RunState.DONE)
            logger.info("[CoachingPlanRun] %s: %s still due, a sitting opened meanwhile", run.who, due.need.value)
            return {"left": "sitting_open"}, 200
        logger.warning("[CoachingPlanRun] %s: %s still due after run %d of %d", run.who, due.need.value, tries,
                       MAX_RUN_DELIVERIES)
        if tries < MAX_RUN_DELIVERIES:
            await self._leave(run.user_id, run.slug, run.key, RunState.WAITING, due.cause)
            return {"error": "still_due"}, 503
        await self._leave(run.user_id, run.slug, run.key, RunState.FAILED, due.cause)
        return {"failed": tries}, 200

    async def _leave(self, user_id: str, slug: str, key: str, state: RunState, cause: str = "") -> None:
        await self._store.move_plan_run(user_id, slug, lambda mark: left(mark, self._clock(), key, state, cause))
