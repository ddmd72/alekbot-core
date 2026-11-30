"""ServiceContainer hands its config stack the values production gives it (mutants 4c4812c6, e130edcf, fd7935e4, d821390e)."""
from unittest.mock import AsyncMock, MagicMock

from src.composition.deploy_topology import build_deploy_topology
from src.composition.service_container import ServiceContainer
from src.config.environment import EnvironmentConfig
from src.domain.settings import ConsolidationSettings
from src.ports.account_repository import AccountRepository
from tests.support.aes_gcm_cipher import AesGcmTestCipher


def _container(monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    env = EnvironmentConfig()
    db = MagicMock(name="db")
    accounts = AsyncMock(spec=AccountRepository)
    config = {"GEMINI_API_KEY": "k", "ANTHROPIC_API_KEY": "k", "GOOGLE_OAUTH_CLIENT_ID": "k",
              "GOOGLE_OAUTH_CLIENT_SECRET": "k", "GCS_MEDIA_BUCKET": "",
              "CONSOLIDATION": ConsolidationSettings(threshold=31, batch_size=17)}
    c = ServiceContainer(cipher=AesGcmTestCipher(), config=config, db_client=db, env_config=env,
                         deploy_topology=build_deploy_topology({}, env), account_repo=accounts)
    return c, db, env, accounts


def test_system_config_store_opens_the_environments_collection(monkeypatch):
    """Kills 4c4812c6: a None collection name."""
    _, db, env, _ = _container(monkeypatch)
    db.collection.assert_any_call(env.system_config_collection)


def test_own_user_store_gets_the_account_repository(monkeypatch):
    """Kills e130edcf: the fallback user store built without the account repository."""
    c, _, _, accounts = _container(monkeypatch)
    assert c.config_service._user_repo.account_repo is accounts


def test_built_in_floor_carries_consolidation_settings_and_catalogue(monkeypatch):
    """Kills fd7935e4 (no consolidation scalars) and d821390e (no registry: no provider models)."""
    c, _, _, _ = _container(monkeypatch)
    built_in = c.config_service._built_in
    assert sorted(built_in.scalars.values()) == [17, 31]
    assert {"gemini", "claude"} <= set(built_in.catalogue.models)
