"""Wiring pins for UserAgentFactory._create_and_cache_agents: the owner's timezone and ids reach the slots and email agents."""
from unittest.mock import AsyncMock, Mock

from src.composition.user_agent_factory import UserAgentFactory
from src.domain.settings import ConsolidationSettings
from src.domain.user import UserBotConfig, UserProfile
from tests.support.agent_services_kit import user_agent_factory_kwargs

from tests.unit.services.test_user_agent_factory import _make_context, mock_dependencies  # noqa: F401
from tests.support.effective_config import built_in_only


async def _build(mock_dependencies):  # noqa: F811
    profile = UserProfile(user_id="user-1", account_id="acc1", config=UserBotConfig(timezone="Europe/Berlin"))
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
    return await UserAgentFactory(**user_agent_factory_kwargs(**mock_dependencies))._create_and_cache_agents("user-1")


async def test_router_slots_agent_gets_its_id_and_the_user_timezone(mock_dependencies):  # noqa: F811
    cached = await _build(mock_dependencies)
    slots = cached["router_agent"].slots
    assert slots.agent_id == "fact_query_slots_router_user-1"
    assert slots._zone_name == "Europe/Berlin"


async def test_memory_search_slots_agent_is_named_for_the_user(mock_dependencies):  # noqa: F811
    cached = await _build(mock_dependencies)
    assert cached["memory_agent"]._slots.agent_id == "fact_query_slots_user-1"


async def test_email_search_agent_gets_the_user_timezone(mock_dependencies):  # noqa: F811
    cached = await _build(mock_dependencies)
    assert cached["email_search_agent"]._tz_name == "Europe/Berlin"


# --- wiring survivors, group W3: the playbook pilot reaches Smart; the fold agent gets the user's collaborators ---

async def _build_factory(mock_dependencies, **extra):  # noqa: F811
    profile = UserProfile(user_id="user-1", account_id="acc1", config=UserBotConfig())
    mock_dependencies["config"] = {**mock_dependencies["config"], "CONSOLIDATION": ConsolidationSettings()}
    mock_dependencies["user_repo"] = AsyncMock()
    mock_dependencies["user_repo"].get_user = AsyncMock(return_value=profile)
    mock_dependencies["repository"] = AsyncMock()
    mock_dependencies["repository"].get_active_facts = AsyncMock(return_value=[])
    mock_dependencies["context_builder"] = Mock()
    mock_dependencies["context_builder"].build = Mock(
        side_effect=lambda agent_type, cfg: _make_context(agent_type, "gemini-2.0-flash"))
    mock_dependencies["config_service"] = Mock()
    mock_dependencies["config_service"].effective_for = built_in_only()
    return UserAgentFactory(**user_agent_factory_kwargs(**mock_dependencies, **extra))


async def test_smart_agent_holds_the_users_copy_of_the_playbook_pilot(mock_dependencies):  # noqa: F811
    from datetime import datetime, timezone

    from src.domain.playbook import Playbook
    from src.infrastructure.playbook_pilot import PlaybookPilot

    pilot = PlaybookPilot(Playbook(files={}, updated=datetime(2026, 1, 1, tzinfo=timezone.utc)), event_pointers={})
    factory = await _build_factory(mock_dependencies, playbook_pilot=pilot)
    cached = await factory._create_and_cache_agents("user-1")
    held = cached["smart_agent"]._playbook_pilot
    assert held is not None and held is not pilot   # the user's copy, with that user's selector
    assert held.playbook is pilot.playbook


async def test_project_fold_agent_is_built_over_the_users_context(mock_dependencies):  # noqa: F811
    factory = await _build_factory(mock_dependencies)
    agent = await factory.build_project_fold_agent("user-1", Mock())
    ctx = factory._cache["user-1"]["_user_context"]
    assert agent._prompt_builder is ctx.prompt_builder
    assert agent._user_config is ctx.model_settings
    assert agent._resolver.context_builder is factory.context_builder
