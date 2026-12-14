"""The guard over the real MCP SDK app: what used to end in an unhandled error is a 4xx; valid calls still succeed."""
import httpx
import pytest

from src.web.mcp_oauth_guard import guard_mcp_oauth
from tests.unit.composition.test_mcp_oauth_refusals import BASE, REDIRECT, World

_PREFLIGHT = {"origin": "https://client.example", "access-control-request-method": "POST"}


def _http(world: World) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=guard_mcp_oauth(world.asgi), raise_app_exceptions=True),
                             base_url=BASE)


@pytest.mark.parametrize("path", ["/register", "/token", "/revoke"])
async def test_a_bare_options_call_is_204_and_not_an_error(path):
    async with _http(World()) as http:
        resp = await http.options(path)
    assert resp.status_code == 204
    assert resp.headers["allow"] == "OPTIONS, POST"


async def test_a_real_preflight_is_answered_by_the_sdk_as_before():
    async with _http(World()) as http:
        resp = await http.options("/register", headers=_PREFLIGHT)
    assert resp.status_code == 200
    assert "access-control-allow-origin" in resp.headers


@pytest.mark.parametrize("body", [b"", b"{nope", b"[1]", b"\xff\xfe"])
async def test_a_malformed_register_body_is_400_and_registers_nothing(body):
    world = World()
    async with _http(world) as http:
        resp = await http.post("/register", content=body)
    assert resp.status_code == 400
    assert resp.json()["error"] == "invalid_client_metadata"
    assert world.docs("mcp_clients") == {}


async def test_a_valid_registration_still_succeeds():
    world = World()
    async with _http(world) as http:
        client = await world.register(http)
    assert client["client_id"] and client["redirect_uris"] == [REDIRECT]
    assert len(world.docs("mcp_clients")) == 1


@pytest.mark.parametrize("method,path", [("GET", "/register"), ("PUT", "/token"), ("GET", "/revoke")])
async def test_a_method_a_route_does_not_serve_is_405_with_allow(method, path):
    async with _http(World()) as http:
        resp = await http.request(method, path)
    assert resp.status_code == 405
    assert "POST" in resp.headers["allow"]


@pytest.mark.parametrize("path", ["/token", "/revoke"])
async def test_a_malformed_form_body_is_a_4xx_without_the_guard(path):
    """The SDK already answers these itself, so the guard leaves them alone."""
    async with _http(World()) as http:
        empty = await http.post(path, content=b"")
        not_utf8 = await http.post(path, content=b"\xff\xfe",
                                   headers={"content-type": "application/x-www-form-urlencoded"})
    assert 400 <= empty.status_code < 500 and 400 <= not_utf8.status_code < 500
