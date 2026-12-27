"""The coaching kernel's run wiring (COACHING_PLATFORM_RFC §5.4, §5.7; P13): hooks 1 and 2 (the kernel's part, then
Learning's) and the engine's parts, built once after the project commands, since the kernel's status mirror writes
through their public Passport writer (`ProjectCommandService.passport_status_writer`; no commands, no workspace: no
mirror). `build_worker_tasks` builds the two `/worker` runners from the engine's parts (`DayTickTask`, `DayTask`)
with the task queue, the users, the projects and the notifier.

The types' own half is built first, once (`build_coaching_reads`), right after the container, whose workspace store it
needs, and before the `client/` root, its first reader: one mapping of each type's services, and the one programme
reader over it. The same mapping then reaches every part that asks a type for its facts or tells it of a write: that
reader (hook 1's summary and `client/`), the kernel's after-write dispatch and the engine's reader.

| `CoachingEngine` field | What it is |
|---|---|
| `registry`, `store` | the kernel's registry and store |
| `reader` | the fixed fact reader (`EngineReader`) over the types' fact providers |
| `settle`, `mirror` | the kernel's one `settle` and status mirror, shared with hook 1 (`coaching_setup.coaching_kernel`) |
| `gate` | the reminders gate (`ReminderGate.decide`, hook 4) |
| `write` | the kernel's one write, for what code itself records (a sent call's mark) |
| `fold_ends` | what ends a sitting nobody ended, when the fold asks for it (`FoldEnds`, §5.7) |
| `folds` | the halves of the types that write their records at the fold (`coaching_setup.coaching_folds`) |
| `deadline_seconds` | the tick's enqueue deadline: the REMINDER kind's (the day message is a reminder-kind run) |
| `plan_runs` | the plan run's queue (`PlanRunQueue`, §5.4.8), shared by hook 1, the plan check, the day task and its own runner; None without a task queue: the chat plans |
| `kept_texts` | the texts closed sittings keep until code gives them (`KeptTexts`, §5.4.9), shared by whoever writes one (the fold's end) and its own runner; None without a task queue: none is asked for |
| `talk_reads` | hook 10 and the queue of the talks read after their fold (`TalkReadQueue`, §5.7), shared by the fold, the reading's own runner, and the plan run's queue, which asks it whether a sitting is still to be read; None without a task queue: no talk is kept |
| `programmes` | the graph's one programme reader, for that runner |

The kernel's write service queues each pending plan check on the task queue (`PlanCheckQueue`, §5.3.6 item 2; no
queue: the check is written and nothing runs it); the `coaching_plan_check` runner is built from the engine's parts and
the checker's calls (`coaching_checker_setup`).

Dark while no type is registered: the tick answers at once and reads nothing, the day task posts nothing and the gate
reads and holds nothing (no project is a registered type's).
"""
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Any, Awaitable, Callable, Mapping, NamedTuple, Optional

from ..domain.coaching.extension.fold import TypeFold
from ..domain.coaching.extension.services import TypeServices
from ..domain.coaching.registry import CoachingRegistry
from ..domain.coaching.run import CoachingRun
from ..domain.coaching.write_call import WriteAnswer
from ..domain.coaching_types.learning.lesson_sheet import CallsOf
from ..domain.coaching_hooks import ProjectRunHooks, ReminderFireHook, joined_run_hooks
from ..domain.notification_kind import NotificationKind
from ..infrastructure.notification_sla import dispatch_deadline_s
from ..infrastructure.project_flags import talk_read_enabled
from ..ports.coaching_store_port import CoachingStorePort
from ..ports.user_repository import UserRepository
from ..ports.workspace_store_port import WorkspaceStorePort
from ..services.coaching.day_tick_task import Dispatch
from ..services.coaching.engine_reader import EngineReader
from ..services.coaching.fold_ends import FoldEnds
from ..services.coaching.kept_texts import KeptTexts
from ..services.coaching.mode_mirror import ModeMirror
from ..services.coaching.plan_check_queue import PlanCheckQueue
from ..services.coaching.plan_run_queue import PlanRunQueue
from ..services.coaching.programme_reader import ProgrammeReader
from ..services.coaching.reminder_gate import ReminderGate
from ..services.coaching.status_mirror import StatusMirror
from ..services.coaching.talk_read_queue import TalkReadQueue
from ..services.coaching_types.learning.words_ledger_service import WordsLedgerService
from ..services.project_command_service import ProjectCommandService
from .coaching_setup import (ServicesDeps, build_coaching_services, build_words_ledger, coaching_folds, coaching_kernel,
                             learning_lessons, learning_run_hooks)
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
    write: Callable[[CoachingRun, Mapping[str, Any]], Awaitable[WriteAnswer]]      # what code itself records
    plan_runs: Optional[PlanRunQueue] = None
    kept_texts: Optional[KeptTexts] = None
    folds: Mapping[str, TypeFold] = field(default_factory=dict)
    fold_ends: Optional[FoldEnds] = None
    talk_reads: Optional[TalkReadQueue] = None
    programmes: Optional[ProgrammeReader] = None


class CoachingReads(NamedTuple):
    """The types' services by package id and the one programme reader over them, shared by `client/` and hook 1, and the
    types' halves of the fold. `words`: the one words ledger, which `learner_record` and Learning's half of the fold write by
    (None: no workspace)."""

    services: Mapping[str, TypeServices]
    reader: ProgrammeReader
    folds: Mapping[str, TypeFold] = MappingProxyType({})
    words: Optional[WordsLedgerService] = None


def build_coaching_reads(basis: ProjectBasis, workspace_store: Optional[WorkspaceStorePort]) -> CoachingReads:
    """The types' services from the host ports, then the reader (module docstring); nothing is read."""
    words = build_words_ledger(workspace_store, basis.registry_guard)
    deps = ServicesDeps(basis.store, workspace_store, basis.registry_guard,
                        ModeMirror(basis.store, basis.coaching_store).mirror, words)
    services = build_coaching_services(deps)
    return CoachingReads(services, ProgrammeReader(basis.coaching_store, basis.coaching_registry, services),
                         coaching_folds(basis.coaching_registry, replace(deps, services=services, records=basis.coaching_store)), words)


class CoachingWiring(NamedTuple):
    """Hooks 1 and 2 for Smart, and the engine's parts for the worker tasks."""

    run_hooks: ProjectRunHooks
    engine: CoachingEngine


def build_coaching_wiring(basis: ProjectBasis, reads: CoachingReads, projects: Projects,
                          users: UserRepository, commands: Optional[ProjectCommandService],
                          task_queue: Optional[Dispatch] = None, calls: Optional[CallsOf] = None) -> CoachingWiring:
    """The run hooks and the engine over the shared `reads` (module docstring). `calls`: how the calls of a course's lessons
    stand (`tutor_call_setup.build_kept_calls`)."""
    registry, store = basis.coaching_registry, basis.coaching_store
    deadline = dispatch_deadline_s(NotificationKind.REMINDER)       # the day message and the plan run are such runs
    talk_reads = TalkReadQueue(task_queue, store, registry, reads.folds, talk_read_enabled) if task_queue is not None else None
    plan_runs = PlanRunQueue(task_queue, store, deadline, unread=talk_reads.unread) if task_queue is not None and talk_reads is not None else None
    kept_texts = KeptTexts(task_queue, store) if task_queue is not None else None
    kernel = coaching_kernel(registry, store, reads.services, reads.reader,
                             passport_writer=commands.passport_status_writer if commands is not None else None,
                             on_check=PlanCheckQueue(task_queue).enqueue if task_queue is not None else None,
                             plan_ahead=plan_runs.start if plan_runs is not None else None,
                             plan_held=plan_runs.held if plan_runs is not None else None)
    learning = learning_run_hooks(reads.words, projects.tutor_binding,
                                  learning_lessons(registry, kernel.sittings), calls)
    hooks = joined_run_hooks(kernel.hooks, learning)
    engine = CoachingEngine(registry=registry, store=store, reader=EngineReader(store, registry, reads.services),
                            settle=kernel.settle, mirror=kernel.mirror,
                            gate=ReminderGate(projects.store, users, store, registry).decide,
                            deadline_seconds=deadline, write=kernel.write, plan_runs=plan_runs, kept_texts=kept_texts,
                            folds=reads.folds, programmes=reads.reader,
                            talk_reads=talk_reads,
                            fold_ends=FoldEnds(store, kernel.sittings, kept_texts.keep if kept_texts is not None else None))
    return CoachingWiring(hooks, engine)
