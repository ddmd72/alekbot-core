"""PublicRateLimit: every route of every web app is classified, a public route answers 429 past its burst, an exempt
route never does, and the MCP dispatcher's paths are limited at the ASGI door.

`test_every_route_of_every_app_is_classified` reads the main service's pinned url map (`main_boots_offline_url_map.txt`,
which the offline boot test keeps in step with what main() serves), builds the indexer and sandbox apps, and derives the
MCP paths from the dispatcher. A new route fails until `src/web/public_rate_limit.py` classifies it; a classified route
nobody serves fails too.
"""
import ast
import logging
from pathlib import Path
from typing import List, Set, Tuple

import pytest
from quart import Quart

from werkzeug.datastructures import Headers

from src.domain.public_route_limits import ALL_CLIENTS_LIMITS, PUBLIC_LIMITS, SIGN_IN_RATE, RouteClass
from src.domain.token_bucket import TokenBucketLimiter
from src.web.public_rate_limit import (
    MCP_PATH_CLASSES, PREFIX_CLASSES, ROUTE_CLASSES, SANDBOX_ROUTE_CLASSES, PublicRateLimit, mcp_path_class,
    route_class_of)

ROOT = Path(__file__).resolve().parents[3]
URL_MAP = ROOT / "tests/unit/main_boots_offline_url_map.txt"
CLIENT = "203.0.113.10"
OTHER_CLIENT = "198.51.100.20"


class Clock:
    def __init__(self) -> None:
        self.now = 50.0

    def __call__(self) -> float:
        return self.now


# ----------------------------------------------------------------------------------- every route is classified

def _main_rules() -> Set[str]:
    lines = [ln for ln in URL_MAP.read_text().splitlines() if ln and not ln.startswith("#")]
    return {ln.split(" ", 1)[1] for ln in lines}


def _rules(*blueprints) -> Set[str]:
    app = Quart("probe")
    for bp in blueprints:
        app.register_blueprint(bp)
    return {r.rule for r in app.url_map.iter_rules() if r.endpoint != "static"}


def _indexer_rules() -> Set[str]:
    from src.web.indexer_worker_app import create_indexer_worker_blueprint
    return _rules(create_indexer_worker_blueprint(None, None))   # type: ignore[arg-type]


def _sandbox_rules() -> Set[str]:
    from src.domain.sandbox_contract import SandboxLimits
    from src.web.sandbox_app import create_sandbox_blueprint
    from src.web.sandbox_unconfigured_app import create_unconfigured_blueprint
    ceiling = SandboxLimits(wall_s=60, memory_bytes=1 << 30, cpu_s=60, file_bytes=1 << 20)
    config = {"work_root": "/nonexistent", "engine_user": None, "recycle": "never"}
    return (_rules(create_sandbox_blueprint({}, None, None, ceiling, config))   # type: ignore[arg-type]
            | _rules(create_unconfigured_blueprint()))


def _classified(rule: str) -> bool:
    return rule in ROUTE_CLASSES or any(rule.startswith(prefix) for prefix, _ in PREFIX_CLASSES)


def _mcp_paths() -> Set[str]:
    """The dispatcher's own paths: `_is_mcp_path`'s literals and the `*_PATH` names `mcp_owner` routes."""
    from src.domain import mcp_resource
    tree = ast.parse((ROOT / "src/web/mcp_dispatcher.py").read_text())
    functions = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    literals = {n.value for n in ast.walk(functions["_is_mcp_path"])
                if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    names = {n.id for n in ast.walk(functions["mcp_owner"]) if isinstance(n, ast.Name) and n.id.endswith("_PATH")}
    paths = literals | {getattr(mcp_resource, name) for name in names}
    return {p.rstrip("/") or "/" for p in paths if not p.startswith("/.well-known")}


def test_every_route_of_every_app_is_classified():
    main_image = _main_rules() | _indexer_rules()
    unclassified = sorted(r for r in main_image if not _classified(r))
    unclassified += sorted(r for r in _sandbox_rules() if not _classified(r) and r not in SANDBOX_ROUTE_CLASSES)
    assert unclassified == [], (
        f"classify each new route in ROUTE_CLASSES or SANDBOX_ROUTE_CLASSES (src/web/public_rate_limit.py): "
        f"{unclassified}")
    stale = sorted(set(ROUTE_CLASSES) - main_image) + sorted(set(SANDBOX_ROUTE_CLASSES) - _sandbox_rules())
    assert stale == [], f"classified but served by no app: {stale}"


def test_no_sandbox_rule_is_served_by_the_main_image():
    """The hook never reads the sandbox's table: a main-image rule with the same text would pass as `SIGN_IN` (the
    unclassified default) until classified in `ROUTE_CLASSES` on its own."""
    shared = sorted(set(SANDBOX_ROUTE_CLASSES) & (_main_rules() | _indexer_rules()))
    assert shared == [], f"classify these main-image rules in ROUTE_CLASSES and drop them from the sandbox's: {shared}"
    assert all(route_class_of(rule) is RouteClass.SIGN_IN for rule in SANDBOX_ROUTE_CLASSES)


def test_every_mcp_path_is_classified_and_the_metadata_is_static():
    assert set(MCP_PATH_CLASSES) == _mcp_paths()
    assert mcp_path_class("/.well-known/oauth-authorization-server") is RouteClass.STATIC_HEALTH
    assert mcp_path_class("/.well-known/oauth-protected-resource/drive-mcp") is RouteClass.STATIC_HEALTH
    assert mcp_path_class("/register") is RouteClass.CLIENT_REGISTRATION
    assert mcp_path_class("/mcp/") is RouteClass.AUTHENTICATED


def test_the_indexer_and_the_sandbox_serve_no_public_route():
    """The sandbox image installs no hook (its code is an allowlist and every op passes the caller gate): a public
    route there would be unlimited, so none may exist."""
    for rule in _indexer_rules():
        assert route_class_of(rule) not in PUBLIC_LIMITS, rule
    for rule in _sandbox_rules():
        assert SANDBOX_ROUTE_CLASSES.get(rule, route_class_of(rule)) not in PUBLIC_LIMITS, rule


def test_an_unclassified_rule_is_limited_never_exempt():
    assert route_class_of("/a/route/nobody/classified") is RouteClass.SIGN_IN
    assert mcp_path_class("/an-unknown-mcp-path") is RouteClass.SIGN_IN


def _calls(path: str, name: str) -> List[ast.Call]:
    tree = ast.parse((ROOT / path).read_text())
    return [n for n in ast.walk(tree) if isinstance(n, ast.Call) and ast.unparse(n.func).split(".")[-1] == name]


@pytest.mark.parametrize("path,name", [
    ("main.py", "install_public_rate_limit"), ("main.py", "wrap_asgi"), ("indexer_main.py", "install_public_rate_limit")])
def test_the_entry_modules_install_the_limit(path, name):
    """main.py also wraps the served ASGI app: the MCP dispatcher's paths never reach the Quart hook."""
    assert _calls(path, name), f"{path} does not call {name}"


# ----------------------------------------------------------------------------------- the Quart hook

def _app(*, on_cloud_run: bool = True) -> Tuple[Quart, Clock]:
    clock = Clock()
    app = Quart("limited")

    async def ok():
        return "ok"

    for rule in ("/auth/passkey/options", "/slack/events", "/worker", "/api/user/facts", "/health",
                 "/a/route/nobody/classified"):
        app.add_url_rule(rule, rule, ok, methods=["GET", "POST"])
    PublicRateLimit(TokenBucketLimiter(clock=clock, max_keys=100), TokenBucketLimiter(clock=clock, max_keys=5),
                    on_cloud_run=on_cloud_run).install(app)
    return app, clock


async def _post(client, path: str, address: str = CLIENT):
    return await client.post(path, headers={"X-Forwarded-For": f"198.51.100.250, {address}"})


async def test_a_public_route_answers_429_after_its_burst_with_retry_after():
    app, _ = _app()
    client = app.test_client()
    statuses = [(await _post(client, "/auth/passkey/options")).status_code for _ in range(SIGN_IN_RATE.burst)]
    assert set(statuses) == {200}
    refused = await _post(client, "/auth/passkey/options")
    assert refused.status_code == 429
    assert refused.headers["Retry-After"] == str(round(1 / SIGN_IN_RATE.refill_per_s))
    assert await refused.get_data(as_text=True) == "Too many requests"


async def test_another_client_and_a_refilled_bucket_pass():
    app, clock = _app()
    client = app.test_client()
    for _ in range(SIGN_IN_RATE.burst + 1):
        await _post(client, "/auth/passkey/options")
    assert (await _post(client, "/auth/passkey/options", OTHER_CLIENT)).status_code == 200
    clock.now += 1 / SIGN_IN_RATE.refill_per_s
    assert (await _post(client, "/auth/passkey/options")).status_code == 200


@pytest.mark.parametrize("path", ["/slack/events", "/worker", "/api/user/facts", "/health"])
async def test_a_webhook_an_authenticated_route_and_health_are_never_limited(path):
    app, _ = _app()
    client = app.test_client()
    statuses = {(await _post(client, path)).status_code for _ in range(SIGN_IN_RATE.burst + 1)}
    assert statuses == {200}


async def test_an_unclassified_route_is_limited():
    app, _ = _app()
    client = app.test_client()
    statuses = [(await _post(client, "/a/route/nobody/classified")).status_code
                for _ in range(SIGN_IN_RATE.burst + 1)]
    assert statuses[-1] == 429


async def test_off_cloud_run_the_forwarded_header_is_ignored():
    app, _ = _app(on_cloud_run=False)
    client = app.test_client()
    for n in range(SIGN_IN_RATE.burst):     # a new forged address each time: all one peer
        assert (await _post(client, "/auth/passkey/options", f"203.0.113.{n}")).status_code == 200
    assert (await _post(client, "/auth/passkey/options", "203.0.113.250")).status_code == 429


async def test_one_log_line_per_refusal_streak_and_no_address_in_it(caplog):
    app, _ = _app()
    client = app.test_client()
    caplog.set_level(logging.WARNING)
    for _ in range(SIGN_IN_RATE.burst + 5):
        await _post(client, "/auth/passkey/options")
    lines = [r.getMessage() for r in caplog.records if "[RateLimit]" in r.getMessage()]
    assert len(lines) == 1
    assert "sign_in" in lines[0]
    assert CLIENT not in lines[0] and "198.51.100" not in lines[0] and "203.0.113" not in lines[0]


# ----------------------------------------------------------------------------------- the ASGI door

def _scope(path: str, address: str = CLIENT, method: str = "POST", extra: tuple = ()) -> dict:
    return {"type": "http", "method": method, "path": path, "client": ("10.0.0.1", 1234),
            "headers": [(b"x-forwarded-for", address.encode()), *extra]}


async def _no_body():
    return {"type": "http.request", "body": b"", "more_body": False}


async def _serve(asgi, path: str, address: str = CLIENT, method: str = "POST", extra: tuple = ()) -> int:
    sent: list = []

    async def send(message):
        sent.append(message)

    await asgi(_scope(path, address, method, extra), _no_body, send)
    starts = [m for m in sent if m["type"] == "http.response.start"]
    return starts[0]["status"] if starts else 200


def _wrapped():
    served: list = []

    async def inner(scope, receive, send):
        served.append(scope.get("path", scope["type"]))

    clock = Clock()
    limit = PublicRateLimit(TokenBucketLimiter(clock=clock, max_keys=100), TokenBucketLimiter(clock=clock, max_keys=5),
                            on_cloud_run=True)
    return limit.wrap_asgi(inner), served


async def test_client_registration_is_limited_at_the_asgi_door():
    asgi, served = _wrapped()
    burst = PUBLIC_LIMITS[RouteClass.CLIENT_REGISTRATION].burst
    statuses = [await _serve(asgi, "/register") for _ in range(burst + 1)]
    assert statuses == [200] * burst + [429]
    assert served == ["/register"] * burst


@pytest.mark.parametrize("path", ["/mcp", "/drive-mcp", "/.well-known/oauth-authorization-server", "/health",
                                  "/auth/passkey/options"])
async def test_the_asgi_door_passes_resources_metadata_and_quart_paths(path):
    """MCP resources carry a bearer token and metadata is static; Quart's own paths are its hook's to limit."""
    asgi, served = _wrapped()
    statuses = {await _serve(asgi, path) for _ in range(SIGN_IN_RATE.burst * 3)}
    assert statuses == {200}
    assert len(served) == SIGN_IN_RATE.burst * 3


async def test_the_asgi_door_passes_lifespan():
    asgi, served = _wrapped()
    await asgi({"type": "lifespan"}, _no_body, _no_body)
    assert served == ["lifespan"]


# ----------------------------------------------------------------------------------- preflights, ceilings, header lines

_PREFLIGHT = ((b"origin", b"https://client.example"), (b"access-control-request-method", b"POST"))
_REGISTRATION_BURST = PUBLIC_LIMITS[RouteClass.CLIENT_REGISTRATION].burst


async def test_an_options_call_without_preflight_headers_is_limited_at_the_asgi_door():
    """The SDK's CORS middleware answers only a real preflight; any other OPTIONS reaches the registration handler."""
    asgi, served = _wrapped()
    statuses = [await _serve(asgi, "/register", method="OPTIONS") for _ in range(_REGISTRATION_BURST + 1)]
    assert statuses == [200] * _REGISTRATION_BURST + [429]
    assert len(served) == _REGISTRATION_BURST


@pytest.mark.parametrize("missing", [0, 1])
async def test_an_options_call_with_one_preflight_header_is_still_counted(missing):
    asgi, _ = _wrapped()
    one = (_PREFLIGHT[1 - missing],)
    statuses = [await _serve(asgi, "/register", method="OPTIONS", extra=one) for _ in range(_REGISTRATION_BURST + 1)]
    assert statuses[-1] == 429


async def test_a_real_preflight_passes_at_the_asgi_door():
    asgi, served = _wrapped()
    statuses = {await _serve(asgi, "/register", method="OPTIONS", extra=_PREFLIGHT)
                for _ in range(_REGISTRATION_BURST * 3)}
    assert statuses == {200}
    assert len(served) == _REGISTRATION_BURST * 3


async def test_the_quart_hook_counts_a_bare_options_and_passes_a_real_preflight():
    app, _ = _app()
    client = app.test_client()
    preflight = {"Origin": "https://client.example", "Access-Control-Request-Method": "POST",
                 "X-Forwarded-For": CLIENT}
    for _ in range(SIGN_IN_RATE.burst + 1):
        assert (await client.options("/auth/passkey/options", headers=preflight)).status_code != 429
    bare = [(await client.options("/auth/passkey/options", headers={"X-Forwarded-For": CLIENT})).status_code
            for _ in range(SIGN_IN_RATE.burst + 1)]
    assert bare[-1] == 429 and 429 not in bare[:-1]


async def test_registration_has_an_all_clients_ceiling_a_refused_client_does_not_drain():
    asgi, _ = _wrapped()
    ceiling = ALL_CLIENTS_LIMITS[RouteClass.CLIENT_REGISTRATION].burst
    flood = [await _serve(asgi, "/register", CLIENT) for _ in range(_REGISTRATION_BURST * 5)]
    assert flood.count(200) == _REGISTRATION_BURST          # the rest refused by the client's own bucket
    others = [await _serve(asgi, "/register", f"2001:db8:{n:x}::1") for n in range(ceiling - _REGISTRATION_BURST + 1)]
    assert others == [200] * (ceiling - _REGISTRATION_BURST) + [429]


async def test_the_all_clients_ceiling_never_touches_another_class():
    asgi, _ = _wrapped()
    for n in range(ALL_CLIENTS_LIMITS[RouteClass.CLIENT_REGISTRATION].burst + 1):
        await _serve(asgi, "/register", f"198.51.100.{n}")
    assert await _serve(asgi, "/token", "198.51.100.250") == 200


async def test_a_forged_extra_header_line_does_not_change_the_bucket():
    """Every header line is read, joined in order; the bucket is the rightmost entry of the last line."""
    app, _ = _app()
    client = app.test_client()
    for _ in range(SIGN_IN_RATE.burst):
        await _post(client, "/auth/passkey/options")
    forged = Headers([("X-Forwarded-For", "198.51.100.77"), ("X-Forwarded-For", f"198.51.100.250, {CLIENT}")])
    assert (await client.post("/auth/passkey/options", headers=forged)).status_code == 429
    asgi, _ = _wrapped()
    for _ in range(_REGISTRATION_BURST):
        await _serve(asgi, "/register")
    two_lines = ((b"x-forwarded-for", b"198.51.100.77"),)
    sent: list = []

    async def send(message):
        sent.append(message)

    scope = _scope("/register")
    scope["headers"] = [*two_lines, *scope["headers"]]
    await asgi(scope, _no_body, send)
    assert sent[0]["status"] == 429
