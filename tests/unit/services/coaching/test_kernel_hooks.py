"""The kernel's hook implementations before any kernel part lands (COACHING_PLATFORM_RFC §5.7, §13.1 row P3): each of
the six answers exactly what the host's no-op default answers, so injecting it changes nothing."""
from datetime import datetime, timezone

import pytest

from src.domain import coaching_hooks as hooks
from src.domain.agent_note import AgentNote
from src.domain.coaching_hooks import LifecycleEvent, ProjectRef, ProjectRun
from src.services.coaching.kernel_hooks import KernelHooks

AT = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
PROJECT = ProjectRef(user_id="usr-1", slug="herb-bed", template="goal")
NOTE = AgentNote(note_id="n1", user_id="usr-1", text="water the plants", instruction="Remind the user.",
                 created_at=AT, due=AT, project_slug="herb-bed")
KERNEL = KernelHooks()


@pytest.mark.parametrize("kernel, default, args", [
    (KERNEL.run_start, hooks.no_run_start, (PROJECT, ProjectRun(origin="chat"))),
    (KERNEL.reminder_fire, hooks.run_every_reminder, (NOTE, AT)),
    (KERNEL.lifecycle, hooks.no_lifecycle, (PROJECT, LifecycleEvent.CREATED)),
    (KERNEL.lifecycle, hooks.no_lifecycle, (PROJECT, LifecycleEvent.CLOSED)),
    (KERNEL.lifecycle, hooks.no_lifecycle, (PROJECT, LifecycleEvent.REOPENED)),
    (KERNEL.feed, hooks.no_feed, (PROJECT, "call")),
])
async def test_an_awaited_hook_answers_as_the_hosts_default(kernel, default, args):
    assert await kernel(*args) == await default(*args)


def test_a_plain_hook_answers_as_the_hosts_default():
    assert KERNEL.project_tools(PROJECT) == hooks.no_project_tools(PROJECT) == ()
    assert KERNEL.read_roots() == hooks.no_read_roots() == ()
