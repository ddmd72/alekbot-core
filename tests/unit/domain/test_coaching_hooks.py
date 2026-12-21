"""The coaching host seam (COACHING_PLATFORM_RFC §5.7): every hook's no-op default answers as a host without the
kernel, the answers are frozen, and `with_read_root` puts a root first in place of one of its folder."""
import dataclasses
from datetime import datetime, timezone

import pytest

from src.domain.agent_note import AgentNote
from src.domain.coaching_hooks import (
    COACHING_DAY_RUN_ORIGIN,
    NO_RUN_START,
    Feed,
    GateAnswer,
    LifecycleEvent,
    ProjectRef,
    ProjectRun,
    ReadRoot,
    RunStart,
    no_feed,
    no_lifecycle,
    no_project_tools,
    no_read_roots,
    no_run_start,
    run_every_reminder,
    with_read_root,
)
from src.domain.playbook import Playbook, PlaybookFile
from src.domain.skill import sha256_text

AT = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
PROJECT = ProjectRef(user_id="usr-1", slug="herb-bed", template="goal")
RUN = ProjectRun(origin="chat", visible_skills=frozenset({"demo-skill"}))


def _tree(*paths: str) -> Playbook:
    return Playbook(files={p: PlaybookFile(path=p, text="x\n", sha256=sha256_text("x\n")) for p in paths}, updated=AT)


def _note() -> AgentNote:
    return AgentNote(note_id="n1", user_id="usr-1", text="water the plants", instruction="Remind the user.",
                     created_at=AT, due=AT, project_slug="herb-bed")


async def test_without_the_kernel_every_hook_answers_as_the_host_did_before():
    assert await no_run_start(PROJECT, RUN) == RunStart(summary="", cards=(), return_gap_days=None, handlers={})
    assert await no_run_start(PROJECT, RUN) is NO_RUN_START
    assert no_project_tools(PROJECT) == ()
    assert no_read_roots() == ()
    assert await run_every_reminder(_note(), AT) is GateAnswer.RUN
    assert await no_lifecycle(PROJECT, LifecycleEvent.REOPENED) is True
    assert await no_feed(PROJECT, "call") is None


def test_the_stored_and_logged_names_of_the_seam():
    assert COACHING_DAY_RUN_ORIGIN == "background:coaching_day"
    assert [a.value for a in GateAnswer] == ["run", "hold"]
    assert [e.value for e in LifecycleEvent] == ["created", "closed", "reopened"]


@pytest.mark.parametrize("answer, field", [
    (NO_RUN_START, "summary"), (PROJECT, "slug"), (RUN, "origin"), (ReadRoot("playbook/", _tree()), "folder"),
    (Feed(block="b"), "block"),
])
def test_every_answer_is_frozen(answer, field):
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(answer, field, "other")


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
