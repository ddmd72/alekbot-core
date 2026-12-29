"""The call reader's composition: Learning's instruction, schema and reader of an answer reach the agent, the marks come back,
a failed reading raises, and the prompt log is flushed before either."""
from types import SimpleNamespace

import pytest

from src.composition.coaching_checker_setup import build_call_bricks_reader, build_call_reader
from src.composition.coaching_setup import type_model
from src.domain.agent import AgentResponse
from src.domain.coaching_types.learning.call_marks import Mark
from src.domain.exceptions import TalkReaderUnavailable
from src.domain.project import BACKGROUND_EXECUTION, ProjectExecutionSetting
from src.domain.user import PerformanceTier
from tests.unit.composition.test_coaching_checker_setup import Log

PROJECT = SimpleNamespace(user_id="u1", slug="toy-project", template="learning",
                          execution=ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE))
MARKS = (Mark(1, "yes", "alone"),)


def _reader(order, built, error=""):
    class Agent:
        async def process(self, message):
            order.append("read")
            built.append(message)
            if error:
                return AgentResponse.failure(task_id=message.task_id, agent_id="toy", error=error)
            return AgentResponse.success(task_id=message.task_id, agent_id="toy", result=MARKS)

    class Factory:
        async def build_coaching_call_reader_agent(self, user_id, reading):
            built.append((user_id, reading))
            return Agent()

    return build_call_reader(Factory(), Log(order))


async def test_the_marks_come_back_after_the_log_is_flushed():
    order, built = [], []
    assert await _reader(order, built)("a1", PROJECT, "LEARNER 1: No gira", "Spanish", 1, True) == MARKS
    (user, reading), message = built
    assert order == ["read", "flush"] and user == "u1" and reading.in_a_hurry
    assert reading.instruction.startswith("A learner of Spanish") and "answers" in reading.response_schema["properties"]
    with pytest.raises(ValueError):         # the reader of an answer knows how many answers the talk has
        reading.read_answer({"answers": [{"n": 2, "followed": "yes", "helped": "nothing", "said": "alone", "mistakes": []}]})
    assert (message.payload["text"], message.payload["project_type"], message.context["account_id"]) == (
        "LEARNER 1: No gira", "learning", "a1")


async def test_a_failed_reading_raises_and_is_flushed_too():
    order = []
    with pytest.raises(TalkReaderUnavailable, match="toy provider down"):
        await _reader(order, [], "toy provider down")("a1", PROJECT, "toy", "Spanish", 1, False)
    assert order == ["read", "flush"]


@pytest.mark.parametrize("build, args", [(build_call_reader, ("toy", "Spanish", 1)),
                                         (build_call_bricks_reader, ("toy", "Spanish"))])
@pytest.mark.parametrize("own", [PROJECT.execution, BACKGROUND_EXECUTION])
async def test_the_first_try_is_read_on_the_background_setting_and_a_later_one_on_the_projects(build, args, own):
    sent = []

    class Agent:
        async def process(self, message):
            sent.append(message.payload["setting"])
            return AgentResponse.success(task_id=message.task_id, agent_id="toy", result=MARKS)

    class Factory:
        async def build_coaching_call_reader_agent(self, user_id, reading):
            return Agent()

    project = SimpleNamespace(**{**vars(PROJECT), "execution": own})
    ask = build(Factory())
    await ask("a1", project, *args, True)
    await ask("a1", project, *args, False)
    assert sent == [BACKGROUND_EXECUTION, own]


def test_a_types_own_model_does_not_apply_to_the_background_setting():
    assert type_model("learning", BACKGROUND_EXECUTION) is None
