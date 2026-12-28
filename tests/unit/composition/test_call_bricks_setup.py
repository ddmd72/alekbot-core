"""The composition of what reads a call's bricks: the reader's instruction, schema and reader of an answer reach the call reader's
agent, and nothing is built without what the bricks stand on (COACHING_PLATFORM_RFC §5.6.2)."""
from types import SimpleNamespace

import pytest

from src.composition.coaching_checker_setup import build_call_bricks_reader
from src.composition.tutor_call_setup import build_call_bricks
from src.domain.agent import AgentResponse
from src.domain.exceptions import TalkReaderUnavailable
from tests.unit.composition.test_coaching_call_reader_setup import PROJECT
from tests.unit.composition.test_coaching_checker_setup import Log


async def test_the_bricks_of_a_call_are_read_with_their_own_instruction_and_shape_and_a_failure_raises():
    order, built = [], []
    answers = [AgentResponse.success(task_id="toy", agent_id="toy", result={"bricks": []}),
               AgentResponse.failure(task_id="toy", agent_id="toy", error="toy down")]

    class Agent:
        async def process(self, message):
            order.append("read")
            built.append(message)
            return answers.pop(0)

    class Factory:
        async def build_coaching_call_reader_agent(self, user_id, reading):
            built.append(reading)
            return Agent()

    ask = build_call_bricks_reader(Factory(), Log(order))
    assert await ask("a1", PROJECT, "toy text", "Spanish", False) == {"bricks": []}
    reading, message = built
    assert not reading.in_a_hurry and message.payload["text"] == "toy text" and "bricks" in reading.response_schema["properties"]
    assert reading.instruction.startswith("A learner of Spanish")
    with pytest.raises(ValueError):
        reading.read_answer({"bricks": [{"id": "G01"}]})
    with pytest.raises(TalkReaderUnavailable):
        await ask("a1", PROJECT, "toy text", "Spanish", True)
    assert order == ["read", "flush"] * 2


@pytest.mark.parametrize("coaching, fold", [
    (None, SimpleNamespace(files=None)), (SimpleNamespace(folds={}, programmes=SimpleNamespace(read=None)), SimpleNamespace(files=None)),
    (SimpleNamespace(folds={"learning": object()}, programmes=None), None)])
def test_without_what_the_bricks_stand_on_there_is_no_reader_of_them(coaching, fold):
    assert build_call_bricks(coaching, SimpleNamespace(), fold, None) is None
