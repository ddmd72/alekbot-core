"""The kernel's implementations of the six host hooks (COACHING_PLATFORM_RFC §5.7; the signatures and answer shapes
are `src/domain/coaching_hooks.py`).

Composition injects each method alone into the one host service that calls it. Until the kernel's parts land (the
pages and the summary, the engine and the gate, the root at creation) and a type is registered, every hook answers as
a host built without the kernel: nothing for a run, no tool, no read-only root of its own (the `client/` root comes
with the pages), every reminder fires, every lifecycle event goes on, nothing to feed a call. Each method keeps its
hook's signature, so the hosts and their tests never change when an answer does.
"""
from datetime import datetime
from typing import Any, Mapping, Optional, Tuple

from ...domain.agent_note import AgentNote
from ...domain.coaching_hooks import (
    NO_RUN_START,
    Feed,
    GateAnswer,
    LifecycleEvent,
    ProjectRef,
    ProjectRun,
    ReadRoot,
    RunStart,
)


class KernelHooks:
    """The six hooks, one method each (module docstring)."""

    async def run_start(self, project: ProjectRef, run: ProjectRun) -> RunStart:
        """Hook 1: the run's summary, cards, return gap and handlers. No kernel part yet: nothing."""
        return NO_RUN_START

    def project_tools(self, project: ProjectRef) -> Tuple[Mapping[str, Any], ...]:
        """Hook 2: the coaching tool's and the type's declarations. No type registered: none."""
        return ()

    def read_roots(self) -> Tuple[ReadRoot, ...]:
        """Hook 3: the kernel's read-only roots. The `client/` root comes with the pages: none yet."""
        return ()

    async def reminder_fire(self, note: AgentNote, now: datetime) -> GateAnswer:
        """Hook 4: the reminders gate. No programme exists: every fire runs."""
        return GateAnswer.RUN

    async def lifecycle(self, project: ProjectRef, event: LifecycleEvent) -> bool:
        """Hook 5: a project created, closed or reopened. No programme root to write or require: go on."""
        return True

    async def feed(self, project: ProjectRef, name: str) -> Optional[Feed]:
        """Hook 6: the type's named render for a call. No type registered: nothing."""
        return None
