"""Who asks for the plan run, a run of the coach's own that makes the next plan while the client is away
(COACHING_PLATFORM_RFC §5.4.8; what is due: `domain/coaching/plan_due.py`; the mark: `plan_run.py`). One `/worker` task
per trigger; whether anything is planned is decided by the records the task reads.

| Trigger | When |
|---|---|
| a chat or another run of the programme (`KernelRunHooks`) | at its end, when a plan was due at its start and no run was under way, or it wrote `bound_for` or a `replan_trigger` |
| the plan check (`PlanCheckTask`) | it has written its findings |
| the fold (`plan_after_cut`, `composition/coaching_engine_setup.py`) | after its cut, when a sitting of the folded talk was one the programme plan waited for |
| the day task (`before_day`) | the net for what the others lost: it asks before the day's message is made, which then waits for the plan |

`start` queues nothing while the client has a sitting open (the run that ends it asks again), while a run is under way
and for a need whose runs failed (then the chat plans). It writes the mark `waiting` first, in a transaction, so two
triggers at once make one task, and takes it back when the queue refuses. A trigger that comes again over its own `waiting`
mark queues again: a process that died between the two left no task, and if it did, the task's name keeps it single. It never raises: a plan nobody asked for is
asked for by the next trigger, and the run that asks goes on.

**The programme plan rests on what a finished sitting showed** (`held`): while one is still to be read (`UnreadSittings`), which the
fold of its talk does, it is not made, neither by the run nor by a chat. The fold asks again once it has cut (`after_fold`), whatever
its reading came to. A sitting is waited for on its own day and the next, so where no fold comes the next trigger after that makes the
plan. Every other plan is made at once.

Public interface:
    PLAN_RUN_TASK, PLAN_WAIT_S, LOOK_WAIT_S, run_dedup_key(user_id, slug, key, look)
    held_open(sittings) -> bool
    PlanRunQueue(dispatch, store, deadline_seconds, clock, unread)              `unread` None: nothing is read
    start(user_id, slug, key, cause="", delay_seconds=PLAN_WAIT_S) -> bool      whether a task was queued
    held(user_id, slug, package, generation, day, due, begins=0) -> bool        whether `due` waits for a reading; a failed read raises
    after_fold(user_id, slug, package, generation, day, begins) -> bool         the plan that waited for the talk of `generation`, now cut
    look_again(user_id, slug, key, look)                                        raises when the queue refuses
    before_day(user_id, slug, facts, descriptor) -> bool                        whether the day's message waits for a run
"""
from datetime import date, datetime, timezone
from typing import Awaitable, Callable, Iterable, Optional

from ...domain.coaching.descriptor import TypeDescriptor
from ...domain.coaching.facts import Facts
from ...domain.coaching.plan_due import PlanDue, PlanNeed, plan_due
from ...domain.coaching.plan_run import PlanRunMark, RunState, left, queued, taken, under_way
from ...domain.coaching.records import SittingRecord
from ...ports.coaching_store_port import CoachingStorePort
from ...utils.logger import logger
from .day_tick_task import Dispatch

PLAN_RUN_TASK = "coaching_plan_run"
PLAN_WAIT_S = 60                # the reply goes out and its turn is stored before the run reads them
LOOK_WAIT_S = 30                # between two looks at a talk that is going on
_DAY_KEY = "day:"               # how the key of a run the day task asked for begins
# (user, slug, package, the session's generation, the client day, its first own turn) -> whether a sitting is still to be read
Unread = Callable[[str, str, str, int, date, int], Awaitable[bool]]


def run_dedup_key(user_id: str, slug: str, key: str, look: int = 1) -> str:
    return f"{PLAN_RUN_TASK}:{user_id}:{slug}:{key}" + (f":{look}" if look > 1 else "")


def held_open(sittings: Iterable[SittingRecord]) -> bool:
    """Whether the client sits with the coach: a sitting is open that somebody opened or planned."""
    return any(not s.by_code_alone for s in sittings)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class PlanRunQueue:
    def __init__(self, dispatch: Dispatch, store: CoachingStorePort, deadline_seconds: int,
                 clock: Callable[[], datetime] = _utc_now, unread: Optional[Unread] = None) -> None:
        self._dispatch = dispatch
        self._store = store
        self._deadline_seconds = deadline_seconds
        self._clock = clock
        self._unread = unread

    async def start(self, user_id: str, slug: str, key: str, cause: str = "", delay_seconds: int = PLAN_WAIT_S) -> bool:
        who, again = f"{user_id[:8]}:{slug}", False

        def waits(mark: Optional[PlanRunMark]) -> Optional[PlanRunMark]:
            nonlocal again
            again = mark is not None and mark.task == key and mark.state == RunState.WAITING.value
            return queued(mark, self._clock(), key, cause)

        try:
            if held_open((await self._store.open_sittings(user_id, slug)).records):
                logger.info("[CoachingPlanRun] %s: not queued, a sitting is open", who)
                return False
            if await self._store.move_plan_run(user_id, slug, waits) is None:
                logger.info("[CoachingPlanRun] %s: not queued, one is under way or this need's runs failed", who)
                return False
        except Exception as e:
            logger.error("[CoachingPlanRun] %s: not queued: %s: %s", who, type(e).__name__, e, exc_info=True)
            return False
        try:
            name = await self._enqueue(user_id, slug, key, 1, delay_seconds)
        except Exception as e:
            logger.error("[CoachingPlanRun] %s: the queue refused it: %s: %s", who, type(e).__name__, e, exc_info=True)
            name, again = None, False
        if name is None and not again:  # refused, or the name is taken: nothing of this trigger's will run
            await self._take_back(user_id, slug, key)
        return name is not None

    async def held(self, user_id: str, slug: str, package: str, generation: int, day: date, due: PlanDue,
                   begins: int = 0) -> bool:
        return (due.need is PlanNeed.MAP and self._unread is not None
                and await self._unread(user_id, slug, package, generation, day, begins))

    async def after_fold(self, user_id: str, slug: str, package: str, generation: int, day: date, begins: int = 0) -> bool:
        """Only where one waited: a trigger with no cause would have a need whose runs failed planned for anew at every fold. A failed read raises."""
        if self._unread is None or not await self._unread(user_id, slug, package, generation, day, begins):
            return False
        return await self.start(user_id, slug, f"fold:{generation}")

    async def look_again(self, user_id: str, slug: str, key: str, look: int) -> None:
        """The task's next look, while the client is in the talk; the mark counts from now."""
        if await self._store.move_plan_run(user_id, slug, lambda mark: taken(
                mark, self._clock(), key, state=RunState.WAITING)) is None:
            return                      # another task's run is under way
        await self._enqueue(user_id, slug, key, look, LOOK_WAIT_S)

    async def before_day(self, user_id: str, slug: str, facts: Facts, descriptor: TypeDescriptor) -> bool:
        """The day's message waits for a run under way, and once for one asked for here: when that one came to nothing by
        the next tick, another is asked for and the message goes out beside it."""
        due = plan_due(facts, descriptor)
        if due is None:
            return False
        try:
            mark = await self._store.plan_run(user_id, slug)
            if under_way(mark, self._clock()):
                return True
        except Exception as e:          # the day's message goes out as it would without a plan run
            logger.error("[CoachingPlanRun] %s:%s: the mark is not read: %s: %s", user_id[:8], slug,
                         type(e).__name__, e)
            return False
        waited = mark is not None and mark.task.startswith(_DAY_KEY) and mark.cause == due.cause
        started = await self.start(user_id, slug, f"{_DAY_KEY}{self._clock().isoformat()}", due.cause, delay_seconds=0)
        return started and not waited

    async def _enqueue(self, user_id: str, slug: str, key: str, look: int, delay_seconds: int) -> object:
        name = await self._dispatch.enqueue_worker_task(
            "coaching_plan_run", {"user_id": user_id, "slug": slug, "key": key, "look": look},
            delay_seconds=delay_seconds, deadline_seconds=self._deadline_seconds,
            dedup_key=run_dedup_key(user_id, slug, key, look))
        logger.info("[CoachingPlanRun] %s:%s: look %d %s", user_id[:8], slug, look, "queued" if name else "already queued")
        return name

    async def _take_back(self, user_id: str, slug: str, key: str) -> None:
        try:
            await self._store.move_plan_run(user_id, slug, lambda mark: left(mark, self._clock(), key, RunState.DONE))
        except Exception as e:          # the mark lapses by itself
            logger.error("[CoachingPlanRun] %s:%s: the mark is not taken back: %s: %s", user_id[:8], slug,
                         type(e).__name__, e)
