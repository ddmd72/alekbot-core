"""CoachingPlanCheckerAgent (COACHING_PLATFORM_RFC §5.3.6 item 3, §13 P15): the request carries the project's own
execution setting (owner's decision, 2026-12-22: the provider, the model and the thinking level the project runs on),
the prompt whole or no call, the answer read strictly and asked for again, no other provider when the project's is
unavailable.

Real below the scripted models: `AgentContextBuilder` over a provider registry, so the provider and the model of a
setting are resolved as Smart's project turn resolves them. Every value is invented."""
import json
from typing import Any, Dict, List

import anthropic
import httpx
import pytest

from src.adapters.claude_adapter import ClaudeAdapter
from src.adapters.in_memory_provider_resilience import InMemoryProviderResilience
from src.agents.agent_runtime import AgentRuntime
from src.agents.coaching_plan_checker_agent import (AGENT_TYPE, CHECK_INVALID_OUTPUT, CHECK_PROMPT_UNAVAILABLE,
                                                    CoachingPlanCheckerAgent, check_message,
                                                    create_coaching_plan_checker_agent)
from src.domain.agent import AgentStatus
from src.domain.coaching.check_run import CheckFinding
from src.domain.coaching.checker_answer import RESPONSE_SCHEMA, read_checker_answer
from src.domain.exceptions import LLMRateLimitError, LLMServerError, LLMTimeoutError
from src.domain.llm import PROMPT_CACHE_BOUNDARY, FinishReason, UsageMetadata
from src.domain.project import ProjectExecutionSetting
from src.domain.project_spend import ProjectBillingTag, ProjectSpendKind
from src.domain.user import PerformanceTier, UserBotConfig
from src.infrastructure.agent_config import COACHING_PLAN_CHECKER, SmartAgentConfig
from src.infrastructure.task_execution_resolver import TaskExecutionResolver, project_execution_override
from src.services.agent_context_builder import AgentContextBuilder
from src.services.coaching.plan_check_queue import CHECK_DEADLINE_S
from src.services.provider_registry import ProviderRegistry
from tests.support.model_settings import resolved
from tests.support.prod_graph import USER_ID, prod_graph  # noqa: F401  (the fixture)
from tests.support.scripted_llm import ScriptedLLM, text
from tests.support.tool_e2e import StubPromptBuilder

SLUG = "balance-drills"
PROVIDERS = ("claude", "gemini", "openai", "grok")
FINDING = {"part": "unit 2", "criterion": "open breaks", "text": "Toy unit two falls into the toy break."}
CLAUDE = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE, thinking_effort="high")
GROK = ProjectExecutionSetting(provider="grok", tier=PerformanceTier.BALANCED, thinking_effort="low")


def answer(*findings: Dict[str, Any]) -> Any:
    return text(json.dumps({"findings": list(findings)}))


class NamedLLM(ScriptedLLM):
    """A scripted provider whose model names tell the provider and the tier apart."""

    def __init__(self, name: str) -> None:
        super().__init__([])
        self.name = name

    def get_model_for_tier(self, tier: PerformanceTier) -> str:
        return f"{self.name}-{tier.value}"


class CheckerPrompt(StubPromptBuilder):
    """The checker's assembled prompt; `sections` are the blocks that made it in, `fail` raises."""

    def __init__(self, *sections: str, fail: bool = False) -> None:
        super().__init__()
        self.sections = sections or ("cognitive_process {}", "output_format {}")
        self.fail = fail
        self.invalidated: List[str] = []

    async def build_for_agent(self, **kwargs: Any) -> str:  # type: ignore[override]
        self.calls.append(kwargs)
        if self.fail:
            raise RuntimeError("store down")
        return "\n".join(("class Toy {", *self.sections)) + PROMPT_CACHE_BOUNDARY + "\ntoy dynamic part"

    def invalidate_agent_prompt(self, agent_type: str, account_id: Any = None, user_id: Any = None) -> None:
        self.invalidated.append(agent_type)


class CheckerRig:
    """The checker over one scripted model per provider, resolved by the real context builder."""

    def __init__(self, prompt: Any = None, config: Any = None) -> None:
        self.llms = {name: NamedLLM(name) for name in PROVIDERS}
        registry = ProviderRegistry()
        for name, llm in self.llms.items():
            registry.register(name, llm)
        self.context_builder = AgentContextBuilder(registry, resilience_port=InMemoryProviderResilience())
        self.config = resolved(config or UserBotConfig())
        self.prompt = prompt or CheckerPrompt()

    def agent(self, user_id: str = "u1", read_answer: Any = read_checker_answer,
              response_schema: Any = RESPONSE_SCHEMA) -> CoachingPlanCheckerAgent:
        return create_coaching_plan_checker_agent(
            user_id=user_id, execution_context=self.context_builder.build("smart", self.config),
            prompt_builder=self.prompt, resolver=TaskExecutionResolver(self.context_builder), user_config=self.config,
            read_answer=read_answer, response_schema=response_schema)

    async def check(self, setting: ProjectExecutionSetting = CLAUDE, text_: str = "toy plan text") -> Any:
        return await self.agent().process(check_message("u1", "a1", SLUG, setting, text_))

    def calls(self) -> List[str]:
        """The provider of every request made."""
        return [name for name, llm in self.llms.items() for _ in llm.requests]


# ----------------------------------------------------------------------------- the project's own setting


async def test_the_request_carries_the_projects_provider_model_and_thinking_level():
    rig = CheckerRig()
    rig.llms["claude"].script = [answer(FINDING)]
    response = await rig.check(CLAUDE)
    assert response.status is AgentStatus.SUCCESS and response.result == (CheckFinding(**FINDING),)
    [request] = rig.llms["claude"].requests
    assert (request.model_name, request.thinking) == ("claude-performance", "high")
    assert rig.calls() == ["claude"]


async def test_the_model_is_the_one_a_project_turn_of_the_same_setting_runs_on():
    """The resolution is a project turn's own function, its tier floor included (openai's floor is performance)."""
    rig = CheckerRig()
    setting = ProjectExecutionSetting(provider="openai", tier=PerformanceTier.ECO)
    rig.llms["openai"].script = [answer()]
    await rig.check(setting)
    turn = project_execution_override(rig.context_builder, rig.config, setting).execution_context
    assert rig.llms["openai"].requests[0].model_name == turn.model_name


async def test_a_changed_setting_changes_the_next_check():
    rig = CheckerRig()
    rig.llms["claude"].script, rig.llms["grok"].script = [answer()], [answer()]
    await rig.check(CLAUDE)
    await rig.check(GROK)
    assert [r.model_name for r in rig.llms["claude"].requests] == ["claude-performance"]
    assert [(r.model_name, r.thinking) for r in rig.llms["grok"].requests] == [("grok-balanced", "low")]


async def test_a_setting_without_a_thinking_level_takes_the_users_own_for_smart():
    config = UserBotConfig(agent_thinking={"smart": "low"})
    rig = CheckerRig(config=config)
    rig.llms["claude"].script = [answer()]
    await rig.check(ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE))
    assert rig.llms["claude"].requests[0].thinking == rig.config.agent_thinking("smart") == "low"


@pytest.mark.parametrize("error", [LLMServerError, LLMTimeoutError, LLMRateLimitError])
async def test_an_unavailable_model_fails_the_check_and_no_other_provider_is_asked(error):
    rig = CheckerRig()
    rig.llms["claude"].script = [error("toy provider down")] * 5
    response = await rig.check(CLAUDE)
    assert response.status is not AgentStatus.SUCCESS
    assert rig.calls() == ["claude"]          # nor is the same one asked twice: the queue redelivers the task


async def test_a_provider_that_is_down_never_serves_the_check_on_a_smaller_model_of_its_own(monkeypatch):
    """The owner's decision (2026-12-22): the check runs on the project's own model or fails; code never downgrades.
    Over the real Claude adapter, whose step to a sibling model (Opus to Sonnet) serves a chat turn, not a check."""
    adapter, asked = ClaudeAdapter(api_key="toy-key"), []

    def down(**kwargs):
        asked.append(kwargs["model"])
        raise anthropic.InternalServerError(
            "overloaded_error", response=httpx.Response(529, request=httpx.Request("POST", "https://toy.test")), body=None)

    monkeypatch.setattr(adapter.client.messages, "stream", down)
    rig = CheckerRig()
    registry = ProviderRegistry()
    for name, llm in rig.llms.items():
        registry.register(name, adapter if name == "claude" else llm)
    rig.context_builder = AgentContextBuilder(registry, resilience_port=InMemoryProviderResilience())
    response = await rig.check(CLAUDE)
    assert response.status is not AgentStatus.SUCCESS
    assert asked == [adapter.get_model_for_tier(PerformanceTier.PERFORMANCE)]


# ----------------------------------------------------------------------------- the request


async def test_the_request_is_one_user_message_with_no_tools_and_nothing_kept_in_the_providers_cache():
    rig = CheckerRig()
    rig.llms["claude"].script = [answer()]
    response = await rig.check(text_="toy plan text")
    [request] = rig.llms["claude"].requests
    assert [(m.role, m.parts[0].text, m.request_local) for m in request.messages] == [("user", "toy plan text", True)]
    assert not request.tools and request.response_schema == RESPONSE_SCHEMA
    assert request.response_mime_type == "application/json"
    assert request.max_tokens == COACHING_PLAN_CHECKER.max_tokens
    assert request.timeout == COACHING_PLAN_CHECKER.call_timeout_s
    assert "cognitive_process {" in request.system_instruction and "toy dynamic part" not in request.system_instruction
    [asked] = rig.prompt.calls
    assert asked["agent_type"] == AGENT_TYPE and asked["user_id"] is None
    assert not asked["include_biographical"] and not asked["include_directives"]
    assert response.result == ()


async def test_a_prompt_that_cannot_be_assembled_whole_makes_no_call():
    for prompt, kept in ((CheckerPrompt(fail=True), []), (CheckerPrompt("cognitive_process {}"), [AGENT_TYPE])):
        rig = CheckerRig(prompt)
        response = await rig.check()
        assert response.status is not AgentStatus.SUCCESS and response.error.startswith(CHECK_PROMPT_UNAVAILABLE)
        assert rig.calls() == [] and prompt.invalidated == kept


# ----------------------------------------------------------------------------- the answer


async def test_an_answer_that_is_not_the_shape_is_asked_for_again_with_what_was_wrong():
    rig = CheckerRig()
    used = UsageMetadata(prompt_tokens=10, completion_tokens=5, total_tokens=15)
    rig.llms["claude"].script = [text("not json"), text(""),
                                 answer(FINDING).model_copy(update={"usage_metadata": used})]
    response = await rig.check()
    assert response.result == (CheckFinding(**FINDING),) and response.metadata["tokens"] == 15
    second, third = rig.llms["claude"].requests[1:]
    assert [m.role for m in second.messages] == ["user", "model", "user"]
    assert second.messages[1].parts[0].text == "not json" and "position 0" in second.messages[2].parts[0].text
    assert [m.role for m in third.messages] == ["user", "model", "user", "user"]     # an empty answer is not repeated


async def test_answers_that_stay_unreadable_fail_the_check():
    rig = CheckerRig()
    rig.llms["claude"].script = [text('{"findings": "none"}')] * 5
    response = await rig.check()
    assert response.status is not AgentStatus.SUCCESS and response.error.startswith(CHECK_INVALID_OUTPUT)
    assert len(rig.calls()) == COACHING_PLAN_CHECKER.max_parse_retries + 1


@pytest.mark.parametrize("reason", [FinishReason.MAX_TOKENS, FinishReason.SAFETY])
async def test_an_answer_that_stopped_early_fails_at_once(reason):
    rig = CheckerRig()
    rig.llms["claude"].script = [text('{"findings": []}').model_copy(update={"finish_reason": reason})]
    response = await rig.check()
    assert response.error.startswith(CHECK_INVALID_OUTPUT) and reason.value in response.error
    assert len(rig.calls()) == 1


async def test_a_message_without_a_text_or_a_user_is_not_the_checkers():
    agent = CheckerRig().agent()
    assert await agent.can_handle(check_message("u1", "a1", SLUG, CLAUDE, "toy plan text"))
    assert not await agent.can_handle(check_message("u1", "a1", SLUG, CLAUDE, ""))
    assert not await agent.can_handle(check_message("", "a1", SLUG, CLAUDE, "toy plan text"))


# ----------------------------------------------------------------------------- the factory


@pytest.mark.slow
async def test_the_factory_builds_a_bound_unrouted_agent(prod_graph):  # noqa: F811
    app = prod_graph.app
    build = app.agent_factory.build_coaching_plan_checker_agent
    agent = await build(USER_ID, read_checker_answer, dict(RESPONSE_SCHEMA))
    assert (agent.agent_id, agent.agent_type) == (f"{AGENT_TYPE}_agent_{USER_ID}", AGENT_TYPE)
    assert agent.config.timeout_ms == COACHING_PLAN_CHECKER.timeout_ms
    assert agent._quota_service is not None and agent._prompt_content_store is app.agent_factory.prompt_content_store
    assert app.coordinator.get_agent(agent.agent_id) is None             # never routed
    with pytest.raises(ValueError):
        await build("nobody", read_checker_answer, dict(RESPONSE_SCHEMA))


# ----------------------------------------------------------------------------- the project's spend (S6)


class SpendLog:
    """Records what the runtime's spend store is given."""

    def __init__(self) -> None:
        self.records: List[Any] = []

    async def record(self, tag: Any, amount: float, day: Any) -> None:
        self.records.append(tag)


async def test_a_check_is_recorded_as_its_projects_plan_check_spend():
    rig, spend = CheckerRig(), SpendLog()
    done = answer()
    done.usage_metadata = UsageMetadata(prompt_tokens=10, completion_tokens=30, total_tokens=40)
    rig.llms["claude"].script = [done]
    agent = rig.agent()
    agent.bind_runtime(AgentRuntime(project_spend=spend))
    response = await agent.process(check_message("u1", "a1", SLUG, CLAUDE, "toy plan text"))
    assert response.status is AgentStatus.SUCCESS
    assert spend.records == [ProjectBillingTag("u1", SLUG, ProjectSpendKind.PLAN_CHECK)]


@pytest.mark.parametrize("user_id, slug", [("", SLUG), ("u1", "not a slug")])
def test_a_check_with_no_user_or_no_slug_is_no_projects_spend(user_id, slug):
    assert CheckerRig().agent()._project_billing_tag(check_message(user_id, "a1", slug, CLAUDE, "toy")) is None


def test_the_check_may_think_as_long_as_a_turn_within_its_queues_deadline():
    assert COACHING_PLAN_CHECKER.max_tokens == SmartAgentConfig().max_tokens == 64_000
    assert COACHING_PLAN_CHECKER.call_timeout_s * 1000 < COACHING_PLAN_CHECKER.timeout_ms
    assert COACHING_PLAN_CHECKER.timeout_ms // 1000 + 300 < CHECK_DEADLINE_S
