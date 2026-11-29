"""get_memory_search on a real factory: it returns the FactsMemoryAgent built for the user (hotfix: it read a
cache attribute that does not exist)."""
from unittest.mock import AsyncMock, Mock

from src.composition.user_agent_factory import UserAgentFactory
from src.domain.settings import ConsolidationSettings
from src.domain.user import UserBotConfig, UserProfile
from tests.support.agent_services_kit import user_agent_factory_kwargs

from tests.unit.services.test_user_agent_factory import _make_context, mock_dependencies  # noqa: F401
from tests.support.effective_config import built_in_only


async def test_get_memory_search_returns_the_users_facts_memory_agent(mock_dependencies):  # noqa: F811
    from src.agents.memory_search_agent import FactsMemoryAgent
    profile = UserProfile(user_id="user123", account_id="acc1", config=UserBotConfig())
    mock_dependencies["config"] = {**mock_dependencies["config"], "CONSOLIDATION": ConsolidationSettings()}
    mock_dependencies["user_repo"] = AsyncMock()
    mock_dependencies["user_repo"].get_user = AsyncMock(return_value=profile)
    mock_dependencies["repository"] = AsyncMock()
    mock_dependencies["repository"].get_active_facts = AsyncMock(return_value=[])
    mock_dependencies["context_builder"] = Mock()
    mock_dependencies["context_builder"].build = Mock(
        side_effect=lambda agent_type, cfg: _make_context(agent_type, "gemini-2.0-flash"))
    cfg = Mock()
    mock_dependencies["config_service"] = cfg
    cfg.effective_for = built_in_only()

    factory = UserAgentFactory(**user_agent_factory_kwargs(**mock_dependencies))
    agent = await factory.get_memory_search("user123")

    assert isinstance(agent, FactsMemoryAgent)
    assert agent is factory._cache["user123"]["memory_agent"]
