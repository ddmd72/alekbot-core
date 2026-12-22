"""The run's project: the project whose work an execution is, held for that execution (decisions
`project_workspace_gate.md`, `workspace_cases_root.md`; PROJECT_INBOX_RFC §4.2).

The workspace's path gate (`workspace.parse_workspace_path`) needs to know which project a run belongs to. That is a
property of the execution, not of one call: every reader of a `workspace:` ref (the workspace tool, `open_file`, a
delegation's prefetched `file_ref`, a generator's reference image, a skill draft's `from_file`, a task's attached file)
runs inside some execution, so the binding is set once where an execution starts and read only where the rule is
applied (`WorkspaceService`, `FileConversionService._read_workspace`). A new reader needs nothing. A run bound to a
project reads and writes only that project's folder `projects/<slug>/`; a run of no project reads everything and writes
no project's folder.

Set by `BaseAgent.process` for every agent execution, from its message context, and by `AgentWorkerHandler` around a
queued task's prefetch and run. The value is `project_room` of the context: the slug of `history_session_id` when it is a
project session of the run's user, else `project_run_slug`, which `notify` sets for a project's own reminder. Code-set,
never a model's word.

A `ContextVar`, as the billing ledger and the project spend tag are (`billing.py`, `project_spend.py`): a Task copies
the context at creation, so concurrent executions never see each other's value; `reset` on exit is load-bearing, so an
execution awaited inline never leaves its project on the caller. An outer project is kept: an execution inside a
project's run (a delegated specialist) stays bound to it and cannot unbind itself.

**The run's zone** rides the same way (`run_zone_scope`, `current_run_zone`): the owner's profile zone, set by Smart
around its tool loop, so a reader that dates by the client's day (the coaching `client/` pages, COACHING_PLATFORM_RFC
§5.4.1) dates as the run's summary does; None when no run set one (the reader falls back to UTC).
"""
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Iterator, Mapping, Optional

from .project_inbox_sending import project_room

_RUN_PROJECT: ContextVar[Optional[str]] = ContextVar("run_project", default=None)
_RUN_ZONE: ContextVar[Optional[str]] = ContextVar("run_zone", default=None)


def current_run_project() -> Optional[str]:
    """The slug of the project the current execution belongs to; None for a run of no project."""
    return _RUN_PROJECT.get()


@contextmanager
def run_project_scope(slug: Optional[str]) -> Iterator[Optional[str]]:
    """Make `slug` the run's project for the block, unless one is current already (the outer is kept). Yields the
    project in force; resets on exit."""
    current = _RUN_PROJECT.get()
    if current is not None or slug is None:
        yield current
        return
    token = _RUN_PROJECT.set(slug)
    try:
        yield slug
    finally:
        _RUN_PROJECT.reset(token)


def run_project_of(context: Mapping[str, Any]) -> Optional[str]:
    """The project an execution with this message context belongs to (module docstring); None without a user."""
    user_id = context.get("user_id")
    return project_room(context, user_id) if isinstance(user_id, str) and user_id else None


def current_run_zone() -> Optional[str]:
    """The IANA zone of the owner the current execution runs for; None when no run set one."""
    return _RUN_ZONE.get()


@contextmanager
def run_zone_scope(zone: Optional[str]) -> Iterator[Optional[str]]:
    """Make `zone` the run's zone for the block, unless one is current already (the outer is kept, as the project
    is). Yields the zone in force; resets on exit."""
    current = _RUN_ZONE.get()
    if current is not None or not zone:
        yield current
        return
    token = _RUN_ZONE.set(zone)
    try:
        yield zone
    finally:
        _RUN_ZONE.reset(token)
