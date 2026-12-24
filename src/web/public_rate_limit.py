"""PublicRateLimit: the per-client limit of every pre-authentication route (decisions/public_route_rate_limit.md).

Public interface:
    ROUTE_CLASSES, PREFIX_CLASSES        Quart rule -> RouteClass of the main image's apps (main service, indexer); a
                                         test fails on a served route missing here
    SANDBOX_ROUTE_CLASSES                the sandbox image's own rules: classified, never consulted by the hook (the
                                         sandbox installs none), so a main-app rule of the same text inherits nothing
    MCP_PATH_CLASSES                     path -> RouteClass for the paths the MCP dispatcher serves before Quart
    route_class_of(rule) -> RouteClass   an unclassified rule counts as SIGN_IN (limited, never silently exempt)
    mcp_path_class(path) -> RouteClass
    is_preflight(method, origin, request_method) -> bool
                                         a real CORS preflight (OPTIONS with Origin and Access-Control-Request-Method)
    install_public_rate_limit(app, limiter, all_clients_limiter, *, on_cloud_run) -> PublicRateLimit
                                         what an entry module calls, as `install_cors_headers`: builds the limit and
                                         installs its hook on `app`
    PublicRateLimit(limiter, all_clients_limiter, *, on_cloud_run)
        .install(app)                    one before_request hook on a Quart app
        .wrap_asgi(asgi)                 the same check for the MCP dispatcher's paths (they never reach Quart)

One rule at both doors: the request's route class picks the bucket (`PUBLIC_LIMITS`), and a class with an all-clients
ceiling (`ALL_CLIENTS_LIMITS`) is checked against it after the client's own bucket, so one client over its limit never
drains the ceiling every client shares; signed webhooks, authenticated routes and static pages pass untouched. Only a
real CORS preflight passes unlimited: an OPTIONS request without both preflight headers reaches the handler (the MCP
SDK's CORS middleware answers only a real preflight itself), so it is counted like any other call. Over the limit: `429`, a `Retry-After` in whole seconds and a fixed body. One
WARNING per refusal streak names the route class and a per-instance keyed digest of the client: the address itself is
never logged (the digest key is random per instance, so the tag correlates within an instance only).
"""
import asyncio
import math
import os
from typing import Any, Awaitable, Callable, Dict, List, Mapping, Optional, Tuple

from quart import Response, request

from ..domain.client_address import joined_header
from ..domain.public_route_limits import ALL_CLIENTS_LIMITS, PUBLIC_LIMITS, RouteClass, client_key
from ..domain.secret_digest import keyed_digest
from ..domain.token_bucket import TokenBucketLimiter
from ..utils.logger import logger
from .mcp_dispatcher import mcp_owner

_S = RouteClass.SIGN_IN
_STATIC = RouteClass.STATIC_HEALTH
_AUTH = RouteClass.AUTHENTICATED
_HOOK = RouteClass.SIGNED_WEBHOOK
_LINK = RouteClass.CAPABILITY_LINK

ROUTE_CLASSES: Mapping[str, RouteClass] = {
    # Sign-in starts, callbacks and credential checks; the invite page and the MCP consent page of an OAuth flow.
    **{rule: _S for rule in (
        "/auth/login", "/auth/login/google", "/auth/callback", "/auth/native/start", "/auth/native/done",
        "/auth/native/exchange", "/auth/passkey/options", "/auth/passkey/verify", "/auth/app-key/options",
        "/auth/app-key/verify", "/join", "/mcp/consent")},
    "/auth/refresh": RouteClass.SESSION,
    "/auth/logout": RouteClass.SESSION,
    # Capability and one-time links: the random part of the path is the only credential.
    **{rule: _LINK for rule in ("/f/<token>", "/f/<token>/raw", "/s/<code>", "/d/<link_id>", "/geo/<link_id>")},
    # Voice-note upload: the capture key's signature covers the body, so the body is read before the key is proven.
    "/voice-notes/v1/notes": RouteClass.NOTE_UPLOAD,
    # Provider callbacks, each verified by its signature or shared secret.
    **{rule: _HOOK for rule in (
        "/slack/events", "/slack/commands", "/slack/interactivity", "/telegram/webhook", "/voice/auth", "/voice/answer",
        "/voice/status", "/voice/inbound-status", "/webhook/microsoft-tasks/<user_id>")},
    # OIDC (/worker, the voice control plane, the sandbox ops) or the Cabinet session, checked before any work.
    **{rule: _AUTH for rule in (
        "/worker", "/voice/session-config", "/voice/submit-transcript", "/voice/delegate", "/voice/delegate/abandon", "/voice/manner",
        "/voice/relay-warmup", "/auth/me", "/auth/link-oauth", "/auth/connect/<kind>", "/auth/connect/callback",
        "/cabinet/docs", "/cabinet/docs/", "/cabinet/docs/<path:filename>")},
    # Fixed pages, assets and health.
    **{rule: _STATIC for rule in (
        "/", "/health", "/favicon.ico", "/alek.jpg", "/og.png", "/robots.txt", "/privacy", "/terms",
        "/static/<path:filename>", "/.well-known/apple-app-site-association", "/auth/session.js", "/cabinet",
        "/cabinet/assets/<name>", "/cabinet/help/guide", "/cabinet/help/guide/content", "/cabinet/help/workers",
        "/cabinet/call", "/cabinet/call/icon-<int:size>.png", "/cabinet/call/manifest.webmanifest",
        "/cabinet/call/interpreter", "/cabinet/call/interpreter/icon-<int:size>.png",
        "/cabinet/call/interpreter/manifest.webmanifest", "/cabinet/call/modes",
        "/cabinet/call/modes/manifest.webmanifest", "/cabinet/call/tutor", "/cabinet/call/tutor/icon-<int:size>.png",
        "/cabinet/call/tutor/manifest.webmanifest")},
}
# Whole trees behind one gate: the Cabinet gate (every /api/ route) and the task queue's worker key.
PREFIX_CLASSES: Tuple[Tuple[str, RouteClass], ...] = (("/api/", _AUTH), ("/external-tasks/v1/", _AUTH))

# The sandbox image's own rules (its `/` and `/health` share text and class with the main image's). Kept apart: no
# hook runs there, and a main-app rule with the same text must be classified on its own, not inherit these.
SANDBOX_ROUTE_CLASSES: Mapping[str, RouteClass] = {
    "/v1/<op>": _AUTH,              # the caller gate (OIDC) runs first
    "/<path:path>": _STATIC,        # the unconfigured first pass: a fixed 503
}

# The MCP dispatcher's paths (trailing slash stripped). The protected-resource metadata paths are matched by prefix.
MCP_PATH_CLASSES: Mapping[str, RouteClass] = {
    "/register": RouteClass.CLIENT_REGISTRATION,
    "/authorize": _S,
    "/token": RouteClass.OAUTH_TOKEN,
    "/revoke": RouteClass.OAUTH_TOKEN,
    "/mcp": _AUTH, "/drive-mcp": _AUTH, "/tasks-mcp": _AUTH, "/memory-inbox-mcp": _AUTH,   # bearer token first
    "/inbox-mcp": _AUTH,
}
_METADATA_PREFIX = "/.well-known/"

_ALL_CLIENTS = "*"   # the key of an all-clients bucket (its own limiter: never evicted by a flood of clients)
_PREFLIGHT_METHOD = "OPTIONS"
_BODY = "Too many requests"
_LOG_PURPOSE = "public_rate_limit_log"

Asgi = Callable[[Dict[str, Any], Callable[[], Awaitable[Dict[str, Any]]], Callable[[Dict[str, Any]], Awaitable[None]]],
                Awaitable[None]]


def route_class_of(rule: str) -> RouteClass:
    found = ROUTE_CLASSES.get(rule)
    if found is not None:
        return found
    for prefix, route_class in PREFIX_CLASSES:
        if rule.startswith(prefix):
            return route_class
    return RouteClass.SIGN_IN


def is_preflight(method: Optional[str], origin: Optional[str], request_method: Optional[str]) -> bool:
    return method == _PREFLIGHT_METHOD and bool(origin) and bool(request_method)


def _header(scope: Dict[str, Any], name: bytes) -> List[str]:
    return [v.decode("latin-1") for k, v in scope.get("headers", []) if k.lower() == name]


def mcp_path_class(path: str) -> RouteClass:
    if path.startswith(_METADATA_PREFIX):
        return _STATIC
    return MCP_PATH_CLASSES.get(path.rstrip("/") or "/", RouteClass.SIGN_IN)


class PublicRateLimit:
    def __init__(self, limiter: TokenBucketLimiter, all_clients_limiter: TokenBucketLimiter, *,
                 on_cloud_run: bool) -> None:
        self._limiter = limiter
        self._all_clients = all_clients_limiter
        self._on_cloud_run = on_cloud_run
        self._log_key = os.urandom(16)
        self._lock = asyncio.Lock()

    async def retry_after(self, route_class: RouteClass, forwarded_for: Optional[str],
                          peer: Optional[str]) -> Optional[int]:
        """None when the call may go on; else the whole seconds the client waits."""
        rate = PUBLIC_LIMITS.get(route_class)
        if rate is None:
            return None
        client = client_key(forwarded_for, peer, on_cloud_run=self._on_cloud_run)
        ceiling = ALL_CLIENTS_LIMITS.get(route_class)
        async with self._lock:
            refusal = self._limiter.take((route_class.value, client), rate)
            shared = None
            if refusal is None and ceiling is not None:
                shared = self._all_clients.take((route_class.value, _ALL_CLIENTS), ceiling)
        if refusal is not None:
            if refusal.first:
                tag = keyed_digest(self._log_key, _LOG_PURPOSE, client)[:8]
                logger.warning(f"[RateLimit] {route_class.value}: over the limit, client {tag}")
            return max(1, math.ceil(refusal.retry_after_s))
        if shared is not None:
            if shared.first:
                logger.warning(f"[RateLimit] {route_class.value}: over the all-clients limit")
            return max(1, math.ceil(shared.retry_after_s))
        return None

    def install(self, app: Any) -> None:
        """The before_request hook: classify the matched rule, answer 429 over the limit. An unmatched path (404) and
        a CORS preflight pass."""

        @app.before_request
        async def public_rate_limit() -> Optional[Response]:
            if request.url_rule is None or is_preflight(request.method, request.headers.get("Origin"),
                                                        request.headers.get("Access-Control-Request-Method")):
                return None
            forwarded = joined_header(request.headers.getlist("X-Forwarded-For"))
            wait = await self.retry_after(route_class_of(request.url_rule.rule), forwarded, request.remote_addr)
            if wait is None:
                return None
            return Response(_BODY, status=429, content_type="text/plain; charset=utf-8",
                            headers={"Retry-After": str(wait)})

    def wrap_asgi(self, inner: Asgi) -> Asgi:
        """`inner` with the check in front of the MCP dispatcher's paths; every other path goes to `inner` as is (the
        Quart hook covers it)."""

        async def limited(scope: Dict[str, Any], receive: Callable[[], Awaitable[Dict[str, Any]]],
                          send: Callable[[Dict[str, Any]], Awaitable[None]]) -> None:
            path = str(scope.get("path", ""))
            if (scope.get("type") != "http" or mcp_owner(path) is None
                    or is_preflight(scope.get("method"), ",".join(_header(scope, b"origin")),
                                    ",".join(_header(scope, b"access-control-request-method")))):
                await inner(scope, receive, send)
                return
            forwarded = joined_header(_header(scope, b"x-forwarded-for"))
            client = scope.get("client")
            wait = await self.retry_after(mcp_path_class(path), forwarded, str(client[0]) if client else None)
            if wait is None:
                await inner(scope, receive, send)
                return
            await send({"type": "http.response.start", "status": 429, "headers": [
                (b"content-type", b"text/plain; charset=utf-8"), (b"retry-after", str(wait).encode())]})
            await send({"type": "http.response.body", "body": _BODY.encode()})

        return limited


def install_public_rate_limit(app: Any, limiter: TokenBucketLimiter, all_clients_limiter: TokenBucketLimiter, *,
                              on_cloud_run: bool) -> PublicRateLimit:
    """The limit over the two limiters, its hook installed on `app`; the caller wraps its served ASGI app with
    `wrap_asgi` when MCP paths are dispatched before `app`."""
    limit = PublicRateLimit(limiter, all_clients_limiter, on_cloud_run=on_cloud_run)
    limit.install(app)
    return limit
