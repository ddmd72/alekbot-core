"""
MCP (Model Context Protocol) domain models for the remote MCP server
exposed to Anthropic's claude.ai Custom Connectors.

Pure domain: no infrastructure, no SDK imports. Translation to `mcp` SDK
types happens in `src/adapters/mcp_sdk_oauth_provider.py`.

Three entities correspond to the three Firestore collections:
- MCPClient: DCR-registered OAuth client (claude.ai registers itself)
- MCPAuthCode: one-shot authorization code issued after user consent
- MCPRefreshToken: long-lived refresh token, rotated on every use

Plus the argument normalizers for the `get_user_context` tool — pure
functions so the coercion rules are testable without the SDK.
"""

import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, List, Optional

from pydantic import BaseModel, Field

# The tool error of every connector tool call (facts and drive) for a user whose account is locked
# (CABINET_DEVICE_SESSIONS_RFC §7.8): the access token still verifies until it expires, the tool answers nothing.
ACCOUNT_LOCKED_TOOL_ERROR = "Account locked: this account answers no tool call until the administrator unlocks it."
# The tool error of the facts connector for an OAuth grant that is no longer allowed (revoked, or its user off the
# whitelist): the grant is re-checked on every call, as on the tasks and inbox resources.
GRANT_REFUSED_TOOL_ERROR = "Access refused: this connection is no longer authorized; connect it again."


# Maximum topical tags fed to the keyword retrieval vector. Excess tags
# are dropped silently rather than rejected — see normalize_keywords.
KEYWORDS_MAX = 5

# Search phrases one memory search takes (fact profile RFC §5.4); the ones beyond are dropped.
QUERIES_MAX = 4

# Separators a model might use inside a single keyword string.
_KEYWORD_SEPARATORS = re.compile(r"[,;/|\s]+")

# Punctuation left over when a model hand-rolls a list into a string,
# e.g. '["mcp"' -> 'mcp'.
_KEYWORD_STRIP_CHARS = "\"'[]{}()"


CLIENT_NAME_MAX = 100


def normalize_client_name(value: Any) -> str:
    """
    A dynamically registered client's display name, as stored.

    Registration is anonymous (RFC 7591), so the name is the registrant's
    choice. It is logged and shown on the consent page: control and format
    characters (line breaks, NUL, escapes, bidi overrides) become spaces,
    whitespace collapses, and the result is cut to CLIENT_NAME_MAX. Never
    rejected: a client with an odd name still registers.
    """
    if value is None:
        return ""
    text = value if isinstance(value, str) else str(value)
    text = "".join(" " if unicodedata.category(ch).startswith("C") else ch for ch in text)
    return " ".join(text.split())[:CLIENT_NAME_MAX]


def normalize_phrase(value: Any) -> str:
    """
    Coerce a free-text tool argument into a trimmed string.

    `None` becomes `""` (which disables the corresponding retrieval
    vector) rather than raising: a client that collapses an optional
    parameter to an explicit null must not cost a round-trip.
    """
    if value is None:
        return ""
    text = value if isinstance(value, str) else str(value)
    return text.strip()


def normalize_keywords(value: Any) -> List[str]:
    """
    Coerce whatever a client sent into at most KEYWORDS_MAX lowercase,
    whitespace-free topical tags.

    Accepts: None, a list, a JSON-encoded list, a delimited string, a
    bare string, or any scalar. Every branch returns a valid list —
    there is deliberately no rejection path, because a schema violation
    surfaces to the calling model as a failed tool call and buys nothing
    that silent coercion doesn't.

    Excess tags beyond KEYWORDS_MAX are dropped, duplicates removed,
    order preserved.
    """
    items = _as_item_list(value)

    tags: List[str] = []
    seen = set()
    for item in items:
        text = item if isinstance(item, str) else str(item)
        for token in _KEYWORD_SEPARATORS.split(text.strip().lower()):
            token = token.strip(_KEYWORD_STRIP_CHARS)
            if not token or token in seen:
                continue
            seen.add(token)
            tags.append(token)
            if len(tags) == KEYWORDS_MAX:
                return tags
    return tags


def _clean_phrases(value: Any) -> List[str]:
    phrases: List[str] = []
    for item in _as_item_list(value):
        if item is None:
            continue
        text = (item if isinstance(item, str) else str(item)).strip()
        if text:
            phrases.append(text)
    return phrases


def normalize_queries(value: Any) -> List[str]:
    """
    Coerce whatever a client sent into the memory search's phrases: a list, a JSON-encoded array or one string.

    Each item is stripped and the empty ones dropped; the order is the caller's priority order and stays. Only the first
    QUERIES_MAX are kept (`queries_dropped` says how many were left out, for the caller's log). Like normalize_keywords
    there is no rejection path; nothing usable gives an empty list.
    """
    return _clean_phrases(value)[:QUERIES_MAX]


def queries_dropped(value: Any) -> int:
    """How many usable phrases `normalize_queries` leaves out of `value` for being beyond QUERIES_MAX."""
    return max(0, len(_clean_phrases(value)) - QUERIES_MAX)


def _as_item_list(value: Any) -> List[Any]:
    """Unwrap a keywords argument into a flat list of candidate items."""
    if value is None:
        return []
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except ValueError:
            return [value]
        return parsed if isinstance(parsed, list) else [parsed]
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


class MCPClient(BaseModel):
    """
    OAuth 2.1 confidential client registered via RFC 7591 DCR.

    client_secret is the plaintext secret in memory: the `mcp` SDK's token
    handler authenticates the client via
    `hmac.compare_digest(client.client_secret, presented_secret)`, with no
    hashing hook, so the store must give the value back. At rest it is
    CipherPort ciphertext bound to its record (AAD `mcp_clients/{client_id}`,
    SECRETS_AT_REST_RFC §2.2); the store encrypts on save and decrypts on read,
    and nothing stores or logs it raw.
    """
    client_id: str
    client_secret: Optional[str] = None  # None only if token_endpoint_auth_method == "none"
    client_secret_expires_at: Optional[int] = None
    client_name: str = ""
    redirect_uris: List[str]
    grant_types: List[str] = Field(default_factory=lambda: ["authorization_code", "refresh_token"])
    response_types: List[str] = Field(default_factory=lambda: ["code"])
    scope: str = ""
    token_endpoint_auth_method: str = "client_secret_post"
    created_at: datetime


class MCPAuthCode(BaseModel):
    """
    Short-lived (10 min) authorization code. Consumed exactly once on
    /token exchange. Carries the PKCE challenge, the bound redirect_uri,
    the requested resource (RFC 8707), and the user/account that
    authorized this code.
    """
    code: str
    client_id: str
    user_id: str
    account_id: str
    redirect_uri: str
    code_challenge: str
    code_challenge_method: str = "S256"
    resource: Optional[str] = None
    scopes: List[str] = Field(default_factory=list)
    expires_at: datetime
    # The external task queue's worker the user picked at consent (EXTERNAL_TASK_QUEUE_RFC §5.4); set only on a
    # grant of the tasks resource, None on every other.
    worker_id: Optional[str] = None


class RefreshRevocation(str, Enum):
    """Why a refresh token was revoked, where the revoking write records it (`MCPRefreshToken.revoked_reason`).

    ROTATED: an exchange replaced it; `replaced_by` names the successor (decisions/mcp_refresh_reuse_recovery.md).
    SUPERSEDED_BY_RECOVERY: a recovery replaced it while it was still unused; it has no `replaced_by`, so it is never
    recovered itself. Every other revocation (RFC 7009, a refused grant check, the kill switch, the account lock, a
    grant or worker revoked in the Cabinet) records no reason.
    """
    ROTATED = "rotated"
    SUPERSEDED_BY_RECOVERY = "superseded_by_recovery"


class MCPRefreshToken(BaseModel):
    """
    Refresh token. Stored by sha256 hash of the opaque token value.
    Rotated on every /token exchange: the old token is marked revoked
    and a new one is issued.

    `replaced_by` is the hash of the token a rotation issued in its place, written in the same transaction that revokes
    it (with `revoked_reason` ROTATED); None on an active token, on a token revoked any other way and on a token stored
    before the field existed. A recovery re-points it to the token the recovery issued
    (`refresh_recovery_refusal`).

    `grant_id` is the grant's stable id: minted at code exchange and copied
    through every rotation (and into the access token as `gid`). It is None
    only on a token stored before the one-time drive link existed; such a
    token gets one at its first rotation.

    `worker_id` is the worker a grant of the tasks resource acts for (copied
    from the code, through every rotation, into the access token as `wid`);
    None on every other grant. `granted_at` is when the grant's code was
    exchanged (copied through every rotation), `issued_at` when this token
    was issued (its rotation time): the Cabinet shows them as "granted" and
    "last refresh". Both are None on a token stored before they existed.
    """
    token_hash: str
    client_id: str
    user_id: str
    account_id: str
    scopes: List[str] = Field(default_factory=list)
    resource: Optional[str] = None
    expires_at: datetime
    revoked_at: Optional[datetime] = None
    grant_id: Optional[str] = None
    worker_id: Optional[str] = None
    granted_at: Optional[datetime] = None
    issued_at: Optional[datetime] = None
    replaced_by: Optional[str] = None
    revoked_reason: Optional[RefreshRevocation] = None

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None


def refresh_recovery_refusal(
    presented: MCPRefreshToken, successor: Optional[MCPRefreshToken], now: datetime
) -> Optional[str]:
    """Why a revoked refresh token may NOT be exchanged once more, or None when it may
    (decisions/mcp_refresh_reuse_recovery.md: "successor never used").

    A client that lost the response of a rotation still holds `presented`, which that rotation revoked; its
    successor was issued but never delivered. The token is accepted again only when `presented` was revoked by a
    rotation (it names its successor in `replaced_by`), has not expired, and `successor` is that token, of the same
    client, user and account, still active (never used, never revoked by the kill switch, the account lock or
    anything else) and not expired. `successor` is the token stored under `presented.replaced_by` (None when absent).
    The reason strings are log values. The caller checks the grant (user active, whitelisted) separately.
    """
    if presented.is_active:
        return "not_revoked"
    if presented.replaced_by is None:
        return "not_rotated"
    if presented.expires_at <= now:
        return "expired"
    if successor is None or successor.token_hash != presented.replaced_by:
        return "no_successor"
    if (successor.client_id, successor.user_id, successor.account_id) != (
            presented.client_id, presented.user_id, presented.account_id):
        return "other_grant"
    if not successor.is_active:
        return "successor_used" if successor.replaced_by is not None else "successor_revoked"
    if successor.expires_at <= now:
        return "successor_expired"
    return None


@dataclass(frozen=True)
class MCPTokenTtls:
    """How long each MCP artifact lives, in seconds: the access token (1 h), the refresh token (30 d), the authorization
    code and the consent request (10 min each). Composition reads them off `AuthConfig`."""
    access_token: int = 3600
    refresh_token: int = 2592000
    auth_code: int = 600
    consent_request: int = 600
