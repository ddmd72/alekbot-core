"""
Storage contract for MCP OAuth entities (clients, auth codes, refresh tokens).

Implemented by FirestoreMCPClientRepository. Used by MCPAuthorizationService.

Access tokens are NOT persisted — they are stateless JWTs signed with
`auth_config.oauth_session_secret`, verified by the service on every
MCP request.
"""

from abc import ABC, abstractmethod
from datetime import datetime
from typing import List, Optional

from ..domain.mcp import MCPAuthCode, MCPClient, MCPRefreshToken


class MCPClientRepository(ABC):
    """
    Port for the MCP OAuth server's stored entities: DCR clients, one-shot authorization codes and rotated refresh
    tokens (keyed by the sha256 hash of the token value).

    Holds for every method:
    - Tenancy: reads are by key only (client_id, code, token hash), with no client or user scope, except the
      per-worker grant reads and revocations at the end, which are scoped to one user. The caller
      refuses a code or token of another client by comparing the returned client_id
      (mcp_sdk_oauth_provider.py:190,236), so every read returns client_id, user_id and account_id exactly as saved.
    - Expiry: reads return expired codes and tokens; expires_at reads back tz-aware UTC and the SDK token handler
      refuses an expired one. Nothing is deleted on expiry (observed).
    - Legacy documents: a document missing a required model field raises on read (observed).
    - Errors: backend errors propagate; the token endpoint then fails, never grants.
    """

    # --- clients (RFC 7591 DCR) ---

    @abstractmethod
    async def save_client(self, client: MCPClient) -> None:
        """Store `client` under client.client_id; get_client returns every field as saved.

        Idempotency: a client with that id is replaced.
        """

    @abstractmethod
    async def get_client(self, client_id: str) -> Optional[MCPClient]:
        """Return the client, or None when absent (an unknown client is refused).

        Legacy: missing redirect_uris reads as [] (the SDK client model then fails to build: refused); missing
            grant_types, response_types or token_endpoint_auth_method read as the model defaults; missing scope reads
            as "user_context" (observed).
        """

    # --- authorization codes (one-shot) ---

    @abstractmethod
    async def save_auth_code(self, auth_code: MCPAuthCode) -> None:
        """Store `auth_code` under auth_code.code; a code with that value is replaced."""

    @abstractmethod
    async def get_auth_code(self, code: str) -> Optional[MCPAuthCode]:
        """Return the code without consuming it; None when absent or already consumed.

        Legacy: a missing worker_id reads as None (a code stored before the task queue's grants).
        """

    @abstractmethod
    async def consume_auth_code(self, code: str) -> Optional[MCPAuthCode]:
        """Delete the code and return it; None when absent or already consumed.

        Atomicity: one-shot (mcp_authorization_service.py:finalize_auth_code): of concurrent calls on one code
            exactly one returns it.
        """

    # --- refresh tokens (rotated) ---

    @abstractmethod
    async def save_refresh_token(self, token: MCPRefreshToken) -> None:
        """Store `token` under token.token_hash; a token with that hash is replaced."""

    @abstractmethod
    async def get_refresh_token(self, token_hash: str) -> Optional[MCPRefreshToken]:
        """Return the token, revoked ones included (revoked_at set); None when absent.

        The caller refuses a revoked token unless it is recoverable (mcp_authorization_service.py:load_refresh_token).
        Legacy: a missing revoked_at reads as None, i.e. active (observed); a missing grant_id, worker_id,
        granted_at, issued_at, replaced_by or revoked_reason reads as None.
        """

    @abstractmethod
    async def revoke_refresh_token(self, token_hash: str) -> bool:
        """Set revoked_at to now, replaced_by and revoked_reason to None; get_refresh_token then returns it revoked,
        and a token revoked this way is never recovered (`refresh_recovery_refusal`). True when this call revoked an
        active token, False when the hash is absent or the token was already revoked.

        Idempotency: an absent hash is a no-op; revoking again moves revoked_at to now (observed).
        Atomicity: of concurrent calls on one active token exactly one returns True.
        """

    @abstractmethod
    async def rotate_refresh_token_record(self, old_hash: str, new_token: MCPRefreshToken) -> bool:
        """Rotation's one-exchange claim and the successor's save, in one transaction: read the token `old_hash`; when
        it is absent or already revoked, write nothing and return False. Otherwise set its revoked_at to now,
        replaced_by to new_token.token_hash and revoked_reason to ROTATED, create `new_token` (a create, never an
        overwrite: a token already stored under that hash fails the whole transaction and nothing is written), and
        return True.

        Atomicity: rotation allows one exchange per token (mcp_authorization_service.py:rotate_refresh_token): of
            concurrent calls on one active token exactly one returns True and stores its successor. No revoke can fall
            between the claim and the save, and a re-applied or stale write never brings back a successor revoked since:
            it re-reads the old token, finds it revoked and writes nothing.
        """

    @abstractmethod
    async def recover_refresh_token(
        self, old_hash: str, expected_successor_hash: str, new_token: MCPRefreshToken, now: datetime
    ) -> bool:
        """Exchange a rotated token once more while its successor is unused (decisions/mcp_refresh_reuse_recovery.md),
        in one transaction: read the token `old_hash` and the token `expected_successor_hash`; unless the old token's
        replaced_by is `expected_successor_hash` and `refresh_recovery_refusal(old, successor, now)` is None, write
        nothing and return False. Otherwise revoke the successor (revoked_at `now`, revoked_reason
        SUPERSEDED_BY_RECOVERY, replaced_by None: it is never recovered itself), create `new_token`, set the old
        token's replaced_by to new_token.token_hash (it stays revoked), and return True.

        Atomicity: of concurrent calls on one old token with one expected successor exactly one returns True; a call
            that reads after that commit finds the old token pointing at the new token, not at the expected one, and
            returns False. A successor revoked or rotated concurrently makes the call return False. At most one token
            named by an old token's replaced_by is ever active.
        """

    @abstractmethod
    async def revoke_user_refresh_tokens(self, user_id: str, now: datetime) -> int:
        """Set revoked_at to `now` on every refresh token of `user_id` that is not revoked yet, in one transaction, and
        return how many it revoked: every MCP connector grant of the user ends at its next refresh
        (CABINET_DEVICE_SESSIONS_RFC §7.6 kill switch, §7.8 account lock). Tokens of other users are untouched; a token
        already revoked keeps its revoked_at. An access token already issued lives to its expiry.

        Race: a rotation that revoked its old token before this call and saves its new one after it leaves the new one
        active; the account lock's `is_active` check at rotation closes that path.
        """

    @abstractmethod
    async def has_active_grant(self, user_id: str, grant_id: str, now: datetime) -> bool:
        """True when some refresh token of `user_id` with that `grant_id` and `revoked_at` null has `expires_at` > now.

        The one-time drive link re-checks its grant with this at fetch (DRIVE_MCP_CONNECTOR_RFC §3.3.8, §8).
        A revoked or expired grant answers False; an unknown grant id answers False.
        """

    # --- the task queue's grants, per worker (EXTERNAL_TASK_QUEUE_RFC §5.4 "OAuth", §5.6) ---

    @abstractmethod
    async def list_worker_grants(self, user_id: str, worker_id: str, now: datetime) -> List[MCPRefreshToken]:
        """Every refresh token of `user_id` with that `worker_id`, `revoked_at` null and `expires_at` > now: the live
        tokens of the worker's OAuth grants (one per grant, as rotation revokes the old one). Tokens of other users and
        of other workers are never returned; an unknown worker answers []. Order is unspecified."""

    @abstractmethod
    async def list_resource_grants(self, user_id: str, resource: str, now: datetime) -> List[MCPRefreshToken]:
        """Every refresh token of `user_id` whose `resource` is that canonical resource URI, with `revoked_at` null and
        `expires_at` > now: the live tokens of the user's grants of that resource (the memory inbox's connected apps).
        Other users' tokens and other resources' tokens are never returned; order is unspecified."""

    @abstractmethod
    async def revoke_grant(self, user_id: str, grant_id: str, now: datetime) -> int:
        """Set revoked_at to `now` on every refresh token of `user_id` with that `grant_id` that is not revoked yet, in
        one transaction, and return how many it revoked; the grant then ends at its next refresh, and `has_active_grant`
        answers False for it at once. Other grants and other users' tokens are untouched; an unknown grant revokes 0."""

    @abstractmethod
    async def revoke_worker_grants(self, user_id: str, worker_id: str, now: datetime) -> int:
        """`revoke_grant` for every grant of `user_id` with that `worker_id`, in one transaction: every unrevoked token
        of the worker's grants gets revoked_at `now`. Returns how many it revoked; other workers' and other users'
        tokens are untouched."""
