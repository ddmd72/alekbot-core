"""The parts of the reading of a folded talk (COACHING_PLATFORM_RFC §5.7, hook 10) that `build_worker_tasks` gives two runners: the
hourly tick, which looks after the kept turns whether or not anybody reads them, and the `coaching_talk_read` task. They share
one keeper."""
from dataclasses import dataclass
from typing import Optional

from ..ports.project_store_port import ProjectStorePort
from ..services.coaching.talk_keeper import TalkKeeper
from ..services.coaching.talk_read_task import AskModel, TalkCalls
from .coaching_engine_setup import CoachingEngine
from .project_fold_setup import ProjectFold, archive_text


@dataclass(frozen=True)
class TalkReads:
    """`keeper`: who deletes the kept turns; None without the engine or the projects. `calls`: what the reading task calls; None
    when it cannot be built: no model to ask, no fold, no task queue."""

    keeper: Optional[TalkKeeper] = None
    calls: Optional[TalkCalls] = None


def build_talk_reads(coaching: Optional[CoachingEngine], projects: Optional[ProjectStorePort], fold: Optional[ProjectFold],
                     reader: Optional[AskModel]) -> TalkReads:
    if coaching is None or projects is None:
        return TalkReads()
    keeper = TalkKeeper(coaching.store, projects, coaching.registry, plan_runs=coaching.plan_runs)
    if reader is None or fold is None or coaching.talk_reads is None or coaching.programmes is None:
        return TalkReads(keeper)
    return TalkReads(keeper, TalkCalls(ask=reader, archive=archive_text(fold.files), write=fold.side.writes))
