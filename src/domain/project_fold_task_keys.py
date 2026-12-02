"""The project fold's `/worker` task (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.5): its type, payload, Cloud Tasks dedup
key, dispatch deadline and the numbers its runner and its enqueuer share.

The key names the project record, the generation, the trigger and the owner turn it was raised at: an idle and a
ceiling fold of one turn are two tasks (the ceiling never checks supersession), and a retried enqueue of one trigger at
one turn is one task. A key dedupes only while its task is queued or running and for about an hour after
(`decisions/worker_task_dedup.md`); correctness never rests on it (the cut is compare-and-set on the generation).
"""
from datetime import timedelta
from enum import Enum
from typing import Any, Dict, Final

FOLD_TASK: Final[str] = "project_fold"
# The Cloud Tasks maximum and the main service's Cloud Run `--timeout`: a fold may run two agent calls.
FOLD_DEADLINE_S: Final[int] = 1800
FOLD_ORIGIN: Final[str] = "background:project_fold"   # the workspace origin of every file the fold writes
# An owner turn that started this long ago and was never stored no longer holds back an idle fold.
OWNER_TURN_STALE: Final[timedelta] = timedelta(minutes=30)
# Deliveries that may each pay for an agent call; the last one answers `failed` (200) instead of asking for a retry.
MAX_FOLD_DELIVERIES: Final[int] = 3
# The log lines one path's re-applied computation may add (a quarantine found by a conflict recompute).
MAX_PATH_EXTRA_LOG_BYTES: Final[int] = 256 * 1024


class FoldTrigger(str, Enum):
    """What raised the fold (§5.5 Triggers): the owner's quiet, the prompt size, `$new`, `$project off`."""
    IDLE = "idle"
    CEILING = "ceiling"
    NEW = "new"
    UNBIND = "unbind"


def fold_payload(user_id: str, slug: str, generation: int, trigger: FoldTrigger, seq: int) -> Dict[str, Any]:
    """The body of a fold task besides its type."""
    return {"user_id": user_id, "slug": slug, "generation": generation, "trigger": trigger.value, "seq": seq}


def fold_dedup_key(record_id: str, generation: int, trigger: FoldTrigger, seq: int) -> str:
    """`"{record_id}:{generation}:{trigger}:{seq}"` (§5.5)."""
    return f"{record_id}:{generation}:{trigger.value}:{seq}"
