"""
TaskExecutionResolver and ExecutionOverride
============================================

Config-resolution infrastructure: maps a per-call ``task_complexity``
value to an ``ExecutionOverride`` describing the effective provider,
model and thinking effort for one agent call.

Lives in ``infrastructure/`` because it is the only layer importable by
both ``agents/`` (which need to consume ``ExecutionOverride`` at runtime)
and ``composition/`` (which constructs the resolver), while still being
allowed to depend on ``ports/llm_port.AgentExecutionContext``.
``domain/``, ``ports/``, and ``services/`` are each blocked by an
existing layer rule (see § 4 of NOTIFICATION_DELIVERY_REFACTOR_RFC).

The resolver depends on ``AgentContextBuilder`` (a service) only via
constructor injection. The TYPE_CHECKING import of that class is
excluded from the architectural test for infrastructure → services.

``project_execution_override`` is the one resolution of a project's execution
setting (provider, tier, thinking effort) and of its type's own model: Smart's project turn, the fold, the
cache keep-alive and the coaching plan checker all call it, so what they run on
cannot drift apart. ``run_execution_override`` is Smart's alone: one run's setting in its project's place.

See: docs/10_rfcs/NOTIFICATION_DELIVERY_REFACTOR_RFC.md § 4
     docs/04_solution_strategy/decisions/per_call_execution_context.md
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

from ..domain.complexity_settings import ComplexitySettings
from ..domain.config_resolution import EffectiveConfig
from ..domain.llm import CacheLifetime
from ..domain.project_cache_schedule import project_cache_lifetime
from ..domain.project import ProjectExecutionSetting
from ..domain.task_complexity import TaskComplexity
from ..domain.user import PerformanceTier
from ..ports.llm_port import AgentExecutionContext
from ..utils.logger import logger

if TYPE_CHECKING:
    from ..services.agent_context_builder import AgentContextBuilder


@dataclass(frozen=True)
class ExecutionOverride:
    """Immutable per-call override of an agent's default execution parameters.

    Carried through ``AgentMessage.context["execution_override"]`` (or
    returned by ``TaskExecutionResolver.resolve``) and consumed inside
    ``execute()``. Never mutates the agent instance.

    Attributes:
        execution_context: provider/model/tier resolved for this call.
        thinking_effort: "low" / "medium" / "high"; ``None`` means "no
            override on top of agent default".
        pinned: the override is a project's execution setting (PROJECT_CHANNELS_RFC §5.1): its thinking effort beats
            ``context["thinking_effort"]`` and the complexity resolver is not consulted.
        cache_lifetime: the lifetime a provider rotation asks for again. It must equal
            ``execution_context.cache_lifetime`` (the lifetime the wire uses): a mismatch is refused at construction,
            so the first attempt and a rotated one cannot disagree. Producers use ``for_context`` and set it once.
    """
    execution_context: AgentExecutionContext
    thinking_effort: Optional[str] = None
    cache_lifetime: CacheLifetime = CacheLifetime.STANDARD
    pinned: bool = False

    def __post_init__(self) -> None:
        if self.execution_context.cache_lifetime != self.cache_lifetime:
            raise ValueError(
                f"ExecutionOverride.cache_lifetime={self.cache_lifetime.value} disagrees with its "
                f"execution_context.cache_lifetime={self.execution_context.cache_lifetime.value}"
            )

    @classmethod
    def for_context(
        cls, execution_context: AgentExecutionContext, thinking_effort: Optional[str] = None,
        pinned: bool = False,
    ) -> "ExecutionOverride":
        """The override of a resolved context: the lifetime is read from the context, never set twice. A project
        execution builds its context with ``AgentContextBuilder.build(..., cache_lifetime=CacheLifetime.LONG)`` and
        passes ``pinned=True``."""
        return cls(
            execution_context=execution_context,
            thinking_effort=thinking_effort,
            cache_lifetime=execution_context.cache_lifetime,
            pinned=pinned,
        )


def project_execution_override(
    context_builder: "AgentContextBuilder", config: EffectiveConfig, setting: ProjectExecutionSetting,
    project_type: Optional[str] = None, talk_follows: bool = True,
) -> ExecutionOverride:
    """A project's execution setting as a pinned override with the cache lifetime of its run (`project_cache_lifetime`:
    long when the talk may go on from it, `talk_follows`; PROJECT_CHANNELS_RFC §5.4), resolved through Smart's strategy entry: its provider, tier and thinking effort apply whatever complexity Router
    reports, no per-agent model pin applies, and the tier is lifted to the provider's project tier floor
    (`AgentContextBuilder._build`). ``thinking_effort`` None means Smart's own default for the user.

    A type may run on a model of its own in the tier's place (`AgentContextBuilder.type_model`, asked at every run, so
    a deploy or its environment knob moves every project of the type at once; nothing of it is stored). The context's
    tier, its fallback and a rotation to another provider stay the tier's, and the tier's own model stands behind it
    (``tier_model_name``) for the day the provider no longer knows the type's."""
    ctx = context_builder.resolve_for_task(
        "smart", config, ComplexitySettings(tier=setting.tier, provider_override=setting.provider),
        cache_lifetime=project_cache_lifetime(talk_follows), apply_model_pin=False, project=True)
    model = context_builder.type_model(project_type, setting) if project_type else None
    if model and model != ctx.model_name:
        ctx = ctx.model_copy(update={"model_name": model, "tier_model_name": ctx.model_name})
    return ExecutionOverride.for_context(ctx, setting.thinking_effort, pinned=True)


def run_execution_override(
    context_builder: "AgentContextBuilder", config: EffectiveConfig, setting: ProjectExecutionSetting,
    talk_follows: bool = True,
) -> ExecutionOverride:
    """One run's own setting in place of its project's (`RUN_EXECUTION_KEY`), pinned and resolved as
    `project_execution_override` without a type's model. No cross-provider fallback: whoever set it has the run tried
    again on the project's own setting, and another provider would answer as neither."""
    ctx = context_builder.resolve_for_task(
        "smart", config, ComplexitySettings(tier=setting.tier, provider_override=setting.provider),
        cache_lifetime=project_cache_lifetime(talk_follows), apply_model_pin=False, project=True)
    ctx = ctx.model_copy(update={"fallback_provider": None, "fallback_model_name": None, "fallback_provider_name": None})
    return ExecutionOverride.for_context(ctx, setting.thinking_effort, pinned=True)


class TaskExecutionResolver:
    """Resolve ``task_complexity`` (string) into an ``ExecutionOverride``.

    Reads ``message.context["task_complexity"]``, takes the user's resolved
    settings for it (``EffectiveConfig.complexity_settings``: USER → ACCOUNT →
    SYSTEM → the built-in table, field by field), and asks ``AgentContextBuilder`` to translate
    the resulting ``ComplexitySettings`` into an ``AgentExecutionContext``.

    Returns ``None`` when no complexity is requested or when the value is
    invalid (the agent then falls back to its default execution context).
    """

    def __init__(self, context_builder: "AgentContextBuilder"):
        self.context_builder = context_builder

    def resolve(
        self,
        context: dict,
        config: EffectiveConfig,
        agent_type: str = "smart",
    ) -> Optional[ExecutionOverride]:
        complexity_str = context.get("task_complexity")
        if not complexity_str:
            return None

        try:
            complexity = TaskComplexity(complexity_str)
        except ValueError:
            logger.warning(
                "invalid_task_complexity",
                extra={
                    "event": "invalid_task_complexity",
                    "task_complexity": complexity_str,
                },
            )
            return None

        settings = config.complexity_settings(complexity)
        if not settings:
            return None

        execution_context = self.context_builder.resolve_for_task(
            agent_type=agent_type,
            config=config,
            settings=settings,
        )

        return ExecutionOverride(
            execution_context=execution_context,
            thinking_effort=settings.thinking_effort,
        )

    def next_provider_override(
        self,
        agent_type: str,
        config: EffectiveConfig,
        tier: PerformanceTier,
        attempted: set[str],
        thinking_effort: Optional[str] = None,
        cache_lifetime: CacheLifetime = CacheLifetime.STANDARD,
        apply_model_pin: bool = True,
        project: bool = False,
    ) -> Optional[ExecutionOverride]:
        """Build an ``ExecutionOverride`` on the next allowed provider (same
        tier) for cross-provider execution retry (provider rotation).

        Delegates provider selection to ``AgentContextBuilder.resolve_next_provider``
        (walks allowed providers, skips already-tried + breaker-open). Preserves
        ``thinking_effort`` from the failed attempt; ``project`` (a project run) keeps
        each provider's project tier floor. Returns ``None`` when the
        provider list is exhausted — the caller then drops to the Quick fallback.
        """
        execution_context = self.context_builder.resolve_next_provider(
            agent_type=agent_type,
            config=config,
            tier=tier,
            attempted=attempted,
            cache_lifetime=cache_lifetime,
            apply_model_pin=apply_model_pin,
            project=project,
        )
        if execution_context is None:
            return None
        return ExecutionOverride(
            execution_context=execution_context,
            thinking_effort=thinking_effort,
            cache_lifetime=cache_lifetime,
        )
