"""The read of the plan check's log (COACHING_PLATFORM_RFC §5.3.6): what every rule of the check's cycle runs over
(`plan_check.CheckLog`), read the same way by a coach write before its commit (`write_reads.py`) and by the checker's
task (`plan_check_task.py`): the projection's check (its id is compared again inside the commit), the history of
`plan_check`, the saved plan versions and the history of both kinds' value in force. Never on a run's path (§5.2.5): a
write that needs it and the background task read it.

Public interface:
    oldest_first(records) -> tuple of value records
    read_check_log(store, user_id, slug, descriptor, plans) -> (CheckLog, id of the check in force)
"""
from typing import Any, Iterable, Optional, Tuple

from ...domain.coaching.descriptor import TypeDescriptor
from ...domain.coaching.names import PLAN_CHECK_ATTR, PROGRAMME_PLAN, UNIT_PLAN_ATTR
from ...domain.coaching.plan_check import CheckLog
from ...domain.coaching.projection import DocName
from ...domain.coaching.records import PlanRecord, ValueRecord
from ...ports.coaching_store_port import CoachingStorePort


def oldest_first(records: Any) -> Tuple[ValueRecord, ...]:
    return tuple(r for r in reversed(records) if isinstance(r, ValueRecord))


async def read_check_log(store: CoachingStorePort, user_id: str, slug: str, descriptor: TypeDescriptor,
                         plans: Iterable[PlanRecord]) -> Tuple[CheckLog, Optional[str]]:
    read = await store.read_projection(user_id, slug, (PLAN_CHECK_ATTR,))
    value = read.docs[DocName(PLAN_CHECK_ATTR)].value()
    forced = {}
    for kind in (PROGRAMME_PLAN, UNIT_PLAN_ATTR):
        forced[kind] = oldest_first((await store.history(user_id, slug, kind)).records)
    history = (await store.history(user_id, slug, PLAN_CHECK_ATTR)).records
    log = CheckLog(descriptor, oldest_first(history), {p.envelope.id: p for p in plans}, forced)
    return log, value.envelope.id if value is not None else None
