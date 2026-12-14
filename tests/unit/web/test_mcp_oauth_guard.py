"""The guard in front of the MCP OAuth endpoints: malformed calls get a 4xx, valid ones reach the app unchanged."""
import json

import httpx
import pytest

from src.domain.public_route_limits import PUBLIC_LIMITS, RouteClass
from src.domain.token_bucket import TokenBucketLimiter
from src.web.mcp_oauth_guard import guard_mcp_oauth
from src.web.public_rate_limit import PublicRateLimit
from tests.unit.web.test_public_rate_limit import Clock

_PREFLIGHT = {"origin": "https://client.example", "access-control-request-method": "POST"}
_VALID = {"redirect_uris": ["https://client.example/callback"], "client_name": "Herb bed notes"}


def _app():
    """The guard over an app that records what reached it (path, method, body) and answers 201."""
    seen: list = []

    async def inner(scope, receive, send):
        body = b""
        while True:
            message = await receive()
            body += message.get("body", b"")
            if not message.get("more_body", False):
                break
        seen.append((scope["path"], scope["method"], body))
        await send({"type": "http.response.start", "status": 201, "headers": []})
        await send({"type": "http.response.body", "body": b"{}"})

    return guard_mcp_oauth(inner), seen


def _client(asgi) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=asgi, raise_app_exceptions=True),
                             base_url="https://mcp.example.test")


@pytest.mark.parametrize("path", ["/register", "/token", "/revoke", "/register/"])
async def test_a_bare_options_call_gets_204_with_allow_and_never_reaches_the_app(path):
    asgi, seen = _app()
    async with _client(asgi) as http:
        resp = await http.options(path)
    assert resp.status_code == 204
    assert resp.headers["allow"] == "OPTIONS, POST"
    assert seen == []


@pytest.mark.parametrize("missing", ["origin", "access-control-request-method"])
async def test_an_options_call_with_one_preflight_header_is_still_bare(missing):
    asgi, seen = _app()
    headers = {k: v for k, v in _PREFLIGHT.items() if k != missing}
    async with _client(asgi) as http:
        resp = await http.options("/register", headers=headers)
    assert resp.status_code == 204 and seen == []


async def test_a_real_preflight_reaches_the_app_unchanged():
    asgi, seen = _app()
    async with _client(asgi) as http:
        resp = await http.options("/register", headers=_PREFLIGHT)
    assert resp.status_code == 201
    assert seen == [("/register", "OPTIONS", b"")]


@pytest.mark.parametrize("body", [b"", b"{nope", b"[1, 2]", b'"text"', b"42", b"null", b"\xff\xfe", b"[" * 100000])
async def test_a_register_body_that_is_not_a_json_object_is_400_with_the_rfc_7591_shape(body):
    asgi, seen = _app()
    async with _client(asgi) as http:
        resp = await http.post("/register", content=body)
    assert resp.status_code == 400
    assert resp.headers["content-type"] == "application/json"
    assert resp.json()["error"] == "invalid_client_metadata"
    assert resp.json()["error_description"]
    assert seen == []


async def test_a_valid_register_body_reaches_the_app_byte_for_byte():
    asgi, seen = _app()
    body = json.dumps(_VALID).encode()
    async with _client(asgi) as http:
        resp = await http.post("/register", content=body)
    assert resp.status_code == 201
    assert seen == [("/register", "POST", body)]


async def test_a_register_body_over_the_cap_is_413_as_the_sdk_answers():
    asgi, seen = _app()
    async with _client(asgi) as http:
        resp = await http.post("/register", content=b" " * (4 * 1024 * 1024 + 1))
    assert resp.status_code == 413 and seen == []


@pytest.mark.parametrize("method,path", [("POST", "/token"), ("POST", "/revoke"), ("GET", "/register"),
                                         ("POST", "/authorize"), ("POST", "/mcp"), ("POST", "/health")])
async def test_every_other_call_reaches_the_app_unchanged(method, path):
    asgi, seen = _app()
    async with _client(asgi) as http:
        resp = await http.request(method, path, content=b"not json")
    assert resp.status_code == 201
    assert seen == [(path, method, b"not json")]


async def test_a_non_http_scope_passes():
    reached: list = []

    async def inner(scope, receive, send):
        reached.append(scope["type"])

    await guard_mcp_oauth(inner)({"type": "lifespan"}, None, None)
    assert reached == ["lifespan"]


async def test_the_rate_limit_still_counts_a_bare_options_call_in_front_of_the_guard():
    """The wrapper order main.py builds: rate limit outside, guard inside, so a refused call is still counted."""
    asgi, seen = _app()
    clock = Clock()
    limited = PublicRateLimit(TokenBucketLimiter(clock=clock, max_keys=100), TokenBucketLimiter(clock=clock, max_keys=5),
                              on_cloud_run=True).wrap_asgi(asgi)
    burst = PUBLIC_LIMITS[RouteClass.CLIENT_REGISTRATION].burst
    async with _client(limited) as http:
        statuses = [(await http.options("/register", headers={"x-forwarded-for": "198.51.100.7"})).status_code
                    for _ in range(burst + 1)]
    assert statuses == [204] * burst + [429]
    assert seen == []


def test_main_serves_the_dispatcher_through_the_guard_inside_the_rate_limit():
    """`public_rate_limit.wrap_asgi(guard_mcp_oauth(build_shared_asgi(...)))`: the limit counts before the guard refuses."""
    import ast
    from pathlib import Path

    tree = ast.parse((Path(__file__).resolve().parents[3] / "main.py").read_text())
    wraps = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "wrap_asgi"]
    assert len(wraps) == 1
    guard = wraps[0].args[0]
    assert isinstance(guard, ast.Call) and getattr(guard.func, "id", "") == "guard_mcp_oauth"
    assert getattr(guard.args[0].func, "id", "") == "build_shared_asgi"
