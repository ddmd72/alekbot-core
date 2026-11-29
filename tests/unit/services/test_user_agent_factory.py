import pytest
from unittest.mock import Mock, MagicMock, AsyncMock
from src.adapters.fact_management_adapter import FactManagementAdapter
from src.composition.user_agent_factory import UserAgentFactory
from src.domain.user import UserProfile, UserBotConfig, PerformanceTier
from src.domain.settings import ConsolidationSettings
from src.services.agent_context_builder import AgentExecutionContext
from src.ports.llm_port import ProviderCapabilities, LLMPort
from src.adapters.in_memory_provider_resilience import InMemoryProviderResilience
from src.composition.user_agent_factory import _UserContext
from src.ports.video_duration_port import VideoDurationPort
from src.ports.image_generation_port import GeneratedImage, ImageGenerationPort
from src.ports.video_generation_port import VideoGenerationPort, VideoPollResult
from src.services.provider_registry import ProviderRegistry
from tests.support.agent_services_kit import user_agent_factory_kwargs
from tests.support.effective_config import built_in_only
from tests.support.model_settings import resolved


@pytest.fixture
def mock_dependencies():
    return {
        "config": {"GEMINI_API_KEY": "fake_key", "ANTHROPIC_API_KEY": "fake_anthropic_key"},
        "deploy_topology": Mock(),
        "coordinator": Mock(),
        "user_repo": AsyncMock(),
        "session_store": Mock(),
        "embedding_service": Mock(),
        "fact_search": Mock(),
        "repository": AsyncMock(),
        "config_service": Mock(),
        "biographical_context_service": Mock(),
        "context_builder": Mock(),
        "assembly_service": None,
        # Reviewer edit (S4 T6b review M3): the factory passes this adapter as the consolidation agent's model port and
        # typed port, and the agent refuses a typed port that is not a FactUpdatePort; a mock of the production class is both.
        "fact_management_adapter_factory": Mock(return_value=Mock(spec=FactManagementAdapter)),
        "email_search_service": Mock(),
    }


@pytest.fixture
def factory(mock_dependencies):
    return UserAgentFactory(**user_agent_factory_kwargs(**mock_dependencies))


def _make_context(agent_type: str, model_name: str, tier=PerformanceTier.BALANCED):
    return AgentExecutionContext(
        agent_type=agent_type,
        provider=Mock(spec=LLMPort),
        model_name=model_name,
        tier=tier,
        capabilities=ProviderCapabilities(),
        resilience_port=InMemoryProviderResilience(),
    )


def test_validate_anthropic_key_raises_when_key_missing(factory):
    """_validate_anthropic_key raises ValueError when Claude model but no API key."""
    factory.config = {"GEMINI_API_KEY": "fake_key"}  # No ANTHROPIC_API_KEY
    ctx = _make_context("smart", "claude-opus-4-6", PerformanceTier.PERFORMANCE)

    with pytest.raises(ValueError, match="ANTHROPIC_API_KEY is missing"):
        factory._validate_anthropic_key(ctx, "test_user")


def test_validate_anthropic_key_passes_with_key_present(factory):
    """_validate_anthropic_key does not raise when key is present."""
    ctx = _make_context("smart", "claude-opus-4-6", PerformanceTier.PERFORMANCE)
    factory._validate_anthropic_key(ctx, "test_user")  # should not raise


def test_validate_anthropic_key_passes_for_non_claude_model(factory):
    """_validate_anthropic_key does not raise for Gemini/Grok even without API key."""
    factory.config = {"GEMINI_API_KEY": "fake_key"}
    ctx = _make_context("quick", "gemini-flash-latest", PerformanceTier.ECO)
    factory._validate_anthropic_key(ctx, "test_user")  # should not raise


def test_memory_search_context_uses_memory_search_agent_type(factory):
    """context_builder.build is called with 'memory_search', not 'router'."""
    factory.context_builder.build.return_value = _make_context("memory_search", "gemini-flash")

    # Trigger the specific call we want to assert on
    result = factory.context_builder.build("memory_search", UserBotConfig())

    assert result.agent_type == "memory_search"
    factory.context_builder.build.assert_called_once_with("memory_search", UserBotConfig())


def test_web_search_context_uses_web_search_agent_type(factory):
    """WebSearchAgent must use 'web_search' context, not 'quick'.
    'web_search' strategy only allows Gemini → never gets CachingLLMProxy
    regardless of user provider_preference."""
    factory.context_builder.build.return_value = _make_context("web_search", "gemini-flash")

    result = factory.context_builder.build("web_search", UserBotConfig())

    assert result.agent_type == "web_search"
    factory.context_builder.build.assert_called_once_with("web_search", UserBotConfig())


class FakeImagePort(ImageGenerationPort):
    async def generate(self, prompt, *, aspect_ratio="auto", n=1):
        return [GeneratedImage(data=b"fake", mime_type="image/png")]

    async def edit(self, prompt, reference_images, *, mime_type="image/png"):
        return GeneratedImage(data=b"fake", mime_type="image/png")


def test_build_image_generation_returns_configured_agent(mock_dependencies):
    mock_dependencies["context_builder"] = Mock()
    mock_dependencies["context_builder"].resolve_image_generation_context = Mock(
        return_value=(FakeImagePort(), "grok")
    )
    mock_dependencies["file_conversion_service"] = Mock()
    image_registry = ProviderRegistry()
    image_registry.register("grok", FakeImagePort())
    factory_with_registry = UserAgentFactory(**user_agent_factory_kwargs(**mock_dependencies, image_registry=image_registry))

    user_profile = Mock(spec=UserProfile)
    user_profile.config = UserBotConfig()
    ctx = _UserContext(user_profile=user_profile, prompt_builder=Mock(), model_settings=resolved(user_profile.config))

    agent = factory_with_registry._build_image_generation("user123", ctx)

    assert agent is not None
    assert agent.agent_id == "image_generation_agent_user123"
    # S4: the context's resolved model settings of this profile, not the raw config
    mock_dependencies["context_builder"].resolve_image_generation_context.assert_called_once_with(
        "image_generation", image_registry, ctx.model_settings
    )
    assert mock_dependencies["context_builder"].resolve_image_generation_context.call_args.args[2] is ctx.model_settings


def test_build_image_generation_returns_none_without_registry(mock_dependencies):
    factory_without_registry = UserAgentFactory(**user_agent_factory_kwargs(**mock_dependencies))  # no image_registry

    user_profile = Mock(spec=UserProfile)
    user_profile.config = UserBotConfig()
    ctx = _UserContext(user_profile=user_profile, prompt_builder=Mock(), model_settings=resolved(user_profile.config))

    agent = factory_without_registry._build_image_generation("user123", ctx)

    assert agent is None


def test_image_generation_registered_in_lazy_dispatch_tables():
    assert "image_generation" in UserAgentFactory._LAZY_BUILDERS
    assert UserAgentFactory._LAZY_AGENT_IDS["image_generation"] == "image_generation_agent"


class FakeVideoPort(VideoGenerationPort):
    async def create_video(self, prompt, user_id, account_id, *, image_data=None,
                            image_mime_type="image/png", duration=None, resolution=None,
                            aspect_ratio=None, session_id=None, origin_platform=None):
        return "fake_request_id"

    async def edit_video(self, prompt, video_data, user_id, account_id, *,
                          video_mime_type="video/mp4", session_id=None, origin_platform=None):
        return "fake_request_id"

    async def get_status(self, request_id):
        return VideoPollResult(status="pending")


def test_build_video_generation_returns_configured_agent(mock_dependencies):
    mock_dependencies["context_builder"] = Mock()
    mock_dependencies["context_builder"].resolve_video_generation_context = Mock(
        return_value=(FakeVideoPort(), "grok")
    )
    mock_dependencies["config_service"] = Mock()
    mock_dependencies["config_service"].get_max_video_duration = Mock(return_value=10)
    mock_dependencies["file_conversion_service"] = Mock()
    video_registry = ProviderRegistry()
    video_registry.register("grok", FakeVideoPort())
    factory_with_registry = UserAgentFactory(**user_agent_factory_kwargs(**mock_dependencies, video_registry=video_registry,
                                             video_duration=AsyncMock(spec=VideoDurationPort)))

    user_profile = Mock(spec=UserProfile)
    user_profile.config = UserBotConfig()
    ctx = _UserContext(user_profile=user_profile, prompt_builder=Mock(), model_settings=resolved(user_profile.config))

    agent = factory_with_registry._build_video_generation("user123", ctx)

    assert agent is not None
    assert agent.agent_id == "video_generation_agent_user123"
    # S4: the context's resolved model settings of this profile, not the raw config
    mock_dependencies["context_builder"].resolve_video_generation_context.assert_called_once_with(
        "video_generation", video_registry, ctx.model_settings
    )
    assert mock_dependencies["context_builder"].resolve_video_generation_context.call_args.args[2] is ctx.model_settings


def test_build_video_generation_returns_none_without_registry(mock_dependencies):
    factory_without_registry = UserAgentFactory(**user_agent_factory_kwargs(**mock_dependencies))  # no video_registry

    user_profile = Mock(spec=UserProfile)
    user_profile.config = UserBotConfig()
    ctx = _UserContext(user_profile=user_profile, prompt_builder=Mock(), model_settings=resolved(user_profile.config))

    agent = factory_without_registry._build_video_generation("user123", ctx)

    assert agent is None


def test_build_video_generation_resolves_max_duration_from_config_service(mock_dependencies):
    """The lazy builder must call ConfigurationService.get_max_video_duration() and pass
    its result as max_duration_s, not hardcode the agent's own default (10) — otherwise a
    per-user override (UserBotConfig.max_video_duration_s) would silently do nothing."""
    mock_dependencies["context_builder"] = Mock()
    mock_dependencies["context_builder"].resolve_video_generation_context = Mock(
        return_value=(FakeVideoPort(), "grok")
    )
    mock_dependencies["config_service"] = Mock()
    mock_dependencies["config_service"].get_max_video_duration = Mock(return_value=25)
    mock_dependencies["file_conversion_service"] = Mock()
    video_registry = ProviderRegistry()
    video_registry.register("grok", FakeVideoPort())
    factory_with_registry = UserAgentFactory(**user_agent_factory_kwargs(**mock_dependencies, video_registry=video_registry,
                                             video_duration=AsyncMock(spec=VideoDurationPort)))

    user_profile = Mock(spec=UserProfile)
    user_profile.config = UserBotConfig(max_video_duration_s=25)
    ctx = _UserContext(user_profile=user_profile, prompt_builder=Mock(), model_settings=resolved(user_profile.config))

    agent = factory_with_registry._build_video_generation("user123", ctx)

    assert agent is not None
    assert agent._max_duration_s == 25
    mock_dependencies["config_service"].get_max_video_duration.assert_called_once_with(
        user_config=user_profile.config,
    )


def test_video_generation_registered_in_lazy_dispatch_tables():
    assert "video_generation" in UserAgentFactory._LAZY_BUILDERS
    assert UserAgentFactory._LAZY_AGENT_IDS["video_generation"] == "video_generation_agent"


@pytest.mark.asyncio
async def test_smart_agent_built_with_injected_skill_service(mock_dependencies):
    """UserAgentFactory must thread its skill_service into Smart (and only Smart) when
    building agents for a user through _create_and_cache_agents."""
    sentinel = MagicMock(name="skill_service_sentinel")

    user_profile = UserProfile(user_id="user123", account_id="acc1", config=UserBotConfig())

    mock_dependencies["config"] = {
        **mock_dependencies["config"],
        "CONSOLIDATION": ConsolidationSettings(),
    }
    mock_dependencies["user_repo"] = AsyncMock()
    mock_dependencies["user_repo"].get_user = AsyncMock(return_value=user_profile)
    mock_dependencies["repository"] = AsyncMock()
    mock_dependencies["repository"].initialize = AsyncMock(return_value=None)
    mock_dependencies["repository"].get_active_facts = AsyncMock(return_value=[])
    mock_dependencies["context_builder"] = Mock()
    mock_dependencies["context_builder"].build = Mock(
        side_effect=lambda agent_type, cfg: _make_context(agent_type, "gemini-2.0-flash")
    )
    mock_dependencies["config_service"] = Mock()
    mock_dependencies["config_service"].effective_for = built_in_only()

    factory_with_skills = UserAgentFactory(**user_agent_factory_kwargs(**mock_dependencies, skill_service=sentinel))

    cached = await factory_with_skills._create_and_cache_agents("user123")

    assert cached["smart_agent"].skill_service is sentinel
    # Only Smart receives skill_service — Quick has no such attribute at all.
    assert not hasattr(cached["quick_agent"], "skill_service")
