"""
Smoke test for ServiceContainer wiring.

Guards against the class of bug where a service gets silently constructed
without a required port dependency because the parameter has an `Optional`
default. Not a logic test — only checks that the composition root wires
critical collaborators through to the services that need them.

Motivated by the 2026-04-13 incident where EmailIndexingService was
instantiated without `oauth=`, causing daily `oauth not configured`
warnings and no email indexing runs until the wiring was fixed.
"""

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.composition.deploy_topology import build_deploy_topology
from src.composition.service_container import ServiceContainer
from src.config.environment import EnvironmentConfig
from src.domain.settings import ConsolidationSettings
from src.ports.account_repository import AccountRepository
from tests.support.aes_gcm_cipher import AesGcmTestCipher


@pytest.fixture
def fake_config():
    """
    Minimal config dict covering every key ServiceContainer reads on init.

    API keys are dummy strings — LLM/embedding adapters must accept them
    at construction time without making network calls. Optional providers
    (Grok/OpenAI/MS Todo) are intentionally omitted to exercise the
    graceful-skip branches.
    """
    return {
        "GEMINI_API_KEY": "dummy-gemini-key",
        "ANTHROPIC_API_KEY": "dummy-claude-key",
        "GOOGLE_OAUTH_CLIENT_ID": "dummy-google-client-id",
        "GOOGLE_OAUTH_CLIENT_SECRET": "dummy-google-client-secret",
        "CONSOLIDATION": ConsolidationSettings(),
        "GCS_MEDIA_BUCKET": "",
    }


@pytest.fixture
def container(monkeypatch, fake_config):
    """Construct a real ServiceContainer with fake config + mocked db_client."""
    monkeypatch.setenv("APP_ENV", "test")
    env_config = EnvironmentConfig()
    db_client = MagicMock(name="firestore_db_client")
    account_repo = AsyncMock(spec=AccountRepository)
    return ServiceContainer(
        cipher=AesGcmTestCipher(),
        config=fake_config,
        db_client=db_client,
        env_config=env_config, deploy_topology=build_deploy_topology({}, env_config),
        account_repo=account_repo,
    )


class TestServiceContainerWiring:
    """
    Each assertion protects a composition invariant that is NOT unit-testable
    at the service level: the service under test cannot tell whether its
    optional-port parameter was injected or left at the default None.
    """

    def test_email_indexing_service_has_oauth_port(self, container):
        """
        Regression guard for 2026-04-13: EmailIndexingService was constructed
        without oauth=, silently returning "oauth not configured" on every
        worker call path.
        """
        assert container.email_indexing_service is not None
        assert container.email_indexing_service._oauth is container.oauth_credentials

    def test_email_indexing_service_gets_the_ops_alert_sink(self, monkeypatch, fake_config):
        """A classifier failure alerts through the ops webhook the container was given."""
        monkeypatch.setenv("APP_ENV", "test")
        webhook = MagicMock(name="alert_webhook")
        built = ServiceContainer(
            cipher=AesGcmTestCipher(),
            config=fake_config,
            db_client=MagicMock(),
            env_config=EnvironmentConfig(), deploy_topology=build_deploy_topology({}, EnvironmentConfig()),
            account_repo=AsyncMock(spec=AccountRepository),
            alert_webhook=webhook,
        )
        assert built.email_indexing_service._alert_sink is webhook

    def test_email_search_service_has_oauth_port(self, container):
        """Same structural guard for the sibling EmailSearchService."""
        assert container.email_search_service is not None
        assert container.email_search_service._oauth is container.oauth_credentials

    def test_email_review_service_has_oauth_port(self, container):
        """Same structural guard for EmailReviewService."""
        assert container.email_review_service is not None
        assert container.email_review_service._oauth is container.oauth_credentials

    def test_biographical_context_circular_dep_resolved(self, container):
        """
        BiographicalContextService has a deferred repository injection
        (constructed with None, then resolved via set_repository after
        FirestoreFactRepository is built). Verify the circular dep
        is actually wired at the end of ServiceContainer.__init__.
        """
        bio = container.biographical_context_service
        assert bio is not None
        assert bio._repo is container.repository

    def test_registry_contains_core_providers(self, container):
        """
        Gemini + Claude must always be registered (required keys are in
        fake_config). Grok and OpenAI are absent → registry should NOT
        contain them, which exercises the skip branches in _init_grok /
        _init_openai.
        """
        assert container.registry.get("gemini") is not None
        assert container.registry.get("claude") is not None
        # Grok/OpenAI keys not in fake_config → skipped
        assert container.grok_service is None
        assert container.openai_service is None

    def test_ms_todo_adapter_absent_when_creds_missing(self, container):
        """
        MS To Do adapter is conditional on MICROSOFT_TODO_CLIENT_ID/SECRET.
        Absent in fake_config → adapter + task_indexing both None.
        """
        assert container.ms_todo_adapter is None
        assert container.task_indexing is None

    def test_file_storage_absent_when_bucket_missing(self, container):
        """GCS_MEDIA_BUCKET="" → file_storage + file_conversion_service both None."""
        assert container.file_storage is None
        assert container.file_conversion_service is None

    def test_prompt_content_store_absent_by_default(self, container):
        """No DEBUG_PROMPTS + no dataset → capture off → store is None."""
        assert container.prompt_content_store is None

    def test_skill_service_is_wired(self, container):
        from src.adapters.firestore_skill_repository import FirestoreSkillRepository
        from src.services.skill_service import SkillService

        assert isinstance(container.skill_service, SkillService)
        assert isinstance(container.skill_service._repo, FirestoreSkillRepository)
        assert container.skill_service._security is not None
        assert container.agent_services().skill_service is container.skill_service

    def test_skill_service_has_system_skills_loaded(self, container):
        """System skills are read from the repo's src/skills/smart/ tree at startup
        (filesystem_skill_loader.load_system_skills) and must be visible via is_system()
        — otherwise $skill save would silently let a user shadow a real system skill
        that SkillService never learned about.
        """
        assert container.skill_service.is_system("skill-creator") is True
        assert container.skill_service.is_system("not-a-real-skill") is False


class TestPromptCaptureFlag:
    """DEBUG_PROMPTS is the global capture switch; it gates whether the store is
    wired at all. The wired adapter is BigQuery."""

    @staticmethod
    def _build(monkeypatch, fake_config, **overrides):
        monkeypatch.setenv("APP_ENV", "test")
        cfg = {**fake_config, **overrides}
        return ServiceContainer(
            cipher=AesGcmTestCipher(),
            config=cfg,
            db_client=MagicMock(),
            env_config=EnvironmentConfig(), deploy_topology=build_deploy_topology({}, EnvironmentConfig()),
            account_repo=AsyncMock(spec=AccountRepository),
        )

    def test_off_with_dataset_means_no_store(self, monkeypatch, fake_config):
        # Flag is the decider: dataset present but flag off → still None.
        c = self._build(
            monkeypatch, fake_config,
            DEBUG_PROMPTS="false", BIGQUERY_PROMPT_DATASET="ds",
        )
        assert c.prompt_content_store is None

    def test_on_without_dataset_means_no_store(self, monkeypatch, fake_config):
        # Flag on but no dataset to write to → None (dataset is required config).
        c = self._build(
            monkeypatch, fake_config,
            DEBUG_PROMPTS="true", BIGQUERY_PROMPT_DATASET="",
        )
        assert c.prompt_content_store is None

    def test_on_with_dataset_wires_bigquery(self, monkeypatch, fake_config):
        from src.adapters.bigquery_prompt_content_adapter import BigQueryPromptContentAdapter
        c = self._build(
            monkeypatch, fake_config,
            DEBUG_PROMPTS="true", BIGQUERY_PROMPT_DATASET="ds",
            GOOGLE_CLOUD_PROJECT="proj",
        )
        assert isinstance(c.prompt_content_store, BigQueryPromptContentAdapter)


class TestThresholdResolverWiring:
    """The session store's sliding window (CONFIG_OVERRIDE_HIERARCHY_RFC §5 S3): ServiceContainer hands it a
    ConsolidationWindowResolver over its ConfigurationService, which asks the companion window override (Task 7's
    CompanionWindowResolver, ServiceContainer's optional constructor param) first and else serves the resolved SYSTEM
    consolidation settings."""

    async def test_threshold_resolver_forwarded_to_session_store(self, monkeypatch, fake_config):
        monkeypatch.setenv("APP_ENV", "test")
        env_config = EnvironmentConfig()
        db_client = MagicMock(name="firestore_db_client")
        account_repo = AsyncMock(spec=AccountRepository)
        resolver = AsyncMock(return_value=(7, 3))

        container = ServiceContainer(
            cipher=AesGcmTestCipher(),
            config=fake_config, db_client=db_client, env_config=env_config, deploy_topology=build_deploy_topology({}, env_config),
            account_repo=account_repo, threshold_resolver=resolver,
        )

        # the companion resolver given to the container is the one the store's window asks first, for that session
        assert await container.session_store.threshold_resolver("usr-1:C1") == (7, 3)
        resolver.assert_awaited_once_with("usr-1:C1")

    async def test_no_threshold_resolver_defaults_to_none(self, container):
        """The `container` fixture builds without threshold_resolver=: no companion override, so the store's window is
        the resolved SYSTEM consolidation settings of the container's own ConfigurationService (S3 replaces the old
        None, which left the store on its global defaults)."""
        system = await container.config_service.effective_for_system()
        assert await container.session_store.threshold_resolver("usr-1:C1") == (
            system.consolidation_threshold, system.consolidation_batch_size)
