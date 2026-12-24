"""The coaching host seam (COACHING_PLATFORM_RFC §5.7): hooks 3 and 4's no-op defaults answer as a host without the
kernel, a root is frozen, and `with_read_root` puts a root first in place of one of its folder."""
import dataclasses
from datetime import datetime, timezone

import pytest

from src.domain.agent_note import AgentNote
from src.domain.answer_field import AnswerField, AnswerOutcome, FieldAnswer
from src.domain.coaching_hooks import (
    GateAnswer, ProjectRunHooks, ReadRoot, RunEnd, joined_run_hooks, no_read_roots, run_every_reminder, with_read_root,
)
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


SHED, TOOLS = AnswerField("shed_state", "Where the shed work stands."), AnswerField("tool_list", "What to buy.")


def test_a_pair_declares_no_answer_key_by_default_and_refuses_one_declared_twice_for_a_type():
    assert ProjectRunHooks().answer_fields == {}
    ProjectRunHooks(answer_fields={"garden": (SHED,), "kitchen": (SHED, TOOLS)})      # one name, two types
    with pytest.raises(ValueError, match="declared twice"):
        ProjectRunHooks(answer_fields={"garden": (SHED, TOOLS, SHED)})


def test_joined_pairs_join_each_types_answer_keys_and_refuse_a_name_both_declare():
    first = ProjectRunHooks(answer_fields={"garden": (SHED,)})
    joined = joined_run_hooks(first, ProjectRunHooks(answer_fields={"garden": (TOOLS,), "kitchen": (SHED,)}))
    assert joined.answer_fields == {"garden": (SHED, TOOLS), "kitchen": (SHED,)}
    with pytest.raises(ValueError, match="declared twice"):
        joined_run_hooks(first, first)


def test_a_runs_end_answers_for_a_key_it_does_not_hold_that_it_was_not_asked():
    given = FieldAnswer(AnswerOutcome.GIVEN, "roof")
    end = RunEnd(answers={"shed_state": given})
    assert end.answer("shed_state") is given
    assert end.answer("tool_list") == RunEnd().answer("shed_state") == FieldAnswer(AnswerOutcome.NOT_ASKED)


def test_the_types_whose_hints_stay_are_none_by_default_and_joined():
    assert ProjectRunHooks().hints_stay == frozenset()
    joined = joined_run_hooks(ProjectRunHooks(hints_stay=frozenset({"garden"})), ProjectRunHooks())
    assert joined.hints_stay == {"garden"}
