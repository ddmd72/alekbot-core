"""The plan check's composition (`coaching_checker_setup.py`): the prompt log is flushed before a check's result or its
failure goes back, since the CPU is throttled once `/worker` has answered."""
from types import SimpleNamespace
from typing import Any, List, Optional

import pytest

from src.composition.coaching_checker_setup import build_plan_checker
from src.domain.agent import AgentResponse
from src.domain.project import ProjectExecutionSetting
from src.domain.user import PerformanceTier
from src.services.coaching.plan_check_task import CheckerUnavailable

SETTING = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE)


class Log:
    def __init__(self, order: List[str], broken: bool = False) -> None:
        self.order, self.broken = order, broken

    async def flush(self) -> None:
        self.order.append("flush")
        if self.broken:
            raise RuntimeError("the log's table is down")


def _agent_builder(order: List[str], error: str = "", raises: bool = False) -> Any:
    class Agent:
        async def process(self, message: Any) -> AgentResponse:
            order.append("check")
            if raises:
                raise RuntimeError("toy crash")
            if error:
                return AgentResponse.failure(task_id=message.task_id, agent_id="toy", error=error)
            return AgentResponse.success(task_id=message.task_id, agent_id="toy", result=())

    async def build(user_id: str, read_answer: Any, response_schema: Any) -> Agent:
        return Agent()

    return build


def _checker(order: List[str], log: Optional[Log], error: str = "", raises: bool = False) -> Any:
    factory = SimpleNamespace(build_coaching_plan_checker_agent=_agent_builder(order, error, raises))
    return build_plan_checker(factory, None, log)  # type: ignore[arg-type]


async def _run(checker: Any) -> Any:
    return await checker.run_checker("u1", "a1", "toy-project", SETTING, "toy plan text")


@pytest.mark.parametrize("broken", [False, True])
async def test_the_prompt_log_is_flushed_before_the_result_and_never_costs_it(broken):
    order: List[str] = []
    assert await _run(_checker(order, Log(order, broken))) == ()
    assert order == ["check", "flush"]


async def test_a_failed_check_is_flushed_too():
    order: List[str] = []
    with pytest.raises(CheckerUnavailable, match="toy provider down"):
        await _run(_checker(order, Log(order), error="toy provider down"))
    with pytest.raises(RuntimeError, match="toy crash"):
        await _run(_checker(order, Log(order), raises=True))
    assert order == ["check", "flush"] * 2


async def test_with_no_prompt_log_there_is_nothing_to_flush():
    order: List[str] = []
    assert await _run(_checker(order, None)) == () and order == ["check"]


@pytest.mark.slow
async def test_the_main_graphs_checker_flushes_the_log_its_checks_are_written_to(monkeypatch):
    from src.composition import application_graph
    from tests.support import prod_graph

    built: List[Any] = []

    def spied(*args: Any) -> Any:
        built.append(build_plan_checker(*args))
        return built[-1]

    monkeypatch.setattr(application_graph, "build_plan_checker", spied)
    graph = await prod_graph.build(monkeypatch)
    try:
        factory = graph.app.agent_factory
        order: List[str] = []
        assert factory.prompt_content_store is not None
        monkeypatch.setattr(factory.prompt_content_store, "flush", Log(order).flush)
        monkeypatch.setattr(factory, "build_coaching_plan_checker_agent", _agent_builder(order))
        [checker] = built
        assert await _run(checker) == () and order == ["check", "flush"]
    finally:
        await graph.app.shutdown()
