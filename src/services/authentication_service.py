"""
Authentication Service (OAuth Multi-Tenant Session 4).

Handles OAuth authentication flows, user registration, and account creation.
Orchestrates AuthPort adapters, UserRepository, AccountRepository.

RFC: docs/10_rfcs/MULTI_TENANT_OAUTH_RFC.md
"""
from __future__ import annotations

from typing import Optional, Tuple, TYPE_CHECKING
from datetime import datetime, timezone
from uuid import uuid4

from ..ports.auth_port import TokenClaims, OAuthTokens, OAuthUserInfo
from ..ports.user_repository import UserRepository
from ..ports.account_repository import AccountRepository
from ..ports.whitelist_repository import WhitelistRepository
from ..domain.exceptions import AccessDeniedError, AccountLockedError
from ..domain.user import UserProfile, UserBotConfig
from ..domain.billing import BillingAccount, AccountTier
from ..utils.logger import logger

if TYPE_CHECKING:
    from ..services.auth_provider_registry import AuthProviderRegistry


class AuthenticationService:
    """
    OAuth authentication service.

    Handles the complete OAuth flow:
    1. User authorizes via OAuth provider (Firebase/Google)
    2. Backend receives authorization code
    3. Exchange code for tokens
    4. Verify ID token and extract user claims
    5. Find or create user account
    6. Return authenticated user

    Master Account First Paradigm:
    - First user registration creates a new BillingAccount (tenant)
    - User is assigned OWNER role in the account
    - Subsequent users can be invited to existing accounts
    """

    def __init__(
        self,
        auth_registry: AuthProviderRegistry,
        user_repo: UserRepository,
        account_repo: AccountRepository,
        whitelist_repo: WhitelistRepository,
    ):
        """
        Initialize authentication service.

        Args:
            auth_registry: OAuth provider registry
            user_repo: User repository for CRUD operations
            account_repo: Account repository for billing/IAM
            whitelist_repo: Who may sign in at all (checked on every OAuth login)
        """
        self.auth_registry = auth_registry
        self.user_repo = user_repo
        self.account_repo = account_repo
        self.whitelist_repo = whitelist_repo

    async def _require_allowed_email(self, claims: TokenClaims) -> str:
        """
        Whitelist gate for every OAuth sign-in, new and existing users alike.

        Reads the email from the verified ID token, never from userinfo, and
        requires the provider to have verified it. Runs before any user lookup,
        so a rejected identity never creates or links a user.

        Returns:
            The normalized (lowercase) email.

        Raises:
            AccessDeniedError: No email, unverified email, or not whitelisted.

        The "OAuth sign-in rejected" log text is matched by a GCP alert policy
        (docs/07_deployment/ALERTING.md, policy 5) — keep it verbatim.
        """
        email = (claims.email or "").lower().strip()
        if not email:
            logger.warning(f"⛔ OAuth sign-in rejected: no email in ID token (sub={claims.sub})")
            raise AccessDeniedError("No email in ID token")
        if claims.email_verified is not True:
            logger.warning(f"⛔ OAuth sign-in rejected: email not verified: {email}")
            raise AccessDeniedError(f"Email not verified: {email}")

        if not await self._whitelisted(email):
            logger.warning(f"⛔ OAuth sign-in rejected: email not in whitelist: {email}")
            raise AccessDeniedError(f"Email not in whitelist: {email}")
        return email

    @staticmethod
    def _refuse_locked(user: UserProfile) -> None:
        """The account lock at Google sign-in (CABINET_DEVICE_SESSIONS_RFC §7.8): an inactive stored user gets no session
        and nothing of the sign-in is written (no metadata update, no link).

        Raises:
            AccountLockedError: the user is inactive.
        """
        if not user.is_active:
            logger.warning(f"🔒 Google sign-in refused: user {user.user_id} is locked")
            raise AccountLockedError(f"User {user.user_id} is inactive")

    async def _whitelisted(self, email: str) -> bool:
        """The one access-list check, for sign-in (`_require_allowed_email`) and session renewal (`resume_session`).
        `email` comes normalised (lowercase, stripped)."""
        whitelist = await self.whitelist_repo.get_whitelist()
        return whitelist.is_allowed(email)

    async def handle_oauth_callback(
        self,
        code: str,
        redirect_uri: str,
        provider_name: Optional[str] = None,
    ) -> Tuple[UserProfile, BillingAccount, OAuthTokens]:
        """
        Handle OAuth callback after user authorization.

        Flow:
        1. Exchange authorization code for tokens
        2. Verify ID token
        3. Get user info from provider
        4. Find existing user or register new user
        5. Return authenticated user + account + tokens

        Args:
            code: Authorization code from OAuth provider
            redirect_uri: OAuth callback URL (must match authorization request)
            provider_name: OAuth provider name (default: from config)

        Returns:
            Tuple of (UserProfile, BillingAccount, OAuthTokens)

        Raises:
            ValueError: Invalid code, token verification failed, or network error
            AccessDeniedError: Identity fails the whitelist gate
            AccountLockedError: The identity's stored user is inactive (the account lock); nothing is written
        """
        # Get OAuth provider
        auth_provider = self.auth_registry.get_provider(provider_name)
        provider_id = auth_provider.get_provider_name()

        logger.info(f"🔐 OAuth callback - provider: {provider_id}")

        # Step 1: Exchange code for tokens
        try:
            tokens = await auth_provider.exchange_code_for_tokens(code, redirect_uri)
            logger.info("✅ Authorization code exchanged for tokens")
        except Exception as e:
            logger.error(f"❌ Token exchange failed: {e}")
            raise ValueError(f"Failed to exchange authorization code: {e}")

        # Step 2: Verify ID token
        try:
            claims = await auth_provider.verify_token(tokens.id_token)
            logger.info(f"✅ ID token verified - sub: {claims.sub}")
        except Exception as e:
            logger.error(f"❌ Token verification failed: {e}")
            raise ValueError(f"Failed to verify ID token: {e}")

        # Step 2b: Whitelist gate — before any user read or write
        email = await self._require_allowed_email(claims)

        # Step 3: Get user info from provider
        try:
            user_info = await auth_provider.get_user_info(tokens.access_token)
            logger.info(f"✅ User info retrieved - email: {user_info.email}")
        except Exception as e:
            logger.warning(f"⚠️ Failed to fetch user info (non-critical): {e}")
            # Fallback: use claims data
            user_info = OAuthUserInfo(
                sub=claims.sub,
                email=claims.email,
                name=claims.name,
                picture=claims.picture,
            )

        # Step 4: Find or register user
        external_user_id = f"{provider_id}|{claims.sub}"
        existing_user = await self.user_repo.get_user_by_external_id(external_user_id)

        if existing_user:
            logger.info(f"👤 Existing user found by external_id: {existing_user.user_id}")
            self._refuse_locked(existing_user)
            user = existing_user

            # Update auth metadata with latest provider data
            user.auth_metadata = {
                "email": user_info.email,
                "name": user_info.name,
                "picture": user_info.picture,
                "locale": user_info.locale,
                "email_verified": user_info.email_verified,
                "last_login": datetime.now(timezone.utc).isoformat(),
            }
            logger.debug(f"🔄 Updating user metadata: {user.user_id}")
            try:
                # Field-level: a concurrent change of another field (a language switch) is kept.
                user = await self.user_repo.update_user_fields(user, ("auth_metadata",))
            except Exception as e:
                logger.error(f"❌ Failed to update user: {e}", exc_info=True)
                raise
        else:
            # Fallback: Check by email (prevents duplicates for mixed registration).
            # `email` is the verified, whitelisted address from the gate above.
            logger.debug(f"🔍 Checking for existing user by email: {email}")
            existing_user_by_email = await self.user_repo.get_user_by_email(email)
            
            if existing_user_by_email:
                logger.info(
                    f"👤 Found existing user by email (linking OAuth): "
                    f"{existing_user_by_email.user_id}"
                )
                
                self._refuse_locked(existing_user_by_email)
                # Link OAuth identity to existing user
                user = existing_user_by_email
                user.external_user_id = external_user_id
                user.auth_metadata = {
                    "email": user_info.email,
                    "name": user_info.name,
                    "picture": user_info.picture,
                    "locale": user_info.locale,
                    "email_verified": user_info.email_verified,
                    "provider": provider_id,
                    "linked_at": datetime.now(timezone.utc).isoformat(),
                }
                
                try:
                    # Field-level: a concurrent change of another field (a language switch) is kept.
                    user = await self.user_repo.update_user_fields(user, ("external_user_id", "auth_metadata"))
                    logger.info(f"✅ OAuth linked to existing user: {user.user_id}")
                except Exception as e:
                    logger.error(f"❌ Failed to link OAuth: {e}", exc_info=True)
                    raise
            else:
                # No existing user - register new
                logger.info("🆕 New user - registering")
                user = await self.register_new_user(
                    external_user_id=external_user_id,
                    user_info=user_info,
                    claims=claims,
                )

        # Step 5: Load billing account
        if not user.account_id:
            raise ValueError(f"User {user.user_id} has no account_id")

        logger.debug(f"🔍 Loading account: {user.account_id}")
        try:
            account = await self.account_repo.get_account(user.account_id)
        except Exception as e:
            logger.error(f"❌ Failed to load account: {e}", exc_info=True)
            raise

        if not account:
            raise ValueError(f"Account {user.account_id} not found")

        logger.info(
            f"✅ OAuth flow complete - user: {user.user_id}, "
            f"account: {account.account_id}, tier: {account.tier.value}"
        )

        return user, account, tokens

    async def resume_session(self, user_id: str) -> Tuple[UserProfile, BillingAccount]:
        """
        The stored user and their account, for renewing a session (`/auth/refresh`): the new access token's role and
        tier come from what is stored now, as at sign-in, never from the refresh token's payload. The email of the
        last sign-in is checked against the whitelist as sign-in checks it, so an email taken off the list stops
        renewing. That email is `auth_metadata["email"]`, which every Google sign-in or link rewrites after the gate
        passed (`user.email` is set once at registration and is empty or stale for some users); `user.email` only
        when the user has no sign-in record. Nothing is written.

        Raises:
            AccessDeniedError: the user is absent or inactive, their email is missing or not on the whitelist, or
                their account is absent.
        """
        user = await self.user_repo.get_user(user_id)
        if user is None or not user.is_active:
            logger.warning(f"⛔ Session renewal refused: user {user_id} is absent or inactive")
            raise AccessDeniedError(f"User {user_id} is absent or inactive")
        email = ((user.auth_metadata or {}).get("email") or user.email or "").lower().strip()
        if not email or not await self._whitelisted(email):
            logger.warning(f"⛔ Session renewal refused: user {user_id} has no email on the whitelist")
            raise AccessDeniedError(f"User {user_id} has no email on the whitelist")
        account = await self.account_repo.get_account(user.account_id) if user.account_id else None
        if account is None:
            logger.warning(f"⛔ Session renewal refused: user {user_id} has no stored account")
            raise AccessDeniedError(f"User {user_id} has no stored account")
        return user, account

    async def register_new_user(
        self,
        external_user_id: str,
        user_info: OAuthUserInfo,
        claims: TokenClaims,
    ) -> UserProfile:
        """
        Register new user and create billing account (Master Account First).

        Flow:
        1. Create new BillingAccount (tenant)
        2. Create UserProfile linked to account
        3. Assign OWNER role in account's IAM policy
        4. No account defaults: the account stores no account level (members inherit the SYSTEM level)

        Args:
            external_user_id: OAuth identity ("firebase|abc123")
            user_info: User profile from OAuth provider
            claims: JWT claims from ID token

        Returns:
            Newly created UserProfile

        Note:
            This implements Master Account First paradigm:
            - Every new user gets their own BillingAccount
            - User is the OWNER of their account
            - Future: support invitations to existing accounts
        """
        # "Registering new user" is matched by a GCP alert policy (ALERTING.md, policy 6).
        logger.info(f"🆕 Registering new user: {external_user_id}")

        # Step 1: Create billing account (tenant)
        account = BillingAccount(
            account_id=f"account-{uuid4()}",
            tier=AccountTier.FREE,  # Default tier for new accounts
            iam_policy={},  # Will be populated with OWNER role below
            # No account_defaults: a new account stores no account level, so every member inherits the SYSTEM level
            # and the built-ins (CONFIG_OVERRIDE_HIERARCHY_RFC §4.3; every reader treats None as "no account level").
        )

        # Step 2: Create user profile
        user = UserProfile(
            user_id=str(uuid4()),
            external_user_id=external_user_id,
            email=user_info.email or claims.email,
            display_name=user_info.name or claims.name or "Anonymous",
            auth_metadata={
                "email": user_info.email,
                "name": user_info.name,
                "picture": user_info.picture,
                "locale": user_info.locale,
                "email_verified": user_info.email_verified,
                "provider": external_user_id.split("|")[0],
                "registered_at": datetime.now(timezone.utc).isoformat(),
            },
            platform_identities={},  # Empty - will be linked later (Slack, Telegram)
            account_id=account.account_id,
            config=UserBotConfig(),  # User-specific config (overrides account defaults)
        )

        # Step 3: Assign OWNER role in IAM policy
        account.iam_policy[user.user_id] = "owner"

        # Step 4: Persist to database
        try:
            # Create account first (user FK references account)
            account = await self.account_repo.create_account(account)
            logger.info(f"✅ Created account: {account.account_id}")

            # Create user
            user = await self.user_repo.create_user(user)
            logger.info(f"✅ Created user: {user.user_id} ({user.display_name})")

            return user
        except Exception as e:
            logger.error(f"❌ Failed to register user: {e}")
            # TODO: Rollback account creation if user creation fails
            raise ValueError(f"User registration failed: {e}")

    async def link_platform_identity(
        self,
        user_id: str,
        platform: str,
        platform_user_id: str,
    ) -> UserProfile:
        """
        Link platform identity to existing user (Slack, Telegram, etc.).

        Used when:
        - User signs in via OAuth, then connects Slack
        - User signs in via OAuth, then connects Telegram

        Args:
            user_id: Internal user UUID
            platform: Platform name ("slack", "telegram")
            platform_user_id: Platform-specific user ID

        Returns:
            Updated UserProfile with new platform identity

        Raises:
            ValueError: If user not found or identity already linked to another user
        """
        logger.info(f"🔗 Linking platform identity: {platform}={platform_user_id} to user={user_id}")

        user = await self.user_repo.link_platform_identity(
            user_id=user_id,
            platform=platform,
            platform_user_id=platform_user_id,
        )

        logger.info(f"✅ Platform identity linked: {platform}")
        return user

    async def get_user_by_external_id(self, external_user_id: str) -> Optional[UserProfile]:
        """
        Get user by OAuth external identity.

        Args:
            external_user_id: OAuth identity ("firebase|abc123")

        Returns:
            UserProfile if found, None otherwise
        """
        return await self.user_repo.get_user_by_external_id(external_user_id)

    async def get_user_by_platform_id(
        self,
        platform: str,
        platform_user_id: str,
    ) -> Optional[UserProfile]:
        """
        Get user by platform identity (Slack, Telegram).

        Args:
            platform: Platform name ("slack", "telegram")
            platform_user_id: Platform-specific user ID

        Returns:
            UserProfile if found, None otherwise
        """
        return await self.user_repo.get_user_by_platform_id(platform, platform_user_id)

    async def link_oauth_identity(
        self,
        user_id: str,
        code: str,
        redirect_uri: str,
        provider_name: Optional[str] = None,
    ) -> UserProfile:
        """
        Link OAuth identity to existing user.

        Use case: User already exists (registered via Slack/Telegram),
        wants to add Google OAuth for web UI access.

        Flow:
        1. Exchange OAuth code for tokens
        2. Verify ID token → get external_user_id
        3. Check if external_user_id already linked to another user
        4. Link external_user_id to current user
        5. Return updated user

        Args:
            user_id: Existing user UUID
            code: OAuth authorization code
            redirect_uri: OAuth callback URL
            provider_name: OAuth provider name (default: from config)

        Returns:
            Updated UserProfile with external_user_id

        Raises:
            ValueError: If user not found, OAuth identity already linked, or exchange failed
            AccessDeniedError: The Google identity fails the whitelist gate
        """
        logger.info(f"🔗 Linking OAuth identity to existing user: {user_id}")

        # Get OAuth provider
        auth_provider = self.auth_registry.get_provider(provider_name)
        provider_id = auth_provider.get_provider_name()

        # Step 1: Exchange code for tokens
        try:
            tokens = await auth_provider.exchange_code_for_tokens(code, redirect_uri)
            logger.info("✅ Authorization code exchanged for tokens")
        except Exception as e:
            logger.error(f"❌ Token exchange failed: {e}")
            raise ValueError(f"Failed to exchange authorization code: {e}")

        # Step 2: Verify ID token
        try:
            claims = await auth_provider.verify_token(tokens.id_token)
            logger.info(f"✅ ID token verified - sub: {claims.sub}")
        except Exception as e:
            logger.error(f"❌ Token verification failed: {e}")
            raise ValueError(f"Failed to verify ID token: {e}")

        # Step 2b: Whitelist gate — the Google identity being linked must pass it too
        await self._require_allowed_email(claims)

        # Step 3: Get user info (optional, for metadata)
        try:
            user_info = await auth_provider.get_user_info(tokens.access_token)
        except Exception as e:
            logger.warning(f"⚠️ Failed to fetch user info (non-critical): {e}")
            user_info = OAuthUserInfo(
                sub=claims.sub,
                email=claims.email,
                name=claims.name,
                picture=claims.picture,
            )

        # Step 4: Check if external_user_id already linked
        external_user_id = f"{provider_id}|{claims.sub}"
        existing_user = await self.user_repo.get_user_by_external_id(external_user_id)

        if existing_user and existing_user.user_id != user_id:
            raise ValueError(
                f"OAuth identity {external_user_id} already linked to user {existing_user.user_id}"
            )

        # Step 5: Get current user and link OAuth identity
        user = await self.user_repo.get_user(user_id)
        if not user:
            raise ValueError(f"User {user_id} not found")

        # Update user with OAuth identity
        user.external_user_id = external_user_id
        user.auth_metadata = {
            "email": user_info.email,
            "name": user_info.name,
            "picture": user_info.picture,
            "locale": user_info.locale,
            "email_verified": user_info.email_verified,
            "provider": provider_id,
            "linked_at": datetime.now(timezone.utc).isoformat(),
        }

        # Field-level: a concurrent change of another field (a language switch) is kept.
        user = await self.user_repo.update_user_fields(user, ("external_user_id", "auth_metadata"))

        logger.info(f"✅ OAuth identity linked: {external_user_id} → user {user_id}")
        return user
