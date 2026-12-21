"""The host seam of the coaching platform (COACHING_PLATFORM_RFC §4, §5.7): the hooks' callable signatures, their
answer shapes and their no-op defaults. Pure: stdlib and domain.

The host knows the kernel only through this module: outside composition, the kernel, the type packages and the tests,
a file imports from the kernel nothing else (the coaching wall, rule 6). Each hook is one callable, injected alone into
the one host service that calls it. Every hook here has a no-op default that answers as the host did before the seam,
so a host service built without the kernel behaves as it always has.

| # | Hook (alias) | Host call site | Answer |
|---|---|---|---|
| 3 | `read_roots()` (`ReadRootsHook`) | `WorkspaceService._dispatch` | the read-only roots (`ReadRoot`) |
| 4 | `reminder_fire(note, now)` (`ReminderFireHook`) | `ExecuteReminderTask`, before `notify` | `GateAnswer` |

The other hooks (1 `run_start` and 2 `project_tools` for Smart, 5 `lifecycle` for project commands, 6 `feed` for the
voice call setup) land here with the PR that gives each its host call site (RFC §13.1, P8), and the day run's origin
with the day task (P13). The kernel's implementations land when composition first injects a kernel answer.

This module holds the seam's shapes on purpose (one concept: the host seam), waiving the one-public-class rule (RFC
§4.1).

Public interface:
    ReadRoot(folder, tree)                        one read-only root of the workspace (hook 3)
    GateAnswer                                    RUN | HOLD (hook 4)
    ReadRootsHook, ReminderFireHook               the signatures
    no_read_roots, run_every_reminder             the no-op defaults
    with_read_root(roots, root) -> ReadRootsHook  `roots` with `root` served first, in place of one of its folder
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Awaitable, Callable, Tuple

from .agent_note import AgentNote
from .playbook import Playbook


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


ReadRootsHook = Callable[[], Tuple[ReadRoot, ...]]
ReminderFireHook = Callable[[AgentNote, datetime], Awaitable[GateAnswer]]


def no_read_roots() -> Tuple[ReadRoot, ...]:
    """Hook 3 without the kernel and without the playbook pilot: no read-only root."""
    return ()


async def run_every_reminder(note: AgentNote, now: datetime) -> GateAnswer:
    """Hook 4 without the kernel: every reminder fires."""
    return GateAnswer.RUN


def with_read_root(roots: ReadRootsHook, root: ReadRoot) -> ReadRootsHook:
    """`roots` with `root` served first; a root of `roots` under the same folder gives way to it."""

    def read_roots() -> Tuple[ReadRoot, ...]:
        return (root, *(r for r in roots() if r.folder != root.folder))

    return read_roots
