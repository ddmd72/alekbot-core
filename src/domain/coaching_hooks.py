"""The host seam of the coaching platform (COACHING_PLATFORM_RFC §4, §5.7): the six hooks' callable signatures, their
answer shapes, their no-op defaults and the run origin of a programme's day message. Pure: stdlib and domain.

The host knows the kernel only through this module: outside composition, the kernel, the type packages and the tests,
a file imports from the kernel nothing else (the coaching wall, rule 6). Each hook is one callable, injected alone into
the one host service that calls it; the kernel's implementations are `services/coaching/kernel_hooks.py`. Every hook
here has a no-op default that answers as the host did before the seam, so a host service built without the kernel
behaves as it always has.

| # | Hook (alias) | Host call site | Answer |
|---|---|---|---|
| 1 | `run_start(project, run)` (`RunStartHook`) | Smart, before the prompt is built | `RunStart` |
| 2 | `project_tools(project)` (`ProjectToolsHook`) | Smart, the generation's tool list | tool declarations |
| 3 | `read_roots()` (`ReadRootsHook`) | `WorkspaceService._dispatch` | the read-only roots (`ReadRoot`) |
| 4 | `reminder_fire(note, now)` (`ReminderFireHook`) | `ExecuteReminderTask`, before `notify` | `GateAnswer` |
| 5 | `lifecycle(project, event)` (`LifecycleHook`) | `ProjectCommandService`: create, close, reopen | go on or not |
| 6 | `feed(project, name)` (`FeedHook`) | the voice call setup | `Feed`, or None |

Hooks 3 and 4 are taken by their host services now; hooks 1, 2, 5 and 6 are defined here and reach their hosts with
the last host rows of the cleanup (RFC §13.1, P8). A hook's project is a `ProjectRef` (who, which project, its type),
never the host's own project record, so every host builds it from what it holds.

This module holds the seam's shapes on purpose (one concept: the host seam), waiving the one-public-class rule (RFC
§4.1).

Public interface:
    COACHING_DAY_RUN_ORIGIN                       the run origin of a programme's day message
    ProjectRef(user_id, slug, template)           the project a hook is asked about
    ProjectRun(origin, visible_skills)            the run hook 1 starts: its origin, the skill names in this generation
    RunStart(summary, cards, return_gap_days, handlers)   hook 1's answer; NO_RUN_START
    ReadRoot(folder, tree)                        one read-only root of the workspace (hook 3)
    GateAnswer                                    RUN | HOLD (hook 4)
    LifecycleEvent                                CREATED | CLOSED | REOPENED (hook 5)
    Feed(block, opening, call_local_tools)        hook 6's answer
    RunStartHook, ProjectToolsHook, ReadRootsHook, ReminderFireHook, LifecycleHook, FeedHook   the signatures
    no_run_start, no_project_tools, no_read_roots, run_every_reminder, no_lifecycle, no_feed  the no-op defaults
    with_read_root(roots, root) -> ReadRootsHook  `roots` with `root` served first, in place of one of its folder
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from types import MappingProxyType
from typing import Any, Awaitable, Callable, FrozenSet, Mapping, Optional, Tuple

from .agent_note import AgentNote
from .call_local_tool import CallLocalTool
from .call_opening import CallOpening
from .code_signal import CodeSignal
from .llm import ToolCall
from .playbook import Playbook

# The run a programme's day message starts (`notify(..., origin_detail="coaching_day")`, RFC §5.4.1 step 5); a write
# in such a run is refused (RFC §5.3.1).
COACHING_DAY_RUN_ORIGIN = "background:coaching_day"


@dataclass(frozen=True)
class ProjectRef:
    """The project a hook is asked about: its owner, its slug and its type (the record's `template`, a package id)."""

    user_id: str
    slug: str
    template: str


@dataclass(frozen=True)
class ProjectRun:
    """The run hook 1 starts: who started it (the run origin the host labels it with) and the names of the skills whose
    bodies this generation's history already holds (RFC §5.3.7 point 4)."""

    origin: str
    visible_skills: FrozenSet[str] = frozenset()


# A tool handler the kernel binds to one run: the host's local-tool contract, with the result left to the host's type.
RunToolHandler = Callable[[ToolCall], Awaitable[Any]]


@dataclass(frozen=True)
class RunStart:
    """Hook 1's answer (RFC §5.3.4, §5.3.7): the summary part placed at the end of the run's last user message ("" for
    none), the code signals whose cards the playbook pilot ranks (`cards`), the days after which the owner counts as
    returning (`return_gap_days`; None: the host's own measure) and the type's tool handlers bound to this run, by
    tool name."""

    summary: str = ""
    cards: Tuple[CodeSignal, ...] = ()
    return_gap_days: Optional[int] = None
    handlers: Mapping[str, RunToolHandler] = field(default_factory=lambda: MappingProxyType({}))


# A run of no coaching project: nothing placed, nothing ranked, the host's return measure, no handler.
NO_RUN_START = RunStart()


@dataclass(frozen=True)
class ReadRoot:
    """One read-only top-level root the workspace serves beside the account's files (RFC §5.3.3, §5.7 hook 3): its
    folder, with its trailing slash (`playbook/`), and the tree of files it serves. `view` and `grep` read it; every
    other command naming one of its paths is refused."""

    folder: str
    tree: Playbook


class GateAnswer(str, Enum):
    """Hook 4's answer for one reminder fire (RFC §5.4.7): run it, or hold it (the fire ends silent, stamped as
    delivered)."""

    RUN = "run"
    HOLD = "hold"


class LifecycleEvent(str, Enum):
    """What happened to a project, told to hook 5 (RFC §5.7 row 5)."""

    CREATED = "created"
    CLOSED = "closed"
    REOPENED = "reopened"


@dataclass(frozen=True)
class Feed:
    """Hook 6's answer, the type's named render for a call (RFC §5.7 row 6): the block appended to the call's
    instructions, the opening the call-kind record keeps (None: none) and the call-local tools with their data."""

    block: str
    opening: Optional[CallOpening] = None
    call_local_tools: Tuple[CallLocalTool, ...] = ()


RunStartHook = Callable[[ProjectRef, ProjectRun], Awaitable[RunStart]]
ProjectToolsHook = Callable[[ProjectRef], Tuple[Mapping[str, Any], ...]]
ReadRootsHook = Callable[[], Tuple[ReadRoot, ...]]
ReminderFireHook = Callable[[AgentNote, datetime], Awaitable[GateAnswer]]
# True: the host goes on; False: the kernel refuses the event (a reopen of a coaching project with no programme root).
LifecycleHook = Callable[[ProjectRef, LifecycleEvent], Awaitable[bool]]
FeedHook = Callable[[ProjectRef, str], Awaitable[Optional[Feed]]]


async def no_run_start(project: ProjectRef, run: ProjectRun) -> RunStart:
    """Hook 1 without the kernel: nothing for the run."""
    return NO_RUN_START


def no_project_tools(project: ProjectRef) -> Tuple[Mapping[str, Any], ...]:
    """Hook 2 without the kernel: no tool declared."""
    return ()


def no_read_roots() -> Tuple[ReadRoot, ...]:
    """Hook 3 without the kernel and without the playbook pilot: no read-only root."""
    return ()


async def run_every_reminder(note: AgentNote, now: datetime) -> GateAnswer:
    """Hook 4 without the kernel: every reminder fires."""
    return GateAnswer.RUN


async def no_lifecycle(project: ProjectRef, event: LifecycleEvent) -> bool:
    """Hook 5 without the kernel: nothing is written, nothing refused."""
    return True


async def no_feed(project: ProjectRef, name: str) -> Optional[Feed]:
    """Hook 6 without the kernel: nothing to feed the call."""
    return None


def with_read_root(roots: ReadRootsHook, root: ReadRoot) -> ReadRootsHook:
    """`roots` with `root` served first; a root of `roots` under the same folder gives way to it."""

    def read_roots() -> Tuple[ReadRoot, ...]:
        return (root, *(r for r in roots() if r.folder != root.folder))

    return read_roots
