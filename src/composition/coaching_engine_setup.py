"""The coaching kernel's engine parts (COACHING_PLATFORM_RFC §5.4, P13): what the day task and the reminders gate are
built from, over the kernel's store and registry; `build_worker_tasks` builds the two `/worker` runners from them
(`DayTickTask`, `DayTask`) with the task queue, the users, the projects and the notifier. The status mirror writes
through the project commands' public Passport writer (`ProjectCommandService.passport_status_writer`; None without a
workspace: no mirror).

| Field | What it is |
|---|---|
| `registry`, `store` | the kernel's registry and store |
| `reader` | the fixed fact reader (`EngineReader`) over the types' fact providers |
| `settle` | the sitting service's `settle` (`coaching_setup.coaching_settle`) |
| `mirror` | the status mirror, or None |
| `gate` | the reminders gate (`ReminderGate.decide`, hook 4) |

Dark while no type is registered: the tick answers at once and reads nothing, the day task posts nothing and the gate
holds nothing (no project is a registered type's).
"""
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Mapping, Optional

from ..domain.coaching.extension.services import TypeServices
from ..domain.coaching.registry import CoachingRegistry
from ..domain.coaching.run import CoachingRun
from ..domain.coaching_hooks import ReminderFireHook
from ..ports.coaching_store_port import CoachingStorePort
from ..ports.project_store_port import ProjectStorePort
from ..ports.user_repository import UserRepository
from ..services.coaching.engine_reader import EngineReader
from ..services.coaching.reminder_gate import ReminderGate
from ..services.coaching.status_mirror import PassportWriter, StatusMirror
from .coaching_setup import coaching_settle


@dataclass(frozen=True)
class CoachingEngine:
    registry: CoachingRegistry
    store: CoachingStorePort
    reader: EngineReader
    settle: Callable[[CoachingRun], Awaitable[Any]]
    mirror: Optional[StatusMirror]
    gate: ReminderFireHook


def build_coaching_engine(registry: CoachingRegistry, store: CoachingStorePort, *, users: UserRepository,
                          projects: ProjectStorePort, passport_writer: Optional[PassportWriter],
                          services: Optional[Mapping[str, TypeServices]] = None) -> CoachingEngine:
    """The engine's parts (module docstring)."""
    return CoachingEngine(
        registry=registry, store=store, reader=EngineReader(store, registry, services),
        settle=coaching_settle(registry, store, services),
        mirror=StatusMirror(passport_writer, store, registry) if passport_writer is not None else None,
        gate=ReminderGate(projects, users, store, registry).decide)
