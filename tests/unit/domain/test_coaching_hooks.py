"""The coaching host seam (COACHING_PLATFORM_RFC §5.7): hooks 3 and 4's no-op defaults answer as a host without the
kernel, a root is frozen, and `with_read_root` puts a root first in place of one of its folder."""
import dataclasses
from datetime import datetime, timezone

import pytest

from src.domain.agent_note import AgentNote
from src.domain.coaching_hooks import GateAnswer, ReadRoot, no_read_roots, run_every_reminder, with_read_root
from src.domain.playbook import Playbook, PlaybookFile
from src.domain.skill import sha256_text

AT = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)


def _tree(*paths: str) -> Playbook:
    return Playbook(files={p: PlaybookFile(path=p, text="x\n", sha256=sha256_text("x\n")) for p in paths}, updated=AT)


def _note() -> AgentNote:
    return AgentNote(note_id="n1", user_id="usr-1", text="water the plants", instruction="Remind the user.",
                     created_at=AT, due=AT, project_slug="herb-bed")


async def test_without_the_kernel_the_hooks_answer_as_the_host_did_before():
    assert no_read_roots() == ()
    assert await run_every_reminder(_note(), AT) is GateAnswer.RUN


def test_the_gate_answers_logged_names():
    assert [a.value for a in GateAnswer] == ["run", "hold"]


def test_a_root_is_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(ReadRoot("playbook/", _tree()), "folder", "other")


def test_a_root_added_comes_first_and_replaces_the_one_of_its_folder():
    old, new, other = (ReadRoot("playbook/", _tree("playbook/index.md")), ReadRoot("playbook/", _tree()),
                       ReadRoot("client/", _tree()))

    def roots():
        return (other, old)

    assert with_read_root(roots, new)() == (new, other)
    assert with_read_root(no_read_roots, new)() == (new,)


def test_the_roots_are_read_when_asked_not_when_joined():
    asked = []

    def roots():
        asked.append(1)
        return ()

    joined = with_read_root(roots, ReadRoot("playbook/", _tree()))
    assert asked == []
    joined()
    joined()
    assert asked == [1, 1]


async def test_a_raising_first_finish_does_not_skip_the_second_and_its_error_reaches_the_host():
    from src.domain.coaching_hooks import ProjectRunHooks, RunEnd, RunStart, joined_run_hooks
    ended = []

    def part(name, fails):
        async def finish(end):
            ended.append(name)
            if fails:
                raise RuntimeError(f"{name} finish failed")

        async def start(project, run):
            return RunStart(finish=finish)
        return ProjectRunHooks(run_start=start, project_tools=lambda project: ())

    start = await joined_run_hooks(part("kernel", True), part("type", False)).run_start(None, None)
    with pytest.raises(RuntimeError, match="kernel finish failed"):
        await start.finish(RunEnd())
    assert ended == ["kernel", "type"]
