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


# --- project fold / keep-alive agents: the collaborators the factory wires (wiring survivors, group W4) ---

async def _project_factory(mock_dependencies):  # noqa: F811
    """The factory over the `_build` mocks, plus a prompt-content store and a project spend record to find again."""
    profile = UserProfile(user_id="user-1", account_id="acc1", config=UserBotConfig(timezone="Europe/Berlin"))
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
    mock_dependencies["prompt_content_store"] = Mock(name="prompt_content_store")
    mock_dependencies["project_spend"] = Mock(name="project_spend")
    return UserAgentFactory(**user_agent_factory_kwargs(**mock_dependencies)), mock_dependencies


async def test_project_fold_agent_gets_the_user_timezone_resolver_and_runtime_stores(mock_dependencies):  # noqa: F811
    factory, deps = await _project_factory(mock_dependencies)
    agent = await factory.build_project_fold_agent("user-1", Mock(name="sessions"))
    assert agent._user_timezone == "Europe/Berlin"
    assert agent._resolver.context_builder is deps["context_builder"]
    assert agent._prompt_content_store is deps["prompt_content_store"]
    assert agent._project_spend is deps["project_spend"]


async def test_lazy_agent_is_bound_to_the_runtime_stores(mock_dependencies, monkeypatch):  # noqa: F811
    from types import SimpleNamespace
    factory, deps = await _project_factory(mock_dependencies)
    deps["coordinator"].get_agent = Mock(return_value=None)
    bound = []
    stub = SimpleNamespace(agent_id="stub_lazy_agent_user-1", agent_type="stub_lazy",
                           config=SimpleNamespace(capabilities=[]), bind_runtime=bound.append)
    monkeypatch.setitem(UserAgentFactory._LAZY_BUILDERS, "stub_lazy", lambda self, user_id, ctx: stub)
    monkeypatch.setitem(UserAgentFactory._LAZY_AGENT_IDS, "stub_lazy", "stub_lazy_agent")
    assert await factory.create_agent_on_demand("stub_lazy", "user-1") is True
    assert len(bound) == 1
    assert bound[0].prompt_content_store is deps["prompt_content_store"]
    assert bound[0].project_spend is deps["project_spend"]


async def test_project_keepalive_agent_gets_smarts_resolver(mock_dependencies):  # noqa: F811
    factory, deps = await _project_factory(mock_dependencies)
    agent = await factory.build_project_keepalive_agent("user-1", Mock(name="sessions"))
    assert agent._resolver.context_builder is deps["context_builder"]


# --- wiring survivors, group W5: the project keep-alive agent gets the user's settings, timezone and runtime ---

async def _build_keepalive_factory(mock_dependencies, **extra):  # noqa: F811
    profile = UserProfile(user_id="user-1", account_id="acc1", config=UserBotConfig(timezone="Europe/Berlin"))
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


async def test_keepalive_agent_is_built_over_the_users_settings_and_resolver(mock_dependencies):  # noqa: F811
    factory = await _build_keepalive_factory(mock_dependencies)
    agent = await factory.build_project_keepalive_agent("user-1", Mock())
    ctx = factory._cache["user-1"]["_user_context"]
    assert agent._user_config is ctx.model_settings
    assert agent._user_timezone == "Europe/Berlin"
    assert agent._resolver.context_builder is factory.context_builder


async def test_keepalive_agent_is_bound_to_the_prompt_content_store_and_project_spend(mock_dependencies):  # noqa: F811
    store, spend = Mock(), Mock()
    factory = await _build_keepalive_factory(mock_dependencies, prompt_content_store=store, project_spend=spend)
    agent = await factory.build_project_keepalive_agent("user-1", Mock())
    assert agent._prompt_content_store is store
    assert agent._project_spend is spend


async def test_project_fold_agent_is_bound_to_the_prompt_content_store_and_project_spend(mock_dependencies):  # noqa: F811
    store, spend = Mock(), Mock()
    factory = await _build_keepalive_factory(mock_dependencies, prompt_content_store=store, project_spend=spend)
    agent = await factory.build_project_fold_agent("user-1", Mock())
    assert agent._prompt_content_store is store
    assert agent._project_spend is spend


# --- W6: UserAgentFactory._build_projects wiring survivors (af67653a, cf63ce3f, 448875b2) ---
def _build_projects_agent(config):
    from types import SimpleNamespace

    from src.composition.user_agent_factory import _UserContext
    from tests.support.model_settings import resolved

    profile = Mock()
    profile.config = config
    fake = SimpleNamespace(context_builder=Mock(), project_management=Mock())
    ctx = _UserContext(user_profile=profile, prompt_builder=Mock(), model_settings=resolved(config))
    return UserAgentFactory._build_projects(fake, "u1", ctx)


def test_projects_agent_config_carries_type_and_timeout():
    from src.composition.user_agent_factory import PROJECTS, PROJECTS_CFG

    agent = _build_projects_agent(UserBotConfig())
    assert agent.config.agent_type == PROJECTS.agent_type
    assert agent.config.timeout_ms == PROJECTS_CFG.timeout_ms


def test_the_users_projects_thinking_reaches_the_projects_agent():
    agent = _build_projects_agent(UserBotConfig(agent_thinking={"projects": "high"}))
    assert agent.thinking == "high"
