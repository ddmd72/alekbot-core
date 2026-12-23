"""The plan checker's queue (COACHING_PLATFORM_RFC §5.3.6 item 2): the write service's `on_check`. One `/worker` task
per `plan_check` status record the checker is to run (`pending`, or the coach's `retry`), enqueued after that record's
commit. The task names the record, so what it does is decided by the log alone (`check_run.due`): the dedup key only
spares a second delivery of the same record while the queue still holds its name.

**A frame's first programme plan waits a few minutes** (`FIRST_UNIT_WAIT_S`): the coach plans the first unit right after
it, in the same turn, and that unit runs under this check. A checker started at once would read before the unit is
saved, and nobody would read it later. The unit is taught meanwhile either way.

Public interface:
    PLAN_CHECK_TASK, CHECK_DEADLINE_S, FIRST_UNIT_WAIT_S, check_dedup_key(user_id, slug, record_id)
    PlanCheckQueue(dispatch)
    enqueue(run, record)            raises when the queue refuses (the write service logs it, the write stands)
"""
from ...domain.coaching.names import PlanCheckStatus
from ...domain.coaching.plan_check import FIRST_PLAN, held_milestones
from ...domain.coaching.records import ValueRecord
from ...domain.coaching.run import CoachingRun
from ...utils.logger import logger
from .day_tick_task import Dispatch

PLAN_CHECK_TASK = "coaching_plan_check"
CHECK_DEADLINE_S = 1800         # the Cloud Tasks maximum and the main service's Cloud Run `--timeout`, as the fold's
FIRST_UNIT_WAIT_S = 240         # longer than one turn that writes both plans takes


def check_dedup_key(user_id: str, slug: str, record_id: str) -> str:
    return f"{PLAN_CHECK_TASK}:{user_id}:{slug}:{record_id}"


class PlanCheckQueue:
    def __init__(self, dispatch: Dispatch) -> None:
        self._dispatch = dispatch

    async def enqueue(self, run: CoachingRun, record: ValueRecord) -> None:
        check = record.envelope.id
        first = record.fields.get("status") == PlanCheckStatus.PENDING.value and FIRST_PLAN in held_milestones(record)
        name = await self._dispatch.enqueue_worker_task(
            "coaching_plan_check", {"user_id": run.user_id, "slug": run.slug, "check": check},
            delay_seconds=FIRST_UNIT_WAIT_S if first else 0, deadline_seconds=CHECK_DEADLINE_S, dedup_key=check_dedup_key(run.user_id, run.slug, check))
        logger.info("[CoachingPlanCheck] %s:%s %s of %s %s", run.user_id[:8], run.slug, check,
                    record.fields.get("plan"), "queued" if name else "already queued")
