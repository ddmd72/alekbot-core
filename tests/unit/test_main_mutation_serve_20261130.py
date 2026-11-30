"""`main()` hands the tasks MCP the graph's authorization service and binds hypercorn per environment.

Kills wire-drop mutants aff95983 (`authorization_service=None` into `build_tasks_mcp_or_none`) and 199905ef
(`hypercorn_config.bind = None`).
"""
from typing import Any, List

import pytest

import main
from tests.unit.test_main_wiring_values import _instrumented_boot

pytestmark = pytest.mark.slow


async def test_tasks_mcp_gets_the_mcp_authorization_service(monkeypatch, caplog):
    """Mutant aff95983: the tasks MCP resource must receive the same OAuth authorization service as /mcp."""
    seen: List[dict] = []
    real = main.build_tasks_mcp_or_none

    async def recording(**kwargs: Any) -> Any:
        seen.append(kwargs)
        return await real(**kwargs)

    monkeypatch.setattr(main, "build_tasks_mcp_or_none", recording)
    booted = await _instrumented_boot(monkeypatch, caplog)

    [kwargs] = seen
    [(_, components)] = booted.mcp_builds
    assert components.authorization_service is not None
    assert kwargs["authorization_service"] is components.authorization_service


@pytest.mark.parametrize("on_cloud_run, expected", [(True, ["0.0.0.0:8080"]), (False, ["127.0.0.1:8080"])])
async def test_hypercorn_binds_per_environment(monkeypatch, caplog, on_cloud_run, expected):
    """Mutant 199905ef: the served config's bind is the Cloud Run interface or loopback, never None."""
    import hypercorn.config as hypercorn_config

    configs: List[Any] = []
    real = hypercorn_config.Config

    class Recording(real):  # type: ignore[valid-type, misc]
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            if on_cloud_run:
                monkeypatch.setenv("K_SERVICE", "alek-bot-dev")
            else:
                monkeypatch.delenv("K_SERVICE", raising=False)
            configs.append(self)

    monkeypatch.setattr(hypercorn_config, "Config", Recording)
    await _instrumented_boot(monkeypatch, caplog)

    [config] = configs
    assert config.bind == expected
