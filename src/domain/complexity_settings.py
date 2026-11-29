"""Smart's execution settings per router complexity (TASK_COMPLEXITY_EXECUTION_SETTINGS_RFC): the built-in table
`DEFAULT_COMPLEXITY_SETTINGS`, and the shape a level stores in `UserBotConfig.complexity_settings_overrides`.

One `ComplexitySettings` shape serves both: a built-in entry sets every field it means; a stored entry is sparse (a
field of None is not set at that level and inherits, field by field). The tier, thinking effort and provider override
are three registry families keyed by complexity (`setting_registry.COMPLEXITY_*`); the merge over the levels is the
resolver's (`EffectiveConfig.complexity_settings`), never a function of one stored level. `intent_remap` is no setting
(no built-in sets it): the resolver never reads it, a stored value is kept and reported by the strip tool.
"""
from typing import Any, Dict, Optional
from pydantic import BaseModel, Field, field_validator
from .user import PerformanceTier
from .task_complexity import TaskComplexity


class ComplexitySettings(BaseModel):
    tier: Optional[PerformanceTier] = None
    thinking_effort: Optional[str] = None
    intent_remap: Dict[str, str] = Field(default_factory=dict)
    provider_override: Optional[str] = None

    @field_validator("intent_remap", mode="before")
    @classmethod
    def _coerce_intent_remap(cls, v: Any) -> Dict[str, str]:
        # Firestore may store empty string when the field was left blank
        if not isinstance(v, dict):
            return {}
        return v

    @field_validator("tier", "thinking_effort", "provider_override", mode="before")
    @classmethod
    def _coerce_optional_str(cls, v: Any) -> Optional[str]:
        return v if v else None


DEFAULT_COMPLEXITY_SETTINGS: Dict[TaskComplexity, ComplexitySettings] = {
    TaskComplexity.SMALL_TALK: ComplexitySettings(tier=PerformanceTier.ECO),
    TaskComplexity.INFO_SEARCH: ComplexitySettings(tier=PerformanceTier.BALANCED),
    TaskComplexity.SIMPLE_ANALYTICS: ComplexitySettings(
        tier=PerformanceTier.BALANCED, thinking_effort="low"
    ),
    TaskComplexity.DEEP_REASONING: ComplexitySettings(
        tier=PerformanceTier.PERFORMANCE, thinking_effort="high"
    ),
}

# Resolve forward-refs here (not in user.py) to avoid a circular import:
# complexity_settings imports PerformanceTier from user.py, so user.py finishes
# loading BEFORE ComplexitySettings exists — rebuild there would fail.
# By the time this tail runs, both UserBotConfig and BillingAccount are defined.
from .user import UserBotConfig  # noqa: E402
from .billing import BillingAccount  # noqa: E402
UserBotConfig.model_rebuild()
BillingAccount.model_rebuild()
