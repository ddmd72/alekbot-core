"""
Unit tests for SmartResponseAgent per-call execution context resolution.

Covers Step #2 of NOTIFICATION_DELIVERY_REFACTOR_RFC:
- ``_resolve_effective`` priority chain:
    1. Explicit ``ExecutionOverride`` on ``message.context["execution_override"]``
    2. ``TaskExecutionResolver.resolve`` (task_complexity)
    3. Agent defaults (``self.execution_context``, ``self._default_thinking_effort``)
- ``thinking_effort`` resolution sub-rules (the caller's context wins; otherwise
  the override's; otherwise default — TASK_COMPLEXITY_EXECUTION_SETTINGS_RFC Q2).
- Negative invariants: ``_execute_lock`` is gone, ``self.llm`` /
  ``self.model_name`` / ``self._agent_execution_context`` are not mutated
  by ``execute()``.

Per:
  docs/10_rfcs/NOTIFICATION_DELIVERY_REFACTOR_RFC.md § 4 / § 8.1
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Optional
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.agents.core.smart_response_agent import (
    SmartResponseAgent,
    _EffectiveExecution,
)
from src.domain.agent import AgentConfig, AgentIntent, AgentMessage, AgentStatus
from src.domain.llm import CacheLifetime
from src.domain.exceptions import LLMServerError
from src.domain.project import ProjectExecutionSetting
from src.domain.project_turn_keys import PROJECT_EXECUTION_KEY, RUN_EXECUTION_KEY
from src.domain.user import PerformanceTier, UserBotConfig
from src.infrastructure.task_execution_resolver import (
    ExecutionOverride,
    TaskExecutionResolver,
)
from src.ports.llm_port import (
    AgentExecutionContext,
    LLMPort,
    ProviderCapabilities,
)
from src.adapters.in_memory_provider_resilience import InMemoryProviderResilience
from tests.support.model_settings import resolved
from tests.support.scripted_llm import ScriptedLLM, tools
from tests.support.tool_e2e import smart_rig


# --------------------------------------------------------------------------- #
# Fixtures                                                                    #
# --------------------------------------------------------------------------- #


def _make_ctx(
    *,
    model_name: str = "default-model",
    tier: PerformanceTier = PerformanceTier.BALANCED,
) -> AgentExecutionContext:
    return AgentExecutionContext(
        agent_type="smart",
        provider=MagicMock(spec=LLMPort),
        model_name=model_name,
        tier=tier,
        capabilities=ProviderCapabilities(),
        provider_name="stub",
        resilience_port=InMemoryProviderResilience(),
    )


@pytest.fixture
def default_ctx():
    return _make_ctx(model_name="default-model", tier=PerformanceTier.BALANCED)


@pytest.fixture
def smart(default_ctx):
    """SmartResponseAgent with stubbed dependencies and a mock resolver."""
    config = AgentConfig(
        agent_id="smart_response_agent",
        agent_type="smart_response",
        llm_model="default-model",
        timeout_ms=300_000,
        capabilities=["complex_reasoning"],
        metadata={"user_id": "user-123"},
    )

    resolver = MagicMock(spec=TaskExecutionResolver)
    resolver.resolve.return_value = None

    session_store = MagicMock()
    session_store.load_session = AsyncMock(return_value=None)

    prompt_builder = MagicMock()
    prompt_builder.build_for_agent = AsyncMock(return_value="SYSTEM")

    coordinator = MagicMock()
    coordinator.route_message = AsyncMock()

    return SmartResponseAgent(
        config=config,
        execution_context=default_ctx,
        session_store=session_store,
        prompt_builder=prompt_builder,
        resolver=resolver,
        user_config=resolved(UserBotConfig()),
        coordinator=coordinator,
        thinking_effort="medium",
    )


def _make_message(
    *,
    execution_override: Optional[ExecutionOverride] = None,
    task_complexity: Optional[str] = None,
    thinking_effort: Optional[str] = None,
) -> AgentMessage:
    context: dict = {
        "session_id": "s",
        "user_id": "user-123",
        "account_id": "acc-123",
    }
    if execution_override is not None:
        context["execution_override"] = execution_override
    if task_complexity is not None:
        context["task_complexity"] = task_complexity
    if thinking_effort is not None:
        context["thinking_effort"] = thinking_effort
    return AgentMessage.create(
        sender="notification_service",
        recipient="smart_response_agent",
        intent=AgentIntent.QUERY,
        payload={"text": "hi"},
        context=context,
    )


# --------------------------------------------------------------------------- #
# Priority chain                                                              #
# --------------------------------------------------------------------------- #


class TestResolveEffectivePriorityChain:
    """The three sources of execution params, in strict priority order."""

    def test_explicit_override_wins_over_resolver(self, smart):
        # Explicit override carries provider P1 / model M1.
        explicit_ctx = _make_ctx(model_name="explicit-model")
        explicit = ExecutionOverride(
            execution_context=explicit_ctx, thinking_effort="high"
        )

        # Resolver would have proposed a different one — must be IGNORED.
        resolver_ctx = _make_ctx(model_name="resolver-model")
        smart.resolver.resolve.return_value = ExecutionOverride(
            execution_context=resolver_ctx, thinking_effort="low"
        )

        message = _make_message(
            execution_override=explicit, task_complexity="deep_reasoning"
        )

        eff = smart._resolve_effective(message)

        assert eff.ctx is explicit_ctx
        assert eff.thinking_effort == "high"
        # Resolver MUST NOT be called when an explicit override is present:
        # a caller that knows the answer should not pay the resolution cost
        # AND should not be silently overridden by user config.
        smart.resolver.resolve.assert_not_called()

    def test_resolver_used_when_no_explicit_override(self, smart):
        resolver_ctx = _make_ctx(model_name="resolver-model")
        smart.resolver.resolve.return_value = ExecutionOverride(
            execution_context=resolver_ctx, thinking_effort="high"
        )
        message = _make_message(task_complexity="deep_reasoning")

        eff = smart._resolve_effective(message)

        assert eff.ctx is resolver_ctx
        assert eff.thinking_effort == "high"
        smart.resolver.resolve.assert_called_once()

    def test_falls_back_to_agent_defaults(self, smart, default_ctx):
        smart.resolver.resolve.return_value = None
        message = _make_message()  # no override, no task_complexity

        eff = smart._resolve_effective(message)

        assert eff.ctx is default_ctx
        # Agent default thinking_effort is "medium" (set in fixture).
        assert eff.thinking_effort == "medium"

    def test_non_override_value_in_context_is_ignored(self, smart, default_ctx):
        # Defensive: if someone places a non-ExecutionOverride object on
        # ``execution_override``, the resolver-or-default path must run.
        message = _make_message()
        message.context["execution_override"] = "not-an-override"

        eff = smart._resolve_effective(message)

        assert eff.ctx is default_ctx
        smart.resolver.resolve.assert_called_once()


# --------------------------------------------------------------------------- #
# thinking_effort resolution                                                  #
# --------------------------------------------------------------------------- #


class TestThinkingEffortResolution:
    """thinking_effort: context > override > default."""

    def test_context_thinking_effort_wins_over_override(self, smart):
        # TASK_COMPLEXITY_EXECUTION_SETTINGS_RFC Q2: the caller's
        # context["thinking_effort"] has priority (P13-D3).
        explicit = ExecutionOverride(
            execution_context=_make_ctx(), thinking_effort="high"
        )
        message = _make_message(execution_override=explicit, thinking_effort="low")

        eff = smart._resolve_effective(message)

        assert eff.thinking_effort == "low"

    def test_override_thinking_effort_applies_when_context_has_none(self, smart):
        explicit = ExecutionOverride(
            execution_context=_make_ctx(), thinking_effort="high"
        )
        message = _make_message(execution_override=explicit)

        eff = smart._resolve_effective(message)

        assert eff.thinking_effort == "high"

    def test_context_thinking_effort_wins_over_default_when_no_override(self, smart):
        message = _make_message(thinking_effort="low")

        eff = smart._resolve_effective(message)

        assert eff.thinking_effort == "low"

    def test_default_thinking_effort_when_nothing_else(self, smart):
        message = _make_message()

        eff = smart._resolve_effective(message)

        assert eff.thinking_effort == "medium"

    def test_override_with_none_thinking_falls_back_to_context(self, smart):
        # Override with thinking_effort=None means "no thinking preference".
        # Caller may still have set message.context["thinking_effort"].
        explicit = ExecutionOverride(
            execution_context=_make_ctx(), thinking_effort=None
        )
        message = _make_message(execution_override=explicit, thinking_effort="low")

        eff = smart._resolve_effective(message)

        assert eff.thinking_effort == "low"

    def test_override_with_none_thinking_falls_back_to_default(self, smart):
        explicit = ExecutionOverride(
            execution_context=_make_ctx(), thinking_effort=None
        )
        message = _make_message(execution_override=explicit)

        eff = smart._resolve_effective(message)

        assert eff.thinking_effort == "medium"


# --------------------------------------------------------------------------- #
# Effective return type                                                       #
# --------------------------------------------------------------------------- #


class TestEffectiveExecutionShape:
    def test_returns_effective_execution_instance(self, smart):
        message = _make_message()
        eff = smart._resolve_effective(message)
        assert isinstance(eff, _EffectiveExecution)

    def test_effective_is_frozen(self, smart):
        import dataclasses

        message = _make_message()
        eff = smart._resolve_effective(message)
        with pytest.raises(dataclasses.FrozenInstanceError):
            eff.thinking_effort = "different"  # type: ignore[misc]


# --------------------------------------------------------------------------- #
# Negative invariants — proves the lock + mutation are gone                   #
# --------------------------------------------------------------------------- #


class TestNoLockNoMutation:
    """Invariants that codify Step #2's correctness contract."""

    def test_execute_lock_attribute_is_gone(self, smart):
        # Direct guard: attribute must not exist any more. If it does,
        # someone re-introduced serialization.
        assert not hasattr(smart, "_execute_lock")

    def test_execute_locked_method_is_gone(self, smart):
        # Wrapper method `_execute_locked` was removed — `execute` runs
        # `_run` directly.
        assert not hasattr(smart, "_execute_locked")

    def test_resolve_effective_does_not_mutate_self(self, smart, default_ctx):
        explicit = ExecutionOverride(
            execution_context=_make_ctx(model_name="other-model"),
            thinking_effort="high",
        )
        message = _make_message(execution_override=explicit)

        # Capture before-state.
        before_llm = smart.llm
        before_model = smart.model_name
        before_ctx = smart._agent_execution_context
        before_exec_ctx = smart.execution_context

        eff = smart._resolve_effective(message)

        # _resolve_effective MUST NOT touch self.*. The override flows
        # exclusively through the returned _EffectiveExecution.
        assert smart.llm is before_llm
        assert smart.model_name == before_model
        assert smart._agent_execution_context is before_ctx
        assert smart.execution_context is before_exec_ctx
        # And the override IS reflected in the returned eff:
        assert eff.ctx is explicit.execution_context


class TestPinnedOverride:
    """A project's execution setting is a pinned override (PROJECT_CHANNELS_RFC §5.1): its effort beats the context."""

    def test_a_pinned_effort_beats_the_context_effort_and_the_resolver_is_skipped(self, smart):
        pinned_ctx = _make_ctx(model_name="project-model")
        pinned = ExecutionOverride(execution_context=pinned_ctx, thinking_effort="high", pinned=True)
        message = _make_message(execution_override=pinned, task_complexity="simple", thinking_effort="low")

        eff = smart._resolve_effective(message)

        assert eff.ctx is pinned_ctx and eff.thinking_effort == "high"
        smart.resolver.resolve.assert_not_called()

    def test_a_pinned_override_without_effort_falls_to_the_agent_default(self, smart):
        pinned = ExecutionOverride(execution_context=_make_ctx(), thinking_effort=None, pinned=True)

        eff = smart._resolve_effective(_make_message(execution_override=pinned, thinking_effort="low"))

        assert eff.thinking_effort == "medium"  # the fixture's agent default, not the context's "low"

    def test_an_unpinned_override_still_yields_to_the_context_effort(self, smart):
        plain = ExecutionOverride(execution_context=_make_ctx(), thinking_effort="high")

        eff = smart._resolve_effective(_make_message(execution_override=plain, thinking_effort="low"))

        assert eff.thinking_effort == "low"


_PROJECTS = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.BALANCED)
_RUNS = ProjectExecutionSetting(provider="openai", tier=PerformanceTier.PERFORMANCE, thinking_effort="high")


def _settings_resolve(smart, llm=None, fallback=None):
    """The context builder hands out a context named after the setting's provider, with a fallback provider on it."""
    def resolve_for_task(agent_type, config, settings, cache_lifetime=CacheLifetime.STANDARD, **options):
        ctx = _make_ctx(model_name=f"{settings.provider_override}-model", tier=settings.tier)
        return ctx.model_copy(update={
            "provider": llm if llm is not None else ctx.provider, "provider_name": settings.provider_override,
            "cache_lifetime": cache_lifetime, "fallback_provider": fallback, "fallback_model_name": "other-model",
            "fallback_provider_name": "other"})

    smart.resolver.context_builder = SimpleNamespace(resolve_for_task=resolve_for_task, type_model=lambda *a: None)


def _run_message(own: ProjectExecutionSetting) -> AgentMessage:
    message = _make_message(thinking_effort="low")
    message.context[PROJECT_EXECUTION_KEY] = _PROJECTS.model_dump(mode="json")
    message.context[RUN_EXECUTION_KEY] = own.model_dump(mode="json")
    return message


class TestARunsOwnSetting:
    """`RUN_EXECUTION_KEY`: one run on a setting of its own in its project's place."""

    def test_it_beats_the_projects_setting_and_has_no_fallback(self, smart):
        _settings_resolve(smart, fallback=MagicMock(spec=LLMPort))

        eff = smart._resolve_effective(_run_message(_RUNS))

        assert (eff.ctx.model_name, eff.thinking_effort, eff.run_pinned) == ("openai-model", "high", True)
        assert (eff.ctx.fallback_provider, eff.ctx.fallback_model_name, eff.ctx.fallback_provider_name) == (
            None, None, None)

    def test_one_equal_to_the_projects_is_no_pin(self, smart):
        _settings_resolve(smart)

        eff = smart._resolve_effective(_run_message(_PROJECTS))

        assert (eff.ctx.model_name, eff.run_pinned) == ("claude-model", False)
        assert eff.ctx.fallback_provider_name == "other"

    @pytest.mark.parametrize("script, calls", [
        ([LLMServerError("overloaded", http_status=529)], 1),
        # A tool round locks the transcript; the same provider is retried, then the run would rotate.
        ([tools(("no_such_tool", {})), *[LLMServerError("overloaded", http_status=529)] * 3], 4),
    ], ids=["first-call", "mid-run"])
    async def test_a_failed_call_fails_the_run_and_reaches_no_other_provider(self, script, calls):
        llm, fallback = ScriptedLLM(script), ScriptedLLM([])
        smart = smart_rig(llm, resolver=MagicMock(spec=TaskExecutionResolver))
        _settings_resolve(smart, llm=llm, fallback=fallback)

        with patch("src.agents.base_agent.asyncio.sleep", new=AsyncMock()):
            response = await smart.execute(_run_message(_RUNS))

        assert response.status == AgentStatus.FAILED
        assert (len(llm.requests), llm.pending()) == (calls, 0)
        assert fallback.requests == [] and fallback.unanswered == 0
        smart.resolver.next_provider_override.assert_not_called()
