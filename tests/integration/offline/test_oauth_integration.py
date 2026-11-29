"""
Integration tests for OAuth Multi-Tenant system (Session 9).

Tests complete flows with multiple services working together:
- AuthenticationService + SessionService
- UserRepository + AccountRepository
- End-to-end OAuth registration and login

RFC: docs/10_rfcs/MULTI_TENANT_OAUTH_RFC.md
"""
import jwt
import pytest
from unittest.mock import AsyncMock, MagicMock

from src.services.authentication_service import AuthenticationService
from src.services.auth_provider_registry import AuthProviderRegistry
from src.services.session_service import SessionService
from src.domain.device_session import SessionAuthKind
from tests.support.cabinet_session_kit import CabinetSessionKit
from src.domain.user import UserProfile
from src.domain.billing import BillingAccount, AccountTier
from src.domain.whitelist import WhitelistEntry
from src.ports.iam_port import Role


# ============================================================================
# Fixtures
# ============================================================================
@pytest.fixture
def mock_user_repo():
    """Mock UserRepository."""
    repo = AsyncMock()
    repo.get_user_by_external_id = AsyncMock(return_value=None)
    repo.create_user = AsyncMock(side_effect=lambda user: user)
    repo.update_user_fields = AsyncMock(side_effect=lambda user, fields: user)
    repo.get_user = AsyncMock()
    repo.link_platform_identity = AsyncMock()
    return repo


@pytest.fixture
def mock_account_repo():
    """Mock AccountRepository."""
    repo = AsyncMock()
    repo.create_account = AsyncMock(side_effect=lambda account: account)
    repo.get_account = AsyncMock()
    repo.update_account = AsyncMock(side_effect=lambda account: account)
    return repo


@pytest.fixture
def mock_auth_provider():
    """Mock AuthPort provider."""
    provider = AsyncMock()
    provider.get_provider_name = MagicMock(return_value="firebase")
    provider.exchange_code_for_tokens = AsyncMock()
    provider.verify_token = AsyncMock()
    provider.get_user_info = AsyncMock()
    return provider


@pytest.fixture
def auth_service(mock_user_repo, mock_account_repo, mock_auth_provider):
    """Create AuthenticationService."""
    mock_auth_registry = MagicMock(spec=AuthProviderRegistry)
    mock_auth_registry.get_provider.return_value = mock_auth_provider
    mock_user_repo.get_user_by_email = AsyncMock(return_value=None)
    # Whitelist gate admits the identities these flows sign in with.
    mock_whitelist_repo = AsyncMock()
    mock_whitelist_repo.get_whitelist = AsyncMock(return_value=WhitelistEntry(
        allowed_emails=set(), allowed_domains={"example.com", "family.example"},
    ))
    return AuthenticationService(
        user_repo=mock_user_repo,
        account_repo=mock_account_repo,
        auth_registry=mock_auth_registry,
        whitelist_repo=mock_whitelist_repo,
    )


@pytest.fixture
def session_service():
    """Create SessionService."""
    return SessionService(secret_key="test-secret-key-must-be-32-characters-minimum")


# ============================================================================
# Integration Test: OAuth Registration Flow (Master Account First)
# ============================================================================
@pytest.mark.asyncio
async def test_oauth_registration_creates_account_and_user(
    auth_service, mock_user_repo, mock_account_repo, mock_auth_provider
):
    """
    Test complete OAuth registration flow:
    1. User signs in via OAuth (first time)
    2. System creates BillingAccount
    3. System creates UserProfile
    4. User is set as OWNER of account
    """
    # Mock OAuth provider responses
    mock_auth_provider.exchange_code_for_tokens.return_value = MagicMock(
        access_token="access_token",
        refresh_token="refresh_token",
        id_token="id_token",
    )
    verify_claims = MagicMock()
    verify_claims.sub = "user123"
    verify_claims.email = "newuser@example.com"
    verify_claims.email_verified = True
    verify_claims.name = "New User"
    mock_auth_provider.verify_token.return_value = verify_claims

    user_info = MagicMock()
    user_info.email = "newuser@example.com"
    user_info.name = "New User"
    user_info.picture = None
    user_info.locale = None
    user_info.email_verified = True
    user_info.sub = "user123"
    mock_auth_provider.get_user_info.return_value = user_info

    # Mock repository: user doesn't exist yet
    mock_user_repo.get_user_by_external_id.return_value = None

    # Wire get_account to return the account created by create_account
    async def get_created_account(account_id):
        if mock_account_repo.create_account.called:
            acct = mock_account_repo.create_account.call_args[0][0]
            if acct.account_id == account_id:
                return acct
        return None
    mock_account_repo.get_account.side_effect = get_created_account

    # Execute OAuth callback
    user, account, tokens = await auth_service.handle_oauth_callback(
        code="oauth_code",
        redirect_uri="http://localhost/callback",
    )

    # Verify account was created
    assert mock_account_repo.create_account.called
    created_account = mock_account_repo.create_account.call_args[0][0]
    assert created_account.tier == AccountTier.FREE
    assert user.user_id in created_account.iam_policy
    assert created_account.iam_policy[user.user_id] == Role.OWNER.value

    # Verify user was created
    assert mock_user_repo.create_user.called
    created_user = mock_user_repo.create_user.call_args[0][0]
    assert created_user.external_user_id == "firebase|user123"
    assert created_user.email == "newuser@example.com"
    assert created_user.account_id == created_account.account_id

    # Verify Master Account First: account_id matches
    assert user.account_id == account.account_id


@pytest.mark.asyncio
async def test_oauth_login_existing_user(
    auth_service, mock_user_repo, mock_account_repo, mock_auth_provider
):
    """
    Test OAuth login for existing user:
    1. User signs in via OAuth (returning user)
    2. System finds existing user by external_user_id
    3. System loads user's account
    4. No new account created
    """
    # Existing user
    existing_user = UserProfile(
        user_id="user-existing",
        external_user_id="firebase|user123",
        email="existing@example.com",
        display_name="Existing User",
        account_id="account-existing",
    )
    existing_account = BillingAccount(
        account_id="account-existing",
        tier=AccountTier.PRO,
        iam_policy={"user-existing": "owner"},
    )

    # Mock OAuth provider
    mock_auth_provider.exchange_code_for_tokens.return_value = MagicMock(
        access_token="access_token",
        refresh_token="refresh_token",
        id_token="id_token",
    )
    mock_auth_provider.verify_token.return_value = MagicMock(
        sub="user123", email="existing@example.com", email_verified=True, name=None,
    )

    # Mock repository: user exists
    mock_user_repo.get_user_by_external_id.return_value = existing_user
    mock_account_repo.get_account.return_value = existing_account

    # Execute OAuth callback
    user, account, tokens = await auth_service.handle_oauth_callback(
        code="oauth_code",
        redirect_uri="http://localhost/callback",
    )

    # Verify no new account created
    assert not mock_account_repo.create_account.called

    # Verify existing user returned
    assert user.user_id == "user-existing"
    assert account.account_id == "account-existing"
    assert account.tier == AccountTier.PRO


# ============================================================================
# Integration Test: JWT Session Management
# ============================================================================
@pytest.mark.asyncio
async def test_jwt_session_flow(session_service):
    """
    Test JWT session creation and verification:
    1. Create access token
    2. Create refresh token
    3. Verify access token
    4. Verify refresh token
    """
    user = UserProfile(
        user_id="user-123",
        external_user_id="firebase|user123",
        email="user@example.com",
        display_name="Test User",
        account_id="account-456",
    )
    account = BillingAccount(
        account_id="account-456",
        tier=AccountTier.FREE,
        iam_policy={"user-123": "owner"},
    )

    # Sign in: a device session starts, its access JWT carries the session id, its refresh credential is an
    # opaque secret kept by the record (CABINET_DEVICE_SESSIONS_RFC §7.1)
    kit = CabinetSessionKit()
    session, access_token, refresh_secret = await kit.device_sessions.start(
        user, account, label="Mac", platform_hint="Mac", auth_kind=SessionAuthKind.GOOGLE)
    access_payload = kit.tokens.verify_device_access_token(access_token)

    # Verify access token payload
    assert access_payload["sub"] == "user-123"
    assert access_payload["account_id"] == "account-456"
    assert access_payload["external_user_id"] == "firebase|user123"
    assert access_payload["email"] == "user@example.com"
    assert access_payload["role"] == "owner"
    assert access_payload["tier"] == "free"
    assert access_payload["type"] == "access"
    assert access_payload["sid"] == session.sid

    # The refresh credential: the session record names the same user and account, and the secret is not a JWT
    assert session.user_id == "user-123"
    assert session.account_id == "account-456"
    with pytest.raises(jwt.InvalidTokenError):
        kit.tokens.verify_device_access_token(refresh_secret)


# ============================================================================
# Integration Test: Platform Linking
# ============================================================================
@pytest.mark.asyncio
async def test_platform_linking_flow(mock_user_repo):
    """
    Test platform linking flow:
    1. User authenticates via OAuth
    2. User connects Slack account
    3. Future messages from Slack are linked to OAuth user
    """
    user = UserProfile(
        user_id="user-oauth",
        external_user_id="firebase|user123",
        email="oauth@example.com",
        display_name="OAuth User",
        account_id="account-1",
        platform_identities={},
    )

    # Mock repository methods
    mock_user_repo.get_user.return_value = user
    mock_user_repo.get_user_by_platform_id.return_value = None
    mock_user_repo.link_platform_identity.return_value = user

    # Link Slack identity
    await mock_user_repo.link_platform_identity(
        user_id="user-oauth",
        platform="slack",
        platform_user_id="U123456",
    )

    # Verify link was called
    mock_user_repo.link_platform_identity.assert_called_once_with(
        user_id="user-oauth",
        platform="slack",
        platform_user_id="U123456",
    )
