"""
Composition helper: the owner inbox's intake door, the MCP resource `/inbox-mcp` and its one tool, `send`.

A FastMCP instance, a resource server only, beside the facts app (the authorization server) and the other resource apps.
Named `inbox_intake_mcp_setup`, not `mcp_*`: the drive-notes isolation test treats `mcp_*.py` as memory-side.

**The invariant.** A credential of this resource gives one thing only: send envelopes into its own box. The box is
the grant's (picked by the owner on the consent page, carried in the access token's `box` claim); no tool parameter
names a box, nothing is read back, and the answer is one of a closed set of fixed texts (`domain/inbox_intake_texts.py`):
nothing that was sent, nothing about stored items, no exception text.

**Credentials: exactly two kinds.** `InboxIntakeTokenVerifier` routes on the prefix `alekik_`:
- **an inbox key** (`domain/inbox_key.py`, a program's credential minted in the Cabinet): the shape check, then the
  lookup by its keyed digest (`InboxKeyService.resolve`), then the user gate (`MCPAuthorizationService.user_allowed`:
  stored, active, whitelisted), then its box must be served AND admit keys (`InboxIntakeSpec.bearer_keys`). The
  verified token is of kind `INBOX_KEY`, `grant_id` the key's connection id and `token` the digest, never the raw key;
- **anything else is an OAuth access token** (`MCPAuthorizationService.verify_access_token` with `aud` = the inbox URI)
  whose `box` is one of the boxes this app serves: a token of another resource (facts, drive, tasks, memory inbox), a
  voice token and a worker key never verify here, and an inbox token never verifies on another resource (its audience is
  not theirs; an inbox key's prefix is no other verifier's).
A refused credential is no token, which the SDK answers with `401`; a lookup that raises refuses too (the type logged).

**Each call:** the user, account, connection and box from the verified token, never from an argument; the account lock,
read fresh (a locked account: the call's `refused` line); the connection, re-checked on every call: a grant with
`grant_allowed(user, gid)` (revoked in the Cabinet, a user off the whitelist, a token without `gid`: `refused`), a key by
re-reading it by digest (deleted in the Cabinet: `refused`) and the user gate again; the source's name (a grant's
registered client; a key's fixed `key_source_name`, never the owner's label); then `InboxIntakeService.send`, which
holds every limit and answers each envelope (a key's daily cap counts under its connection id). Any unexpected exception
answers the fixed `error` line and logs the exception's type only. One span `mcp.inbox.send` and one line `[InboxIntake]
send user=<8> client=<8> box=… envelopes=… status=… ms=…` (a key's client is `key:<connection id, 8>`): counts and ids,
never what was sent, never a key, a digest or a header.

`build_inbox_intake_mcp_for(app, mcp, db_client, env_config)` is main.py's one call (the graph's owner inbox and its
keys, the facts app's lock check and authorization service), so `main()` does not grow; `build_inbox_intake_mcp_or_none` takes each
piece by name and builds the intake service (its own window counter over the main Firestore client, outside the graph,
as the tasks app builds its limiter; the owner inbox's media store for the attachments).
"""

import time
from typing import TYPE_CHECKING, Annotated, Any, Mapping, Optional
from urllib.parse import urlparse

from mcp.server.auth.settings import AuthSettings
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import CallToolResult, TextContent
from mcp.server.fastmcp.tools import Tool
from pydantic import AnyHttpUrl, BeforeValidator, Field, SkipValidation, WithJsonSchema

from ..adapters.firestore_window_counter import FirestoreWindowCounter
from ..config.auth import AuthConfig
from ..config.environment import EnvironmentConfig
from ..domain import inbox_intake_texts as texts
from ..domain.inbox_key import INBOX_KEY_CLIENT_ID, INBOX_KEY_PREFIX, has_inbox_key_shape, key_source_name
from ..domain.mcp import normalize_client_name
from ..domain.mcp_resource import INBOX_PATH, inbox_resource_uri
from ..domain.owner_inbox_intake import (
    IntakeAnswer,
    IntakeConnection,
    InboxIntakeSpec,
    RefusalReason,
    SentEnvelopes,
    Verdict,
    envelopes_sent,
)
from ..domain.voice_mcp_token import McpTokenKind
from ..services.inactive_user_check import InactiveUserCheck
from ..services.inbox_intake_service import InboxIntakeService
from ..services.inbox_key_service import InboxKeyService
from ..services.mcp_authorization_service import MCPAuthorizationService
from ..utils.logger import logger
from ..utils.telemetry import annotate_span, start_span
from .mcp_sdk_oauth_provider import AlekAccessToken
from .mcp_setup import INBOX_SCOPE, MCPComponents, build_transport_security
from .owner_inbox_setup import OwnerInbox
from .owner_inbox_types import intake_specs

if TYPE_CHECKING:
    from .application_graph import ApplicationGraph

SPAN = "mcp.inbox.send"
NO_CREDENTIAL = "Authentication failed: no user context on this request."

# Whatever the client sent, normalised before validation; the advertised schema is an array of objects, no constraint.
# The default makes ANY argument shape reach the tool: a call without `envelopes` (no arguments, another key) gets no
# envelopes, so the call's fixed `refused` line, never the SDK's validation text (which echoes the caller's input). The
# arguments model ignores unknown keys (pydantic's default), so nothing else can fail validation.
_Envelopes = Annotated[SkipValidation[SentEnvelopes], BeforeValidator(envelopes_sent),
                       WithJsonSchema({"type": "array", "items": {"type": "object"},
                                       "description": texts.ENVELOPES_FIELD_TEXT}),
                       Field(default_factory=lambda: SentEnvelopes(()))]


class InboxIntakeTokenVerifier:
    """Satisfies mcp.server.auth.provider.TokenVerifier for the inbox resource: an inbox key of one of `key_boxes`
    (served boxes that admit keys), an OAuth access token minted for the resource and bound to one of `boxes`, or nothing
    (no voice route, no worker key). Without `keys` no key verifies."""

    def __init__(self, authorization_service: MCPAuthorizationService, resource_uri: str,
                 boxes: frozenset[str], *, keys: Optional[InboxKeyService] = None,
                 key_boxes: frozenset[str] = frozenset()) -> None:
        self._authorization = authorization_service
        self._resource_uri = resource_uri
        self._boxes = boxes
        self._keys = keys
        self._key_boxes = key_boxes & boxes

    async def verify_token(self, token: str) -> Optional[AlekAccessToken]:
        if token.startswith(INBOX_KEY_PREFIX):
            return await self._verify_key(token)
        verified = self._authorization.verify_access_token(token, resource=self._resource_uri)
        if verified is None or verified.box not in self._boxes:
            return None
        return AlekAccessToken(
            token=verified.token, client_id=verified.client_id, scopes=list(verified.scopes),
            expires_at=verified.expires_at, resource=verified.resource, user_id=verified.user_id,
            account_id=verified.account_id, grant_id=verified.grant_id, kind=McpTokenKind.OAUTH, box=verified.box)

    async def _verify_key(self, raw: str) -> Optional[AlekAccessToken]:
        """The shape before any read, the record by digest, the user gate, the box: each refusal is no token (401)."""
        if self._keys is None or not has_inbox_key_shape(raw):
            logger.info("[InboxIntake] key refused: reason=shape")
            return None
        try:
            key = await self._keys.resolve(raw)
            if key is None:
                logger.info("[InboxIntake] key refused: reason=unknown")
                return None
            who = f"user={key.user_id[:8]} client=key:{key.connection_id[:8]}"
            if key.box not in self._key_boxes:
                logger.info(f"[InboxIntake] key refused: {who} reason=box")
                return None
            if not await self._authorization.user_allowed(key.user_id):
                logger.info(f"[InboxIntake] key refused: {who} reason=user")
                return None
        except Exception as exc:
            logger.error(f"❌ [InboxIntake] key check failed: {type(exc).__name__}")
            return None
        return AlekAccessToken(
            token=key.key_digest, client_id=McpTokenKind.INBOX_KEY.value, scopes=[INBOX_SCOPE], expires_at=None,
            resource=self._resource_uri, user_id=key.user_id, account_id=key.account_id, grant_id=key.connection_id,
            kind=McpTokenKind.INBOX_KEY, box=key.box)


def build_inbox_intake_mcp_app(*, intake: InboxIntakeService, specs: Mapping[str, InboxIntakeSpec],
                               inactive_users: InactiveUserCheck, auth_config: AuthConfig,
                               authorization_service: MCPAuthorizationService,
                               inbox_keys: Optional[InboxKeyService] = None) -> FastMCP:
    """The inbox app with its one tool, serving the boxes of `specs`; with `inbox_keys` a key of a box whose spec sets
    `bearer_keys` sends too."""
    inbox_uri = inbox_resource_uri(auth_config.mcp_resource_uri)
    issuer = urlparse(auth_config.mcp_resource_uri)    # the facts app is the authorization server
    caller = _IntakeCaller(intake, inactive_users, authorization_service, inbox_keys)
    key_boxes = frozenset(box for box, spec in specs.items() if spec.bearer_keys)

    async def send(ctx: Context, envelopes: _Envelopes) -> CallToolResult:
        return await caller.run(ctx, envelopes)

    tool = Tool.from_function(send, name=texts.TOOL, description=texts.tool_description(list(specs.values())))
    # The contract asks for `envelopes`; the default only decides what a call without it gets (`refused`).
    tool.parameters["required"] = [texts.PARAM]
    app = FastMCP(
        name="alekbot-inbox",
        instructions=texts.INSTRUCTIONS,
        tools=[tool],
        token_verifier=InboxIntakeTokenVerifier(authorization_service, inbox_uri, frozenset(specs), keys=inbox_keys,
                                                key_boxes=key_boxes),
        auth=AuthSettings(
            issuer_url=AnyHttpUrl(f"{issuer.scheme}://{issuer.netloc}"),
            resource_server_url=AnyHttpUrl(inbox_uri),
            required_scopes=[INBOX_SCOPE],
            validate_token_resource=False,   # the verifier checks the token's `aud` itself
        ),
        streamable_http_path=INBOX_PATH,
        transport_security=build_transport_security(auth_config.mcp_resource_uri),
        stateless_http=True,  # Cloud Run may route subsequent requests to different instances
    )
    return app


class _IntakeCaller:
    """Runs one call: the token's user and box, the lock, the connection (grant or key), the source, the intake, the
    span, the log."""

    def __init__(self, intake: InboxIntakeService, inactive_users: InactiveUserCheck,
                 authorization_service: MCPAuthorizationService, keys: Optional[InboxKeyService] = None) -> None:
        self._intake = intake
        self._inactive_users = inactive_users
        self._authorization = authorization_service
        self._keys = keys

    async def run(self, ctx: Context, sent: SentEnvelopes) -> CallToolResult:
        started = time.monotonic()
        token = _access_token(ctx)
        box = token.box or ""
        client = f"key:{(token.grant_id or '')[:8]}" if token.kind is McpTokenKind.INBOX_KEY else token.client_id[:8]
        who = f"user={token.user_id[:8]} client={client} box={box[:40]}"
        with start_span(SPAN, {"envelopes": len(sent.envelopes)}) as span:
            status, result = await self._answer(token, box, sent, who)
            ms = int((time.monotonic() - started) * 1000)
            annotate_span(span, {"status": status, "ms": ms})
        logger.info(f"[InboxIntake] send {who} envelopes={len(sent.envelopes)} status={status} ms={ms}")
        return result

    async def _answer(self, token: AlekAccessToken, box: str, sent: SentEnvelopes,
                      who: str) -> tuple[str, CallToolResult]:
        try:
            if await self._inactive_users.is_inactive(token.user_id):
                logger.warning(f"🔒 [InboxIntake] send {who} status=account_locked")
                return "account_locked", _call(Verdict.refused(RefusalReason.CONNECTION))
            # Re-checked on every call: a grant revoked or a key deleted in the Cabinet, or a user off the whitelist,
            # sends nothing more.
            if token.kind is McpTokenKind.INBOX_KEY:
                if not await self._key_allowed(token, box):
                    return "key_refused", _call(Verdict.refused(RefusalReason.CONNECTION))
            elif not token.grant_id or not await self._authorization.grant_allowed(token.user_id, token.grant_id):
                return "grant_refused", _call(Verdict.refused(RefusalReason.CONNECTION))
            if not sent.envelopes:
                return "no_envelopes", _call(Verdict.refused(RefusalReason.NO_ENVELOPE))
            connection = await self._connection(token, box)
            verdicts = await self._intake.send(connection, sent.envelopes)
        except Exception as exc:
            # the type only: an exception's message can carry an envelope's words
            logger.error(f"❌ [InboxIntake] send {who} failed: {type(exc).__name__}")
            return "failed", _call(Verdict(IntakeAnswer.ERROR))
        stored = any(v.answer in (IntakeAnswer.ACCEPTED, IntakeAnswer.ACCEPTED_MASKED) for v in verdicts)
        return "answered", CallToolResult(content=[TextContent(type="text", text=texts.envelope_answers(verdicts))],
                                          isError=not stored)

    async def _key_allowed(self, token: AlekAccessToken, box: str) -> bool:
        """The key still exists (re-read by its digest, `token.token`), is the token's, and its user passes the gate;
        its last use is stamped (at most once a day)."""
        if self._keys is None:
            return False
        key = await self._keys.current(token.token)
        if key is None or (key.user_id, key.connection_id, key.box) != (token.user_id, token.grant_id, box):
            return False
        if not await self._authorization.user_allowed(key.user_id):
            return False
        await self._keys.note_use(key)
        return True

    async def _connection(self, token: AlekAccessToken, box: str) -> IntakeConnection:
        """Who sends: a key's fixed source name and connection id, or a grant's registered client."""
        if token.kind is McpTokenKind.INBOX_KEY:
            connection_id = token.grant_id or ""
            return IntakeConnection(user_id=token.user_id, account_id=token.account_id, grant_id=connection_id,
                                    client_id=INBOX_KEY_CLIENT_ID, client_name=key_source_name(connection_id), box=box)
        client = await self._authorization.get_client(token.client_id)
        return IntakeConnection(
            user_id=token.user_id, account_id=token.account_id, grant_id=token.grant_id or "",
            client_id=token.client_id, client_name=normalize_client_name(client.client_name if client else None),
            box=box)


def _call(verdict: Verdict) -> CallToolResult:
    """The one fixed line of a call refused or failed as a whole: nothing from it was stored."""
    return CallToolResult(content=[TextContent(type="text", text=texts.call_answer(verdict))], isError=True)


def _access_token(ctx: Context) -> AlekAccessToken:
    """The request's verified access token; ToolError when there is none (the SDK's auth middleware runs first, so
    only a request built around it gets here)."""
    request = ctx.request_context.request
    token = getattr(getattr(request, "user", None), "access_token", None)
    if (not isinstance(token, AlekAccessToken) or token.kind not in (McpTokenKind.OAUTH, McpTokenKind.INBOX_KEY)
            or not token.box):
        logger.warning(f"[InboxIntake] {texts.TOOL}: no verified inbox access token on the request")
        raise ToolError(NO_CREDENTIAL)
    return token


def build_inbox_intake_mcp_or_none(*, owner_inbox: Optional[OwnerInbox], db_client: Any, env_config: EnvironmentConfig,
                                   inactive_users: InactiveUserCheck, auth_config: AuthConfig,
                                   authorization_service: MCPAuthorizationService,
                                   inbox_keys: Optional[InboxKeyService] = None) -> Optional[FastMCP]:
    """The inbox app, or None: no owner inbox (no task queue), no media store for the attachments, no built type that
    is a box, or a failed build. The other MCP apps run on either way. Without `inbox_keys` only OAuth grants send."""
    if owner_inbox is None:
        return None
    try:
        specs = {box: spec for box, spec in intake_specs().items() if box in owner_inbox.types}
        if not specs or owner_inbox.media is None:
            logger.warning("🤖 No owner inbox type takes envelopes (or no media store): /inbox-mcp is not served")
            return None
        intake = InboxIntakeService(inbox=owner_inbox.service, specs=specs,
                                    counter=FirestoreWindowCounter(db_client, env_config), media=owner_inbox.media)
        app = build_inbox_intake_mcp_app(intake=intake, specs=specs, inactive_users=inactive_users,
                                         auth_config=auth_config, authorization_service=authorization_service,
                                         inbox_keys=inbox_keys)
    except Exception as exc:
        logger.error(f"❌ Failed to initialize the inbox intake MCP resource: {type(exc).__name__}: {exc}",
                     exc_info=True)
        logger.warning("🤖 Bot will continue without /inbox-mcp")
        return None
    logger.info(f"[InboxIntake] MCP app built: boxes={','.join(specs)}")
    return app


def build_inbox_intake_mcp_for(app: "ApplicationGraph", mcp: MCPComponents, db_client: Any,
                               env_config: EnvironmentConfig) -> Optional[FastMCP]:
    """main.py's call: the inbox app over the graph's owner inbox and its keys, behind the facts app's authorization
    service and its account-lock check; None as `build_inbox_intake_mcp_or_none` answers."""
    return build_inbox_intake_mcp_or_none(
        owner_inbox=app.owner_inbox, db_client=db_client, env_config=env_config, inactive_users=mcp.inactive_users,
        auth_config=app.auth_config, authorization_service=mcp.authorization_service,
        inbox_keys=app.owner_inbox.keys if app.owner_inbox is not None else None)
