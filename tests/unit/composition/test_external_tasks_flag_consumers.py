"""The external task queue's flag has one reader: `ConfigurationService.effective_for` (CONFIG_OVERRIDE_HIERARCHY_RFC §4.4).
The three consumers (the task service, the MCP authorization of the task queue's resource and the agent factory's build of
Smart) are run over the real resolver with a SYSTEM level and an ACCOUNT level, the user's own profile setting nothing:
the flag they act on is the one the resolver gives, never the profile's field."""
from types import SimpleNamespace
from typing import Optional
from unittest.mock import AsyncMock, Mock

import pytest

from src.adapters.fact_management_adapter import FactManagementAdapter
from src.adapters.firestore_account_repo import FirestoreAccountRepository
from src.adapters.firestore_mcp_client_repository import FirestoreMCPClientRepository
from src.adapters.firestore_user_repo import FirestoreUserRepository
from src.composition.mcp_setup import SCOPE_OF
from src.composition.user_agent_factory import UserAgentFactory
from src.domain.billing import BillingAccount
from src.domain.config_resolution import BuiltInConfig, SystemEntry
from src.domain.external_task_refusal import ExternalTaskRefused, TaskRefusal
from src.domain.mcp import MCPClient
from src.domain.settings import ConsolidationSettings
from src.domain.user import UserBotConfig, UserProfile
from src.services.configuration_service import ConfigurationService
from src.services.external_task_service import ExternalTaskService
from src.services.inactive_user_check import InactiveUserCheck
from src.services.mcp_authorization_service import AuthorizationParams, MCPAuthError, MCPAuthorizationService
from datetime import datetime, timezone
from tests.support.aes_gcm_cipher import AesGcmTestCipher
from tests.support.external_task_stores import FakeExternalTaskStore, FakeExternalWorkerStore
from tests.support.firestore_eval import EvalDb
from tests.support.mcp_gate_fakes import ALLOWED_EMAIL, FakeUserRepo, FakeWhitelistRepo
from tests.support.recording_task_queue import make_task_queue
from tests.support.system_config_store import FakeSystemConfigStore
from tests.unit.services.test_user_agent_factory import _make_context
from tests.support.agent_services_kit import user_agent_factory_kwargs

FLAG = "external_tasks_enabled"
USER_ID, ACCOUNT_ID = "usr-1", "acc-1"

# (the SYSTEM level's value, the ACCOUNT level's value, the flag the user ends up with)
LEVELS = [
    pytest.param(None, None, False, id="nothing-set-is-the-built-in-off"),
    pytest.param(True, None, True, id="system-on"),
    pytest.param(True, False, False, id="account-off-over-system-on"),
    pytest.param(None, True, True, id="account-on"),
]


class Accounts:
    def __init__(self, account_flag: Optional[bool]) -> None:
        self._account = BillingAccount(account_id=ACCOUNT_ID, account_defaults=UserBotConfig(external_tasks_enabled=account_flag))

    async def get_account(self, account_id: str) -> Optional[BillingAccount]:
        return self._account if account_id == ACCOUNT_ID else None


def resolver(users, system_flag: Optional[bool], account_flag: Optional[bool]) -> ConfigurationService:
    store = FakeSystemConfigStore({FLAG: SystemEntry(system_flag, False)} if system_flag is not None else {})
    return ConfigurationService(user_repo=users, account_repo=Accounts(account_flag), built_in=BuiltInConfig(intent_access={}),
                                system_store=store)


@pytest.mark.parametrize("system_flag, account_flag, expected", LEVELS)
async def test_the_task_service_acts_on_the_resolved_flag(system_flag, account_flag, expected):
    db = EvalDb()
    users = FirestoreUserRepository(db, SimpleNamespace(domain_users_collection="users", is_production=False),
                                    FirestoreAccountRepository(db, "accounts"))
    await users.create_user(UserProfile(user_id=USER_ID, account_id=ACCOUNT_ID, email="alex@example.com", display_name="Alex"))
    queue, _client = make_task_queue()
    service = ExternalTaskService(FakeExternalTaskStore(), FakeExternalWorkerStore(), queue, users, InactiveUserCheck(users),
                                  digest_key=bytes(range(32)),
                                  effective_config=resolver(users, system_flag, account_flag).effective_for)

    if expected:
        assert await service.list_tasks(USER_ID) == []
    else:
        with pytest.raises(ExternalTaskRefused) as refused:
            await service.list_tasks(USER_ID)
        assert refused.value.reason is TaskRefusal.NOT_ENABLED


@pytest.mark.parametrize("system_flag, account_flag, expected", LEVELS)
async def test_the_task_queue_grant_follows_the_resolved_flag(system_flag, account_flag, expected):
    facts, tasks = "https://mcp.example.test/mcp", "https://mcp.example.test/tasks-mcp"
    redirect = "https://claude.ai/api/mcp/auth_callback"
    users = FakeUserRepo({USER_ID: ALLOWED_EMAIL})
    users.users[USER_ID].account_id = ACCOUNT_ID
    env = SimpleNamespace(mcp_oauth_clients_collection="c", mcp_auth_codes_collection="a", mcp_refresh_tokens_collection="r")
    service = MCPAuthorizationService(
        FirestoreMCPClientRepository(EvalDb(), env, cipher=AesGcmTestCipher(), digest_key=bytes(range(32))),
        jwt_secret="tasks-grant-jwt-secret-0123456789abcdef-xyz", mcp_resource_uri=facts,
        drive_resource_uri="https://mcp.example.test/drive-mcp", scope_of=SCOPE_OF,
        consent_base_url="https://mcp.example.test/mcp/consent", allowed_redirect_hosts=("claude.ai",),
        user_repo=users, whitelist_repo=FakeWhitelistRepo(),
        effective_config=resolver(users, system_flag, account_flag).effective_for)
    client = MCPClient(client_id="c1", client_secret="s", redirect_uris=[redirect], scope="external_tasks",
                       created_at=datetime.now(timezone.utc))
    url = await service.build_consent_redirect(client, AuthorizationParams(
        redirect_uri=redirect, code_challenge="c" * 43, scopes=[], state="x", resource=tasks))
    consent = url.split("req=", 1)[1]

    if expected:
        code, _ = await service.issue_auth_code_for_consent(consent, user_id=USER_ID, account_id=ACCOUNT_ID, worker_id="w1")
        assert code
    else:
        with pytest.raises(MCPAuthError):
            await service.issue_auth_code_for_consent(consent, user_id=USER_ID, account_id=ACCOUNT_ID, worker_id="w1")


@pytest.mark.parametrize("system_flag, account_flag, expected", LEVELS)
async def test_the_factory_builds_smart_with_the_resolved_flag(system_flag, account_flag, expected):
    profile = UserProfile(user_id=USER_ID, account_id=ACCOUNT_ID, config=UserBotConfig())
    users = AsyncMock()
    users.get_user = AsyncMock(return_value=profile)
    accounts = Accounts(account_flag)
    config_service = Mock()
    for name, value in (("get_semantic_search_limit", 10), ("get_biographical_cache_limit", 10),
                        ("get_principles_cache_limit", 10), ("get_history_recent_full_turns", 2)):
        setattr(config_service, name, Mock(return_value=value))
    config_service.effective_for = resolver(users, system_flag, account_flag).effective_for
    context_builder = Mock()
    context_builder.build = Mock(side_effect=lambda agent_type, cfg: _make_context(agent_type, "gemini-2.0-flash"))
    repository = AsyncMock()
    repository.get_active_facts = AsyncMock(return_value=[])
    deps = {"config": {"GEMINI_API_KEY": "k", "ANTHROPIC_API_KEY": "k", "CONSOLIDATION": ConsolidationSettings()},
            "deploy_topology": Mock(), "coordinator": Mock(), "user_repo": users, "account_repo": accounts,
            "session_store": Mock(), "embedding_service": Mock(), "fact_search": Mock(), "repository": repository,
            "config_service": config_service, "biographical_context_service": Mock(), "context_builder": context_builder,
            "assembly_service": None, "fact_management_adapter_factory": Mock(return_value=Mock(spec=FactManagementAdapter)), "email_search_service": Mock()}
    factory = UserAgentFactory(**user_agent_factory_kwargs(**deps))

    cached = await factory._create_and_cache_agents(USER_ID)

    assert cached["smart_agent"]._external_tasks_enabled is expected
