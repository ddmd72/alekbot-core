"""The talk reader's composition: the answer comes back, a failed reading raises `TalkReaderUnavailable`, and the prompt
log is flushed before either."""
from typing import Any, List, Optional

import pytest

from src.composition.coaching_checker_setup import make_run_talk_reader
from src.domain.agent import AgentResponse
from src.domain.exceptions import TalkReaderUnavailable
from src.domain.project import ProjectExecutionSetting
from src.domain.user import PerformanceTier
from tests.unit.composition.test_coaching_checker_setup import Log

SETTING = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE)


def _reader(order: List[str], error: str = "", sent: Optional[List[Any]] = None) -> Any:
    class Agent:
        async def process(self, message: Any) -> AgentResponse:
            order.append("read")
            if sent is not None:
                sent.append(message)
            if error:
                return AgentResponse.failure(task_id=message.task_id, agent_id="toy", error=error)
            return AgentResponse.success(task_id=message.task_id, agent_id="toy", result={"bricks": []})

    class Factory:
        async def build_coaching_talk_reader_agent(self, user_id: str) -> Agent:
            return Agent()

    return make_run_talk_reader(Factory(), Log(order))  # type: ignore[arg-type]


async def _run(reader: Any) -> Any:
    return await reader("u1", "a1", "toy-project", SETTING, "Toyish", ["G1 toy"], "M1 learner: toy", "toy-type")


async def test_the_answer_comes_back_after_the_log_is_flushed():
    order: List[str] = []
    sent: List[Any] = []
    assert await _run(_reader(order, sent=sent)) == {"bricks": []}
    assert order == ["read", "flush"]
    [message] = sent
    assert message.payload["project_type"] == "toy-type" and "G1 toy" in message.payload["text"]
    assert message.context["account_id"] == "a1"


async def test_a_failed_reading_raises_and_is_flushed_too():
    order: List[str] = []
    with pytest.raises(TalkReaderUnavailable, match="toy provider down"):
        await _run(_reader(order, error="toy provider down"))
    assert order == ["read", "flush"]
