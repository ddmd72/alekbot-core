"""
MCPSdkOAuthProvider — thin shim between the `mcp` Python SDK's
OAuthAuthorizationServerProvider protocol and our SDK-free
MCPAuthorizationService.

This module lives in `src/composition/` rather than `src/adapters/`
because it depends on a service (`MCPAuthorizationService`). The
hexagonal isolation rule (REQ-ARCH-01) forbids adapters/ → services/.
Composition is the only layer allowed to cross all boundaries — it
wires the SDK's OAuth protocol to the service's business logic.

Contents: the SDK's `OAuthAuthorizationServerProvider` protocol has
nine methods; each one translates SDK types into domain types, calls
into the service, and translates the result back. Zero business logic.

The SDK expects custom subclasses of AuthorizationCode, RefreshToken,
AccessToken so we can carry user_id + account_id through the auth flow.
These subclasses live at the top of this file — they're SDK-shaped data
carriers, not domain models.
"""

from datetime import datetime, timezone
from typing import List, Optional

from mcp.server.auth.provider import (
    AccessToken as SDKAccessToken,
    AuthorizationCode as SDKAuthorizationCode,
    AuthorizationParams as SDKAuthorizationParams,
    AuthorizeError,
    OAuthAuthorizationServerProvider,
    RefreshToken as SDKRefreshToken,
    RegistrationError,
    TokenError,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from pydantic import AnyUrl

from ..domain.mcp import MCPClient
from ..domain.mcp_resource import MCPResource
from ..domain.voice_mcp_token import VOICE_MCP_CLIENT, McpTokenKind
from ..services.voice_mcp_token_service import VerifiedVoiceToken, VoiceMcpTokenService, is_voice_token
from ..services.mcp_authorization_service import (
    AuthorizationParams,
    MCPAuthError,
    MCPAuthorizationService,
    MCPInvalidGrant,
    MCPInvalidRedirectURI,
    MCPInvalidResource,
    MCPInvalidScope,
)
from ..utils.logger import logger


# ---------------------------------------------------------------------------
# SDK-shaped subclasses that also carry user_id / account_id.
# The SDK's BearerAuthBackend surfaces AccessToken via
# `request.user.access_token`, so tool handlers can downcast and read the
# extra fields without touching contextvars at the SDK boundary.
# ---------------------------------------------------------------------------


class AlekAuthorizationCode(SDKAuthorizationCode):
    user_id: str
    account_id: str


class AlekRefreshToken(SDKRefreshToken):
    user_id: str
    account_id: str
    # Set when the loaded token is revoked but recoverable (decisions/mcp_refresh_reuse_recovery.md): the hash of
    # the unused successor the load saw. The exchange then recovers instead of rotating; None for an active token.
    unused_successor: Optional[str] = None


class AlekAccessToken(SDKAccessToken):
    user_id: str
    account_id: str
    grant_id: Optional[str] = None  # the `gid` claim: the drive connector's one-time link stores it
    # Which verifier accepted it (LELIK_VOICE_MCP_RFC §5.3); OAuth unless a verified voice token.
    kind: McpTokenKind = McpTokenKind.OAUTH
    # The tools it may call; None (an OAuth token) is every tool of its resource (`voice_mcp_token.tool_permitted`).
    tools: Optional[List[str]] = None
    # The external task queue's worker this credential acts for (`/tasks-mcp`, EXTERNAL_TASK_QUEUE_RFC §5.7); None on
    # every other resource.
    worker_id: Optional[str] = None


def voice_access_token(verified: VerifiedVoiceToken) -> AlekAccessToken:
    """The SDK-shaped carrier of a verified voice token: kind VOICE, its tools claim, no grant id."""
    return AlekAccessToken(
        token=verified.token,
        client_id=VOICE_MCP_CLIENT,
        scopes=list(verified.scopes),
        expires_at=verified.expires_at,
        resource=verified.resource,
        user_id=verified.user_id,
        account_id=verified.account_id,
        kind=McpTokenKind.VOICE,
        tools=list(verified.tools),
    )


async def verify_voice_token(voice_tokens: Optional[VoiceMcpTokenService], token: str,
                             resource: MCPResource) -> Optional[AlekAccessToken]:
    """A token routed to the voice verifier (its `kid` is `voice-mcp`): verified for `resource`, or None. With no
    voice token service (no `VOICE_MCP_SIGNING_KEY`) every voice token is refused."""
    if voice_tokens is None:
        logger.info(f"[VoiceMCP] token refused: resource={resource.value} reason=voice_tokens_off client=voice")
        return None
    verified = await voice_tokens.verify(token, resource)
    return voice_access_token(verified) if verified is not None else None


# ---------------------------------------------------------------------------
# Translation helpers (pure functions, no I/O)
# ---------------------------------------------------------------------------


def _domain_to_sdk_client(c: MCPClient) -> OAuthClientInformationFull:
    """Translate our domain MCPClient to the SDK's client info model."""
    issued_at = int(c.created_at.timestamp())
    return OAuthClientInformationFull(
        client_id=c.client_id,
        client_secret=c.client_secret,
        client_secret_expires_at=c.client_secret_expires_at,
        client_id_issued_at=issued_at,
        redirect_uris=[AnyUrl(u) for u in c.redirect_uris],
        token_endpoint_auth_method=c.token_endpoint_auth_method,
        grant_types=list(c.grant_types),
        response_types=list(c.response_types),
        scope=c.scope,
        client_name=c.client_name,
    )


def _sdk_to_domain_client(info: OAuthClientInformationFull) -> MCPClient:
    """Translate SDK client info back to our domain model."""
    created_at_ts = info.client_id_issued_at or int(datetime.now(timezone.utc).timestamp())
    return MCPClient(
        client_id=info.client_id,
        client_secret=info.client_secret,
        client_secret_expires_at=info.client_secret_expires_at,
        client_name=info.client_name or "",
        redirect_uris=[str(u) for u in info.redirect_uris],
        grant_types=list(info.grant_types),
        response_types=list(info.response_types),
        scope=info.scope or "",
        token_endpoint_auth_method=info.token_endpoint_auth_method or "client_secret_post",
        created_at=datetime.fromtimestamp(created_at_ts, tz=timezone.utc),
    )


def _sdk_authorize_params_to_domain(
    p: SDKAuthorizationParams,
) -> AuthorizationParams:
    return AuthorizationParams(
        redirect_uri=str(p.redirect_uri),
        code_challenge=p.code_challenge,
        scopes=list(p.scopes or []),
        state=p.state,
        resource=p.resource,
        # PKCE method is not carried on SDK AuthorizationParams — S256 is
        # hardcoded in the SDK's /authorize handler and in our service.
        code_challenge_method="S256",
    )


# ---------------------------------------------------------------------------
# Adapter
# ---------------------------------------------------------------------------


class MCPSdkOAuthProvider(
    OAuthAuthorizationServerProvider[
        AlekAuthorizationCode, AlekRefreshToken, AlekAccessToken
    ]
):
    def __init__(self, service: MCPAuthorizationService, voice_tokens: Optional[VoiceMcpTokenService] = None):
        """`voice_tokens`: the voice token kind's verifier (LELIK_VOICE_MCP_RFC §5.3); None refuses every voice
        token."""
        self._service = service
        self._voice_tokens = voice_tokens

    # -----------------------------------------------------------------
    # Client (DCR + /token client auth lookup)
    # -----------------------------------------------------------------

    async def get_client(self, client_id: str) -> Optional[OAuthClientInformationFull]:
        domain = await self._service.get_client(client_id)
        if domain is None:
            return None
        return _domain_to_sdk_client(domain)

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        # The SDK model accepts `redirect_uris: null` (an empty list it refuses itself, as invalid_client_metadata).
        if not client_info.redirect_uris:
            logger.warning("DCR rejected: redirect_uris is required")
            raise RegistrationError(error="invalid_client_metadata", error_description="redirect_uris is required")
        try:
            await self._service.save_client(_sdk_to_domain_client(client_info))
        except MCPInvalidRedirectURI as e:
            logger.warning(f"DCR rejected: {e}")
            raise RegistrationError(
                error="invalid_redirect_uri",
                error_description=str(e),
            )
        except MCPAuthError as e:
            raise RegistrationError(
                error="invalid_client_metadata",
                error_description=str(e),
            )

    # -----------------------------------------------------------------
    # /authorize — redirect to our consent page
    # -----------------------------------------------------------------

    async def authorize(
        self,
        client: OAuthClientInformationFull,
        params: SDKAuthorizationParams,
    ) -> str:
        domain_client = _sdk_to_domain_client(client)
        try:
            return await self._service.build_consent_redirect(
                domain_client, _sdk_authorize_params_to_domain(params)
            )
        except MCPInvalidRedirectURI as e:
            raise MCPAuthError(f"redirect_uri not allowed: {e}") from e
        except MCPInvalidResource as e:
            raise AuthorizeError(error="invalid_request", error_description=str(e)) from e
        except MCPInvalidScope as e:
            raise AuthorizeError(error="invalid_scope", error_description=str(e)) from e

    # -----------------------------------------------------------------
    # Authorization codes
    # -----------------------------------------------------------------

    async def load_authorization_code(
        self,
        client: OAuthClientInformationFull,
        authorization_code: str,
    ) -> Optional[AlekAuthorizationCode]:
        code_obj = await self._service.load_auth_code(authorization_code)
        if code_obj is None or code_obj.client_id != client.client_id:
            return None
        return AlekAuthorizationCode(
            code=code_obj.code,
            scopes=list(code_obj.scopes),
            expires_at=code_obj.expires_at.timestamp(),
            client_id=code_obj.client_id,
            code_challenge=code_obj.code_challenge,
            redirect_uri=AnyUrl(code_obj.redirect_uri),
            redirect_uri_provided_explicitly=True,
            resource=code_obj.resource,
            user_id=code_obj.user_id,
            account_id=code_obj.account_id,
        )

    async def exchange_authorization_code(
        self,
        client: OAuthClientInformationFull,
        authorization_code: AlekAuthorizationCode,
    ) -> OAuthToken:
        # SDK token handler has already verified PKCE, client_id match,
        # redirect_uri equality and expiry before calling us. Our job is
        # only to consume the code atomically and mint fresh tokens.
        try:
            issued = await self._service.finalize_auth_code(authorization_code.code)
        except MCPInvalidGrant as e:
            raise TokenError(error="invalid_grant", error_description=str(e))

        return OAuthToken(
            access_token=issued.access_token,
            token_type="Bearer",
            expires_in=issued.expires_in,
            scope=" ".join(issued.scopes) if issued.scopes else None,
            refresh_token=issued.refresh_token,
        )

    # -----------------------------------------------------------------
    # Refresh tokens
    # -----------------------------------------------------------------

    async def load_refresh_token(
        self,
        client: OAuthClientInformationFull,
        refresh_token: str,
    ) -> Optional[AlekRefreshToken]:
        domain_token = await self._service.load_refresh_token(refresh_token)
        if domain_token is None or domain_token.client_id != client.client_id:
            return None
        # The SDK checks the client, the expiry and the requested scopes against this object before the exchange.
        return AlekRefreshToken(
            token=refresh_token,
            client_id=domain_token.client_id,
            scopes=list(domain_token.scopes),
            expires_at=int(domain_token.expires_at.timestamp()),
            user_id=domain_token.user_id,
            account_id=domain_token.account_id,
            unused_successor=None if domain_token.is_active else domain_token.replaced_by,
        )

    async def exchange_refresh_token(
        self,
        client: OAuthClientInformationFull,
        refresh_token: AlekRefreshToken,
        scopes: List[str],
    ) -> OAuthToken:
        try:
            if refresh_token.unused_successor is not None:
                issued = await self._service.recover_refresh_token(
                    refresh_token_value=refresh_token.token,
                    expected_successor_hash=refresh_token.unused_successor,
                    requested_scopes=scopes or None,
                )
            else:
                issued = await self._service.rotate_refresh_token(
                    refresh_token_value=refresh_token.token,
                    requested_scopes=scopes or None,
                )
        except MCPInvalidGrant as e:
            raise TokenError(error="invalid_grant", error_description=str(e))

        return OAuthToken(
            access_token=issued.access_token,
            token_type="Bearer",
            expires_in=issued.expires_in,
            scope=" ".join(issued.scopes) if issued.scopes else None,
            refresh_token=issued.refresh_token,
        )

    # -----------------------------------------------------------------
    # Bearer middleware (called on every authenticated MCP request)
    # -----------------------------------------------------------------

    async def load_access_token(self, token: str) -> Optional[AlekAccessToken]:
        # Routed on the unverified header (LELIK_VOICE_MCP_RFC §5.3): a `voice-mcp` kid goes to the voice verifier
        # only, anything else to the OAuth verifier only; never both. A forged kid changes only who refuses it.
        if is_voice_token(token):
            return await verify_voice_token(self._voice_tokens, token, MCPResource.FACTS)
        verified = self._service.verify_access_token(token)
        if verified is None:
            return None
        return AlekAccessToken(
            token=verified.token,
            client_id=verified.client_id,
            scopes=list(verified.scopes),
            expires_at=verified.expires_at,
            resource=verified.resource,
            user_id=verified.user_id,
            account_id=verified.account_id,
            grant_id=verified.grant_id,
        )

    async def revoke_token(self, token: AlekAccessToken | AlekRefreshToken) -> None:
        # Access tokens are stateless JWTs — nothing to revoke server-side
        # until we add a blacklist. Refresh tokens we mark revoked.
        if isinstance(token, AlekRefreshToken):
            await self._service.revoke_refresh_token_value(token.token)
