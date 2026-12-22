"""The coaching kernel's run wiring (COACHING_PLATFORM_RFC §5.4, §5.7; P13): hooks 1 and 2 (the kernel's part, then
Learning's) and the engine's parts, built once after the project commands, since the kernel's status mirror writes
through their public Passport writer (`ProjectCommandService.passport_status_writer`; no commands, no workspace: no
mirror). `build_worker_tasks` builds the two `/worker` runners from the engine's parts (`DayTickTask`, `DayTask`)
with the task queue, the users, the projects and the notifier.

| `CoachingEngine` field | What it is |
|---|---|
| `registry`, `store` | the kernel's registry and store |
| `reader` | the fixed fact reader (`EngineReader`) over the types' fact providers |
| `settle`, `mirror` | the kernel's one `settle` and status mirror, shared with hook 1 (`coaching_setup.coaching_kernel`) |
| `gate` | the reminders gate (`ReminderGate.decide`, hook 4) |
| `deadline_seconds` | the tick's enqueue deadline: the REMINDER kind's (the day message is a reminder-kind run) |

The kernel's write service queues each pending plan check on the task queue (`PlanCheckQueue`, §5.3.6 item 2; no
queue: the check is written and nothing runs it); the `coaching_plan_check` runner is built from the engine's parts and
the checker's calls (`coaching_checker_setup`).

Dark while no type is registered: the tick answers at once and reads nothing, the day task posts nothing and the gate
reads and holds nothing (no project is a registered type's).
"""
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, NamedTuple, Optional

from ..domain.coaching.registry import CoachingRegistry
from ..domain.coaching.run import CoachingRun
from ..domain.coaching_hooks import ProjectRunHooks, ReminderFireHook, joined_run_hooks
from ..domain.notification_kind import NotificationKind
from ..infrastructure.notification_sla import dispatch_deadline_s
from ..ports.coaching_store_port import CoachingStorePort
from ..ports.user_repository import UserRepository
from ..ports.workspace_store_port import WorkspaceStorePort
from ..services.coaching.day_tick_task import Dispatch
from ..services.coaching.engine_reader import EngineReader
from ..services.coaching.plan_check_queue import PlanCheckQueue
from ..services.coaching.reminder_gate import ReminderGate
from ..services.coaching.status_mirror import StatusMirror
from ..services.project_command_service import ProjectCommandService
from .coaching_setup import build_words_ledger, coaching_kernel, learning_run_hooks
from .project_setup import ProjectBasis, Projects


@dataclass(frozen=True)
class CoachingEngine:
    registry: CoachingRegistry
    store: CoachingStorePort
    reader: EngineReader
    settle: Callable[[CoachingRun], Awaitable[Any]]
    mirror: Optional[StatusMirror]
    gate: ReminderFireHook
    deadline_seconds: int


class CoachingWiring(NamedTuple):
    """Hooks 1 and 2 for Smart, and the engine's parts for the worker tasks."""

    run_hooks: ProjectRunHooks
    engine: CoachingEngine


def build_coaching_wiring(basis: ProjectBasis, projects: Projects, workspace_store: Optional[WorkspaceStorePort],
                          users: UserRepository, commands: Optional[ProjectCommandService],
                          task_queue: Optional[Dispatch] = None) -> CoachingWiring:
    """The run hooks and the engine (module docstring)."""
    registry, store = basis.coaching_registry, basis.coaching_store
    kernel = coaching_kernel(registry, store, reader=basis.coaching_reader,
                             passport_writer=commands.passport_status_writer if commands is not None else None,
                             on_check=PlanCheckQueue(task_queue).enqueue if task_queue is not None else None)
    hooks = joined_run_hooks(kernel.hooks, learning_run_hooks(build_words_ledger(workspace_store, basis.registry_guard),
                                                              projects.tutor_binding))
    engine = CoachingEngine(registry=registry, store=store, reader=EngineReader(store, registry), settle=kernel.settle,
                            mirror=kernel.mirror, gate=ReminderGate(projects.store, users, store, registry).decide,
                            deadline_seconds=dispatch_deadline_s(NotificationKind.REMINDER))
    return CoachingWiring(hooks, engine)
