"""The main service's CORS headers (`src/web/cors.py`): the deployed origins always get credentialed headers, the local
frontend's origin only off Cloud Run (`K_SERVICE` unset), any other origin never."""
import pytest
from quart import Quart

from src.web.cors import LOCAL_ORIGIN, install_cors_headers


def _app() -> Quart:
    app = Quart("cors")

    @app.route("/ping")
    async def ping():
        return "ok"

    install_cors_headers(app)
    return app


async def _origin_header(origin: str):
    resp = await _app().test_client().get("/ping", headers={"Origin": origin})
    return resp.headers.get("Access-Control-Allow-Origin"), resp.headers.get("Access-Control-Allow-Credentials")


async def test_the_local_origin_is_refused_on_cloud_run(monkeypatch):
    monkeypatch.setenv("K_SERVICE", "svc-test")
    assert await _origin_header(LOCAL_ORIGIN) == (None, None)


async def test_the_local_origin_is_allowed_off_cloud_run(monkeypatch):
    monkeypatch.delenv("K_SERVICE", raising=False)
    assert await _origin_header(LOCAL_ORIGIN) == (LOCAL_ORIGIN, "true")


@pytest.mark.parametrize("on_cloud_run", [True, False])
async def test_a_deployed_origin_is_allowed_and_another_never(monkeypatch, on_cloud_run):
    if on_cloud_run:
        monkeypatch.setenv("K_SERVICE", "svc-test")
    else:
        monkeypatch.delenv("K_SERVICE", raising=False)
    assert await _origin_header("https://app.alekbot.app") == ("https://app.alekbot.app", "true")
    assert await _origin_header("https://elsewhere.example.com") == (None, None)
