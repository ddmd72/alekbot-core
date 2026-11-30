"""Mutation kills for `ConsolidationAgent`'s inbox prompt-build handlers: when the prompt builder raises, the triage and
the final pass answer a failure response (not None) that names the cause."""
from typing import Any

from src.domain.agent import AgentResponse, AgentStatus
from tests.support.tool_e2e import StubPromptBuilder
from tests.unit.agents import test_consolidation_inbox_final as final_kit
from tests.unit.agents import test_consolidation_inbox_triage as triage_kit


class RaisingPromptBuilder(StubPromptBuilder):
    async def build_for_agent(self, **kwargs: Any) -> str:  # type: ignore[override]
        raise RuntimeError("prompt store down")


async def test_triage_prompt_build_failure_is_a_failure_response():
    """Kills the except-success mutant of the triage prompt-build handler (key da1a19e0 / c8e8b9ac)."""
    response, _, _ = await triage_kit.run(prompts=RaisingPromptBuilder())
    assert isinstance(response, AgentResponse)
    assert response.status is AgentStatus.FAILED
    assert "triage prompt failed: RuntimeError: prompt store down" in response.error


async def test_final_prompt_build_failure_is_a_failure_response():
    """Kills the except-success mutant of the final-pass prompt-build handler (key da1a19e0 / c8e8b9ac)."""
    response, _, _ = await final_kit.run(prompts=RaisingPromptBuilder())
    assert isinstance(response, AgentResponse)
    assert response.status is AgentStatus.FAILED
    assert "final prompt failed: RuntimeError: prompt store down" in response.error
