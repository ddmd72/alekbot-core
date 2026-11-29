"""
Unit tests for AuthenticationService (OAuth Multi-Tenant Session 4).

RFC: docs/10_rfcs/MULTI_TENANT_OAUTH_RFC.md
"""
import pytest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from datetime import datetime

from src.services.authentication_service import AuthenticationService
from src.services.auth_provider_registry import AuthProviderRegistry
from src.ports.auth_port import TokenClaims, OAuthTokens, OAuthUserInfo
from src.domain.user import UserProfile, UserBotConfig
from src.domain.billing import BillingAccount, AccountTier
from src.domain.whitelist import WhitelistEntry
from src.adapters.firestore_account_repo import FirestoreAccountRepository
from src.adapters.firestore_user_repo import FirestoreUserRepository
from src.domain.config_resolution import BuiltInConfig, level_value
from src.domain.field_update import stored_at
from src.domain.setting_registry import REGISTRY, Level
from tests.support.firestore_eval import EvalDb


# ============================================================================
# Fixtures
# ============================================================================
@pytest.fixture
def mock_auth_registry():
    """Mock AuthProviderRegistry."""
    registry = Mock(spec=AuthProviderRegistry)

    mock_provider = Mock()
    mock_provider.get_provider_name.return_value = "firebase"
    registry.get_provider.return_value = mock_provider

    return registry, mock_provider


@pytest.fixture
def mock_user_repo():
    """Mock UserRepository."""
    return Mock()


@pytest.fixture
def mock_account_repo():
    """Mock AccountRepository."""
    return Mock()


@pytest.fixture
def mock_whitelist_repo():
    """Mock WhitelistRepository admitting every @example.com identity used below.

    The whitelist gate is a precondition of every OAuth sign-in; its own
    behaviour is covered in test_authentication_service_whitelist.py.
    """
    repo = Mock()
    repo.get_whitelist = AsyncMock(return_value=WhitelistEntry(
        allowed_emails=set(), allowed_domains={"example.com"},
    ))
    return repo


@pytest.fixture
def auth_service(mock_auth_registry, mock_user_repo, mock_account_repo, mock_whitelist_repo):
    """Create AuthenticationService with mocked dependencies."""
    registry, _ = mock_auth_registry
    return AuthenticationService(registry, mock_user_repo, mock_account_repo, mock_whitelist_repo)


# ============================================================================
# OAuth Callback Tests
# ============================================================================
@pytest.mark.asyncio
async def test_handle_oauth_callback_existing_user(auth_service, mock_auth_registry, mock_user_repo, mock_account_repo):
    """Test OAuth callback with existing user."""
    _, mock_provider = mock_auth_registry

    # Mock OAuth provider responses
    mock_provider.exchange_code_for_tokens = AsyncMock(return_value=OAuthTokens(
        access_token="test-access",
        id_token="test-id",
        expires_in=3600,
    ))

    mock_provider.verify_token = AsyncMock(return_value=TokenClaims(
        sub="firebase-123",
        iss="https://securetoken.google.com/test",
        aud="test",
        exp=datetime.now(),
        iat=datetime.now(),
        email="test@example.com",
        email_verified=True,
    ))

    mock_provider.get_user_info = AsyncMock(return_value=OAuthUserInfo(
        sub="firebase-123",
        email="test@example.com",
        name="Test User",
    ))

    # Mock existing user
    existing_user = UserProfile(
        user_id="user-1",
        external_user_id="firebase|firebase-123",
        email="test@example.com",
        display_name="Test User",
        account_id="account-1",
    )

    mock_user_repo.get_user_by_external_id = AsyncMock(return_value=existing_user)
    mock_user_repo.update_user_fields = AsyncMock(return_value=existing_user)

    # Mock account
    mock_account = BillingAccount(account_id="account-1", tier=AccountTier.FREE, iam_policy={"user-1": "owner"})
    mock_account_repo.get_account = AsyncMock(return_value=mock_account)

    # Call handle_oauth_callback
    user, account, tokens = await auth_service.handle_oauth_callback(
        code="test-code",
        redirect_uri="http://localhost/callback",
    )

    assert user.user_id == "user-1"
    assert account.account_id == "account-1"
    assert tokens.access_token == "test-access"

    # Field-level refresh (owner decision O3): only auth_metadata is written, never the whole profile.
    mock_user_repo.update_user_fields.assert_called_once()
    (updated_arg, fields), _ = mock_user_repo.update_user_fields.call_args
    assert updated_arg.user_id == "user-1"
    assert updated_arg.email == "test@example.com"
    assert tuple(fields) == ("auth_metadata",)
    assert (updated_arg.auth_metadata["email"], updated_arg.auth_metadata["name"]) == ("test@example.com", "Test User")
    mock_user_repo.create_user.assert_not_called()


@pytest.mark.asyncio
async def test_handle_oauth_callback_new_user(auth_service, mock_auth_registry, mock_user_repo, mock_account_repo):
    """Test OAuth callback with new user registration."""
    _, mock_provider = mock_auth_registry

    # Mock OAuth provider responses
    mock_provider.exchange_code_for_tokens = AsyncMock(return_value=OAuthTokens(
        access_token="test-access",
        id_token="test-id",
        expires_in=3600,
    ))

    mock_provider.verify_token = AsyncMock(return_value=TokenClaims(
        sub="firebase-456",
        iss="https://securetoken.google.com/test",
        aud="test",
        exp=datetime.now(),
        iat=datetime.now(),
        email="newuser@example.com",
        email_verified=True,
    ))

    mock_provider.get_user_info = AsyncMock(return_value=OAuthUserInfo(
        sub="firebase-456",
        email="newuser@example.com",
        name="New User",
    ))

    # Mock no existing user
    mock_user_repo.get_user_by_external_id = AsyncMock(return_value=None)
    mock_user_repo.get_user_by_email = AsyncMock(return_value=None)  # no email collision

    # Mock user/account creation
    new_user = UserProfile(user_id="user-2", external_user_id="firebase|firebase-456", email="newuser@example.com", account_id="account-2")
    new_account = BillingAccount(account_id="account-2", tier=AccountTier.FREE, iam_policy={"user-2": "owner"})

    mock_account_repo.create_account = AsyncMock(return_value=new_account)
    mock_user_repo.create_user = AsyncMock(return_value=new_user)
    mock_account_repo.get_account = AsyncMock(return_value=new_account)

    # Call handle_oauth_callback
    user, account, tokens = await auth_service.handle_oauth_callback(
        code="test-code",
        redirect_uri="http://localhost/callback",
    )

    assert user.user_id == "user-2"
    assert account.account_id == "account-2"

    mock_account_repo.create_account.assert_called_once()
    (account_arg,), _ = mock_account_repo.create_account.call_args
    assert account_arg.tier == AccountTier.FREE

    mock_user_repo.create_user.assert_called_once()
    (user_arg,), _ = mock_user_repo.create_user.call_args
    assert user_arg.email == "newuser@example.com"
    assert user_arg.external_user_id == "firebase|firebase-456"


# ============================================================================
# User Registration Tests
# ============================================================================
@pytest.mark.asyncio
async def test_register_new_user(auth_service, mock_user_repo, mock_account_repo):
    """Test new user registration creates account and user."""
    user_info = OAuthUserInfo(
        sub="firebase-789",
        email="test@example.com",
        name="Test User",
    )

    claims = TokenClaims(
        sub="firebase-789",
        iss="https://securetoken.google.com/test",
        aud="test",
        exp=datetime.now(),
        iat=datetime.now(),
        email="test@example.com",
    )

    # Mock account/user creation
    mock_account_repo.create_account = AsyncMock(return_value=Mock(account_id="account-3"))
    mock_user_repo.create_user = AsyncMock(return_value=Mock(user_id="user-3"))

    # Call register_new_user
    user = await auth_service.register_new_user(
        external_user_id="firebase|firebase-789",
        user_info=user_info,
        claims=claims,
    )

    assert user.user_id == "user-3"

    mock_account_repo.create_account.assert_called_once()
    (reg_account_arg,), _ = mock_account_repo.create_account.call_args
    assert reg_account_arg.tier == AccountTier.FREE

    mock_user_repo.create_user.assert_called_once()
    (reg_user_arg,), _ = mock_user_repo.create_user.call_args
    assert reg_user_arg.email == "test@example.com"
    assert reg_user_arg.external_user_id == "firebase|firebase-789"


@pytest.mark.asyncio
async def test_register_new_user_stores_no_account_level_and_no_inherited_user_value(mock_auth_registry, mock_whitelist_repo):
    """Creation is sparse (CONFIG_OVERRIDE_HIERARCHY_RFC §4.3): the new account has no account_defaults, and the new
    user's stored config holds no value for any inherited registry key, so a SYSTEM or ACCOUNT value reaches them."""
    db = EvalDb()
    accounts = FirestoreAccountRepository(db, "reg_accounts")
    users = FirestoreUserRepository(db, SimpleNamespace(domain_users_collection="reg_users", is_production=False),
                                    accounts)
    registry, _ = mock_auth_registry
    service = AuthenticationService(registry, users, accounts, mock_whitelist_repo)
    claims = TokenClaims(sub="firebase-790", iss="https://securetoken.google.com/test", aud="test",
                         exp=datetime.now(), iat=datetime.now(), email="robin@example.net")

    user = await service.register_new_user("firebase|firebase-790", OAuthUserInfo(sub="firebase-790",
                                           email="robin@example.net", name="Robin"), claims)

    account_doc = db.collection("reg_accounts").docs[user.account_id]
    assert account_doc["account_defaults"] is None
    user_doc = db.collection("reg_users").docs[user.user_id]
    built_in = BuiltInConfig(intent_access={"generate_image": True, "tutor_chat": True})
    stored_user = await users.get_user(user.user_id)
    for decl in (d for d in REGISTRY if d.inherited and Level.USER in d.levels):
        for member in built_in.members(decl):
            assert stored_at(user_doc, decl.stored_path(Level.USER, member)) is None, decl.key
            assert level_value(stored_user.config, decl, member) is None, decl.key
    assert not user_doc["config"]["intent_access"]


# ============================================================================
# Platform Linking Tests
# ============================================================================
@pytest.mark.asyncio
async def test_link_platform_identity(auth_service, mock_user_repo):
    """Test linking Slack/Telegram identity to existing user."""
    updated_user = UserProfile(
        user_id="user-1",
        external_user_id="firebase|abc",
        platform_identities={"slack": "U123456"},
    )

    mock_user_repo.link_platform_identity = AsyncMock(return_value=updated_user)

    user = await auth_service.link_platform_identity(
        user_id="user-1",
        platform="slack",
        platform_user_id="U123456",
    )

    assert user.platform_identities["slack"] == "U123456"
    mock_user_repo.link_platform_identity.assert_called_once_with(
        user_id="user-1", platform="slack", platform_user_id="U123456"
    )


# ============================================================================
# Error branches in handle_oauth_callback()
# ============================================================================

def _base_provider_setup(mock_provider, *, sub="firebase-sub1", email="u@example.com"):
    """Set up common provider mocks for a clean flow."""
    mock_provider.exchange_code_for_tokens = AsyncMock(return_value=OAuthTokens(
        access_token="tok", id_token="id-tok", expires_in=3600,
    ))
    mock_provider.verify_token = AsyncMock(return_value=TokenClaims(
        sub=sub, iss="https://s", aud="test",
        exp=datetime.now(), iat=datetime.now(), email=email, email_verified=True,
    ))
    mock_provider.get_user_info = AsyncMock(return_value=OAuthUserInfo(
        sub=sub, email=email, name="User",
    ))


@pytest.mark.asyncio
async def test_token_exchange_failure_raises(auth_service, mock_auth_registry):
    _, mock_provider = mock_auth_registry
    mock_provider.exchange_code_for_tokens = AsyncMock(side_effect=RuntimeError("network"))
    with pytest.raises(ValueError, match="Failed to exchange"):
        await auth_service.handle_oauth_callback("code", "http://cb")


@pytest.mark.asyncio
async def test_token_verification_failure_raises(auth_service, mock_auth_registry):
    _, mock_provider = mock_auth_registry
    mock_provider.exchange_code_for_tokens = AsyncMock(return_value=OAuthTokens(
        access_token="tok", id_token="id-tok", expires_in=3600,
    ))
    mock_provider.verify_token = AsyncMock(side_effect=RuntimeError("bad sig"))
    with pytest.raises(ValueError, match="Failed to verify"):
        await auth_service.handle_oauth_callback("code", "http://cb")


@pytest.mark.asyncio
async def test_user_info_fetch_fails_falls_back_to_claims(
    auth_service, mock_auth_registry, mock_user_repo, mock_account_repo
):
    _, mock_provider = mock_auth_registry
    mock_provider.exchange_code_for_tokens = AsyncMock(return_value=OAuthTokens(
        access_token="tok", id_token="id-tok", expires_in=3600,
    ))
    mock_provider.verify_token = AsyncMock(return_value=TokenClaims(
        sub="s1", iss="https://s", aud="test",
        exp=datetime.now(), iat=datetime.now(), email="u@example.com", email_verified=True,
    ))
    mock_provider.get_user_info = AsyncMock(side_effect=RuntimeError("provider down"))

    user = UserProfile(user_id="u1", email="u@example.com", account_id="acc1")
    mock_user_repo.get_user_by_external_id = AsyncMock(return_value=user)
    mock_user_repo.update_user_fields = AsyncMock(return_value=user)
    account = BillingAccount(account_id="acc1", tier=AccountTier.FREE, iam_policy={})
    mock_account_repo.get_account = AsyncMock(return_value=account)

    result_user, _, _ = await auth_service.handle_oauth_callback("code", "http://cb")
    assert result_user.user_id == "u1"


@pytest.mark.asyncio
async def test_update_user_exception_reraises(
    auth_service, mock_auth_registry, mock_user_repo
):
    _, mock_provider = mock_auth_registry
    _base_provider_setup(mock_provider)
    user = UserProfile(user_id="u1", email="u@example.com", account_id="acc1")
    mock_user_repo.get_user_by_external_id = AsyncMock(return_value=user)
    mock_user_repo.update_user_fields = AsyncMock(side_effect=RuntimeError("firestore"))
    with pytest.raises(RuntimeError, match="firestore"):
        await auth_service.handle_oauth_callback("code", "http://cb")


@pytest.mark.asyncio
async def test_email_link_existing_user_by_email(
    auth_service, mock_auth_registry, mock_user_repo, mock_account_repo
):
    _, mock_provider = mock_auth_registry
    _base_provider_setup(mock_provider, sub="s2", email="known@example.com")
    mock_user_repo.get_user_by_external_id = AsyncMock(return_value=None)  # no external_id match
    existing = UserProfile(user_id="u-existing", email="known@example.com", account_id="acc2")
    mock_user_repo.get_user_by_email = AsyncMock(return_value=existing)
    mock_user_repo.update_user_fields = AsyncMock(return_value=existing)
    account = BillingAccount(account_id="acc2", tier=AccountTier.FREE, iam_policy={})
    mock_account_repo.get_account = AsyncMock(return_value=account)

    user, _, _ = await auth_service.handle_oauth_callback("code", "http://cb")
    assert user.user_id == "u-existing"
    mock_user_repo.update_user_fields.assert_called_once()
    written, fields = mock_user_repo.update_user_fields.call_args[0]
    assert written is existing and written.external_user_id == "firebase|s2"
    assert set(fields) == {"external_user_id", "auth_metadata"}


@pytest.mark.asyncio
async def test_missing_account_id_raises(
    auth_service, mock_auth_registry, mock_user_repo
):
    _, mock_provider = mock_auth_registry
    _base_provider_setup(mock_provider)
    # User has no account_id
    user = UserProfile(user_id="u-noact", email="u@example.com", account_id="")
    mock_user_repo.get_user_by_external_id = AsyncMock(return_value=user)
    mock_user_repo.update_user_fields = AsyncMock(return_value=user)
    with pytest.raises(ValueError, match="no account_id"):
        await auth_service.handle_oauth_callback("code", "http://cb")


@pytest.mark.asyncio
async def test_account_not_found_raises(
    auth_service, mock_auth_registry, mock_user_repo, mock_account_repo
):
    _, mock_provider = mock_auth_registry
    _base_provider_setup(mock_provider)
    user = UserProfile(user_id="u1", email="u@example.com", account_id="acc-ghost")
    mock_user_repo.get_user_by_external_id = AsyncMock(return_value=user)
    mock_user_repo.update_user_fields = AsyncMock(return_value=user)
    mock_account_repo.get_account = AsyncMock(return_value=None)
    with pytest.raises(ValueError, match="not found"):
        await auth_service.handle_oauth_callback("code", "http://cb")


@pytest.mark.asyncio
async def test_register_new_user_exception_raises_value_error(
    auth_service, mock_user_repo, mock_account_repo
):
    mock_account_repo.create_account = AsyncMock(side_effect=RuntimeError("db full"))
    from src.ports.auth_port import TokenClaims, OAuthUserInfo
    user_info = OAuthUserInfo(sub="s", email="e@example.net", name="E")
    claims = TokenClaims(sub="s", iss="i", aud="a", exp=datetime.now(), iat=datetime.now())
    with pytest.raises(ValueError, match="User registration failed"):
        await auth_service.register_new_user("p|s", user_info, claims)


# ============================================================================
# link_oauth_identity() — lines 392-455
# ============================================================================

def _make_auth_svc(mock_auth_registry, mock_user_repo, mock_account_repo):
    registry, _ = mock_auth_registry
    whitelist_repo = Mock()
    whitelist_repo.get_whitelist = AsyncMock(return_value=WhitelistEntry(
        allowed_emails=set(), allowed_domains={"example.com"},
    ))
    return AuthenticationService(registry, mock_user_repo, mock_account_repo, whitelist_repo)


@pytest.mark.asyncio
async def test_link_oauth_identity_success(
    mock_auth_registry, mock_user_repo, mock_account_repo
):
    _, mock_provider = mock_auth_registry
    _base_provider_setup(mock_provider, sub="s99", email="linked@example.com")
    mock_user_repo.get_user_by_external_id = AsyncMock(return_value=None)
    user = UserProfile(user_id="u-target", email="linked@example.com", account_id="acc1")
    mock_user_repo.get_user = AsyncMock(return_value=user)
    mock_user_repo.update_user_fields = AsyncMock(return_value=user)

    svc = _make_auth_svc(mock_auth_registry, mock_user_repo, mock_account_repo)
    result = await svc.link_oauth_identity("u-target", "code", "http://cb")
    assert result.user_id == "u-target"
    mock_user_repo.update_user_fields.assert_awaited_once()
    written, fields = mock_user_repo.update_user_fields.await_args[0]
    assert written.external_user_id == "firebase|s99"
    assert set(fields) == {"external_user_id", "auth_metadata"}


@pytest.mark.asyncio
async def test_link_oauth_identity_already_linked_raises(
    mock_auth_registry, mock_user_repo, mock_account_repo
):
    _, mock_provider = mock_auth_registry
    _base_provider_setup(mock_provider, sub="s99")
    conflict_user = UserProfile(user_id="u-other", email="x@example.org", account_id="acc2")
    mock_user_repo.get_user_by_external_id = AsyncMock(return_value=conflict_user)

    svc = _make_auth_svc(mock_auth_registry, mock_user_repo, mock_account_repo)
    with pytest.raises(ValueError, match="already linked"):
        await svc.link_oauth_identity("u-target", "code", "http://cb")


@pytest.mark.asyncio
async def test_link_oauth_identity_user_not_found_raises(
    mock_auth_registry, mock_user_repo, mock_account_repo
):
    _, mock_provider = mock_auth_registry
    _base_provider_setup(mock_provider, sub="s99")
    mock_user_repo.get_user_by_external_id = AsyncMock(return_value=None)
    mock_user_repo.get_user = AsyncMock(return_value=None)

    svc = _make_auth_svc(mock_auth_registry, mock_user_repo, mock_account_repo)
    with pytest.raises(ValueError, match="not found"):
        await svc.link_oauth_identity("u-ghost", "code", "http://cb")


# ============================================================================
# The account lock at Google sign-in (CABINET_DEVICE_SESSIONS_RFC §7.8)
# ============================================================================
def _alex_provider(sub: str):
    from tests.support.locked_user import ALEX_EMAIL
    provider = Mock()
    provider.get_provider_name.return_value = "firebase"
    provider.exchange_code_for_tokens = AsyncMock(return_value=OAuthTokens(access_token="at", id_token="it",
                                                                           expires_in=3600))
    provider.verify_token = AsyncMock(return_value=TokenClaims(
        sub=sub, iss="https://accounts.google.com", aud="client", exp=datetime.now(), iat=datetime.now(),
        email=ALEX_EMAIL, email_verified=True))
    provider.get_user_info = AsyncMock(return_value=OAuthUserInfo(sub=sub, email=ALEX_EMAIL, email_verified=True,
                                                                  name="Alex"))
    return provider


@pytest.mark.parametrize("sub", ["alex", "a-second-google-account-of-alex"],
                         ids=["found_by_external_id", "found_by_email"])
async def test_a_locked_user_gets_no_sign_in_and_nothing_is_written(sub):
    from src.domain.exceptions import AccountLockedError
    from tests.support.locked_user import ALEX_EMAIL, USERS, AlexStore
    from tests.support.mcp_gate_fakes import FakeWhitelistRepo
    store = await AlexStore().seed()
    await store.lock()
    before = dict(store.db.collection(USERS).docs["user-alex"])
    registry = Mock(spec=AuthProviderRegistry)
    registry.get_provider.return_value = _alex_provider(sub)
    accounts = Mock()
    accounts.get_account = AsyncMock(side_effect=AssertionError("a locked sign-in never loads the account"))
    service = AuthenticationService(auth_registry=registry, user_repo=store.users, account_repo=accounts,
                                    whitelist_repo=FakeWhitelistRepo(emails=(ALEX_EMAIL,)))

    with pytest.raises(AccountLockedError):
        await service.handle_oauth_callback(code="c", redirect_uri="https://example.test/auth/callback")

    assert store.db.collection(USERS).docs["user-alex"] == before
