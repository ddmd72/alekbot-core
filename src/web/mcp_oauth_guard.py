"""McpOAuthGuard: malformed calls to the MCP OAuth endpoints are answered 4xx before the MCP SDK sees them.

Public interface:
    guard_mcp_oauth(inner) -> Asgi
        `inner` with two refusals in front of the SDK's `/register`, `/token` and `/revoke`; every other path, every
        other method and every valid request reaches `inner` unchanged:
          - OPTIONS without both CORS preflight headers: `204` with an `Allow` header. The SDK's CORS middleware
            answers only a real preflight (headers present, `200`); any other OPTIONS reaches its handler.
          - POST `/register` whose body is not a JSON object (empty, not JSON, not UTF-8, an array or a scalar): `400`
            with the RFC 7591 error shape. The SDK's handler calls `await request.json()` outside its `try`, so such a
            body ends in an unhandled error (`500`, an ERROR traceback). The body is read (up to the SDK's own cap,
            over it `413` as the SDK answers), checked and replayed unchanged.

Not guarded, by design: a method a route does not serve (the SDK's router already answers `405` with `Allow`), and
`/token`, `/revoke` and `/authorize` bodies (the SDK answers every malformed form body with a 4xx already).

Placed inside the rate limit (`PublicRateLimit.wrap_asgi`), so every call is counted before it is refused here.
"""
import json
from typing import Any, Awaitable, Callable, Dict, List, Mapping

from mcp.server.transport_security import DEFAULT_MAX_REQUEST_BODY_SIZE

from .public_rate_limit import Asgi, is_preflight

_REGISTER = "/register"
_ALLOW: Mapping[str, str] = {_REGISTER: "OPTIONS, POST", "/token": "OPTIONS, POST", "/revoke": "OPTIONS, POST"}
_BAD_METADATA = {"error": "invalid_client_metadata",
                 "error_description": "The request body must be a JSON object with the client metadata"}

Receive = Callable[[], Awaitable[Dict[str, Any]]]
Send = Callable[[Dict[str, Any]], Awaitable[None]]


def _header(scope: Dict[str, Any], name: bytes) -> str:
    return ",".join(v.decode("latin-1") for k, v in scope.get("headers", []) if k.lower() == name)


async def _respond(send: Send, status: int, body: bytes, content_type: bytes) -> None:
    await send({"type": "http.response.start", "status": status, "headers": [
        (b"content-type", content_type), (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})


def _is_json_object(body: bytes) -> bool:
    try:
        return isinstance(json.loads(body), dict)
    except (ValueError, RecursionError):
        return False


async def _read_body(scope: Dict[str, Any], receive: Receive) -> "bytes | None":
    """The whole body, or None when it is over the SDK's cap (declared or actual)."""
    declared = _header(scope, b"content-length")
    if declared.isdigit() and int(declared) > DEFAULT_MAX_REQUEST_BODY_SIZE:
        return None
    chunks: List[bytes] = []
    size = 0
    while True:
        message = await receive()
        if message["type"] != "http.request":
            return b"".join(chunks)     # a disconnect: the SDK sees the same truncated body
        chunk = message.get("body", b"")
        size += len(chunk)
        if size > DEFAULT_MAX_REQUEST_BODY_SIZE:
            return None
        chunks.append(chunk)
        if not message.get("more_body", False):
            return b"".join(chunks)


def guard_mcp_oauth(inner: Asgi) -> Asgi:
    async def guarded(scope: Dict[str, Any], receive: Receive, send: Send) -> None:
        path = str(scope.get("path", "")).rstrip("/")
        method = scope.get("method")
        if scope.get("type") != "http" or path not in _ALLOW:
            await inner(scope, receive, send)
            return
        if method == "OPTIONS" and not is_preflight(method, _header(scope, b"origin"),
                                                    _header(scope, b"access-control-request-method")):
            await send({"type": "http.response.start", "status": 204,
                        "headers": [(b"allow", _ALLOW[path].encode())]})
            await send({"type": "http.response.body", "body": b""})
            return
        if method != "POST" or path != _REGISTER:
            await inner(scope, receive, send)
            return
        body = await _read_body(scope, receive)
        if body is None:
            await _respond(send, 413, b"Request body too large", b"text/plain; charset=utf-8")
            return
        if not _is_json_object(body):
            await _respond(send, 400, json.dumps(_BAD_METADATA).encode(), b"application/json")
            return
        replayed = False

        async def replay() -> Dict[str, Any]:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await inner(scope, replay, send)

    return guarded
