"""Kills the wiring survivors of UserAgentFactory._build_external_tasks (MUT-F):
550c6926 (thinking dropped), f77d529b (agent_type dropped), c1c4aa1c (timeout_ms dropped)."""
from types import SimpleNamespace
from unittest.mock import MagicMock

from src.composition.user_agent_factory import EXTERNAL_TASKS, EXTERNAL_TASKS_CFG, UserAgentFactory, _UserContext
from src.domain.user import UserBotConfig
from tests.support.model_settings import resolved


def _build(config: UserBotConfig):
    profile = MagicMock()
    profile.config = config
    fake = SimpleNamespace(context_builder=MagicMock(), external_tasks=MagicMock(), notification_service=MagicMock())
    ctx = _UserContext(user_profile=profile, prompt_builder=MagicMock(), model_settings=resolved(config))
    return UserAgentFactory._build_external_tasks(fake, "u1", ctx)


def test_the_task_agent_config_carries_type_and_timeout():
    agent = _build(UserBotConfig())
    assert agent.config.agent_type == EXTERNAL_TASKS.agent_type
    assert agent.config.timeout_ms == EXTERNAL_TASKS_CFG.timeout_ms


def test_the_users_external_tasks_thinking_reaches_the_agent():
    agent = _build(UserBotConfig(agent_thinking={"external_tasks": "high"}))
    assert agent.thinking == "high"
