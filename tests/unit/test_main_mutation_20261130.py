"""`main()` wires the Cabinet verifier and the MCP components from the graph (mutants 5982714a, 6657efa8, 1a5e2c6c)."""
from typing import Any, List

import pytest

import main
from tests.unit.test_main_wiring_values import _instrumented_boot

pytestmark = pytest.mark.slow


async def test_verifier_and_mcp_get_the_graphs_objects(monkeypatch, caplog):
    built: List[tuple] = []
    real = main.CabinetSessionVerifier

    class Recording(real):  # type: ignore[valid-type, misc]
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            built.append((args, kwargs))

    monkeypatch.setattr(main, "CabinetSessionVerifier", Recording)
    booted = await _instrumented_boot(monkeypatch, caplog)

    [(args, kwargs)] = built
    assert args[0] is booted.app.session_service and args[1] is booted.app.device_sessions
    [(mcp_kwargs, _)] = booted.mcp_builds
    assert mcp_kwargs["effective_config"] == booted.app.container.config_service.effective_for
