"""
Composition helper: the owner inbox's intake door, the MCP resource `/inbox-mcp` and its one tool, `send`.

A FastMCP instance, a resource server only, beside the facts app (the authorization server) and the other resource apps.
Named `inbox_intake_mcp_setup`, not `mcp_*`: the drive-notes isolation test treats `mcp_*.py` as memory-side.

**The invariant.** A credential of this resource gives one thing only: send envelopes into its own box. The box is
the grant's (picked by the owner on the consent page, carried in the access token's `box` claim); no tool parameter
names a box, nothing is read back, and the answer is one of a closed set of fixed texts (`domain/inbox_intake_texts.py`):
nothing that was sent, nothing about stored items, no exception text.

**Credentials.** `InboxIntakeTokenVerifier` takes OAuth access tokens only (`MCPAuthorizationService.verify_access_token`
with `aud` = the inbox URI) whose `box` is one of the boxes this app serves: a token of another resource (facts, drive,
tasks, memory inbox) and a voice token never verify here, and an inbox token never verifies on another resource (its
audience is not theirs). A refused credential is no token, which the SDK answers with `401`.

**Each call:** the user, account, grant and box from the verified token, never from an argument; the account lock, read
fresh (a locked account: the call's `refused` line); the grant, re-checked on every call (`grant_allowed(user, gid)`: a
grant revoked in the Cabinet, a user off the whitelist, a token without `gid`: `refused`); the registered client's name;
then `InboxIntakeService.send`, which holds every limit and answers each envelope. Any unexpected exception answers the
fixed `error` line and logs the exception's type only. One span `mcp.inbox.send` and one line `[InboxIntake] send
user=<8> client=<8> box=… envelopes=… status=… ms=…`: counts and ids, never what was sent.

`build_inbox_intake_mcp_for(app, mcp, db_client, env_config)` is main.py's one call (the graph's owner inbox, the facts
app's lock check and authorization service), so `main()` does not grow; `build_inbox_intake_mcp_or_none` takes each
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
    """Satisfies mcp.server.auth.provider.TokenVerifier for the inbox resource: an OAuth access token minted for it and
    bound to one of `boxes`, or nothing (no voice route, no worker key)."""

    def __init__(self, authorization_service: MCPAuthorizationService, resource_uri: str,
                 boxes: frozenset[str]) -> None:
        self._authorization = authorization_service
        self._resource_uri = resource_uri
        self._boxes = boxes

    async def verify_token(self, token: str) -> Optional[AlekAccessToken]:
        verified = self._authorization.verify_access_token(token, resource=self._resource_uri)
        if verified is None or verified.box not in self._boxes:
            return None
        return AlekAccessToken(
            token=verified.token, client_id=verified.client_id, scopes=list(verified.scopes),
            expires_at=verified.expires_at, resource=verified.resource, user_id=verified.user_id,
            account_id=verified.account_id, grant_id=verified.grant_id, kind=McpTokenKind.OAUTH, box=verified.box)


def build_inbox_intake_mcp_app(*, intake: InboxIntakeService, specs: Mapping[str, InboxIntakeSpec],
                               inactive_users: InactiveUserCheck, auth_config: AuthConfig,
                               authorization_service: MCPAuthorizationService) -> FastMCP:
    """The inbox app with its one tool, serving the boxes of `specs`."""
    inbox_uri = inbox_resource_uri(auth_config.mcp_resource_uri)
    issuer = urlparse(auth_config.mcp_resource_uri)    # the facts app is the authorization server
    caller = _IntakeCaller(intake, inactive_users, authorization_service)

    async def send(ctx: Context, envelopes: _Envelopes) -> CallToolResult:
        return await caller.run(ctx, envelopes)

    tool = Tool.from_function(send, name=texts.TOOL, description=texts.tool_description(list(specs.values())))
    # The contract asks for `envelopes`; the default only decides what a call without it gets (`refused`).
    tool.parameters["required"] = [texts.PARAM]
    app = FastMCP(
        name="alekbot-inbox",
        instructions=texts.INSTRUCTIONS,
        tools=[tool],
        token_verifier=InboxIntakeTokenVerifier(authorization_service, inbox_uri, frozenset(specs)),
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
    """Runs one call: the token's user and box, the lock, the grant, the client, the intake, the span, the log."""

    def __init__(self, intake: InboxIntakeService, inactive_users: InactiveUserCheck,
                 authorization_service: MCPAuthorizationService) -> None:
        self._intake = intake
        self._inactive_users = inactive_users
        self._authorization = authorization_service

    async def run(self, ctx: Context, sent: SentEnvelopes) -> CallToolResult:
        started = time.monotonic()
        token = _access_token(ctx)
        box = token.box or ""
        who = f"user={token.user_id[:8]} client={token.client_id[:8]} box={box[:40]}"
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
            # Re-checked on every call: a grant revoked in the Cabinet, or a user off the whitelist, sends nothing more.
            if not token.grant_id or not await self._authorization.grant_allowed(token.user_id, token.grant_id):
                return "grant_refused", _call(Verdict.refused(RefusalReason.CONNECTION))
            if not sent.envelopes:
                return "no_envelopes", _call(Verdict.refused(RefusalReason.NO_ENVELOPE))
            client = await self._authorization.get_client(token.client_id)
            connection = IntakeConnection(
                user_id=token.user_id, account_id=token.account_id, grant_id=token.grant_id,
                client_id=token.client_id, client_name=normalize_client_name(client.client_name if client else None),
                box=box)
            verdicts = await self._intake.send(connection, sent.envelopes)
        except Exception as exc:
            # the type only: an exception's message can carry an envelope's words
            logger.error(f"❌ [InboxIntake] send {who} failed: {type(exc).__name__}")
            return "failed", _call(Verdict(IntakeAnswer.ERROR))
        stored = any(v.answer in (IntakeAnswer.ACCEPTED, IntakeAnswer.ACCEPTED_MASKED) for v in verdicts)
        return "answered", CallToolResult(content=[TextContent(type="text", text=texts.envelope_answers(verdicts))],
                                          isError=not stored)


def _call(verdict: Verdict) -> CallToolResult:
    """The one fixed line of a call refused or failed as a whole: nothing from it was stored."""
    return CallToolResult(content=[TextContent(type="text", text=texts.call_answer(verdict))], isError=True)


def _access_token(ctx: Context) -> AlekAccessToken:
    """The request's verified access token; ToolError when there is none (the SDK's auth middleware runs first, so
    only a request built around it gets here)."""
    request = ctx.request_context.request
    token = getattr(getattr(request, "user", None), "access_token", None)
    if not isinstance(token, AlekAccessToken) or token.kind is not McpTokenKind.OAUTH or not token.box:
        logger.warning(f"[InboxIntake] {texts.TOOL}: no verified inbox access token on the request")
        raise ToolError(NO_CREDENTIAL)
    return token


def build_inbox_intake_mcp_or_none(*, owner_inbox: Optional[OwnerInbox], db_client: Any, env_config: EnvironmentConfig,
                                   inactive_users: InactiveUserCheck, auth_config: AuthConfig,
                                   authorization_service: MCPAuthorizationService) -> Optional[FastMCP]:
    """The inbox app, or None: no owner inbox (no task queue), no media store for the attachments, no built type that
    is a box, or a failed build. The other MCP apps run on either way."""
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
                                         auth_config=auth_config, authorization_service=authorization_service)
    except Exception as exc:
        logger.error(f"❌ Failed to initialize the inbox intake MCP resource: {type(exc).__name__}: {exc}",
                     exc_info=True)
        logger.warning("🤖 Bot will continue without /inbox-mcp")
        return None
    logger.info(f"[InboxIntake] MCP app built: boxes={','.join(specs)}")
    return app


def build_inbox_intake_mcp_for(app: "ApplicationGraph", mcp: MCPComponents, db_client: Any,
                               env_config: EnvironmentConfig) -> Optional[FastMCP]:
    """main.py's call: the inbox app over the graph's owner inbox, behind the facts app's authorization service and its
    account-lock check; None as `build_inbox_intake_mcp_or_none` answers."""
    return build_inbox_intake_mcp_or_none(
        owner_inbox=app.owner_inbox, db_client=db_client, env_config=env_config, inactive_users=mcp.inactive_users,
        auth_config=app.auth_config, authorization_service=mcp.authorization_service)
