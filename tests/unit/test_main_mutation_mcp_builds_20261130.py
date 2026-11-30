"""`main()` hands the drive and tasks MCP builders the graph's and the MCP components' objects.

Kills the wire-drop mutants 85612e3c (drive: inactive_users), 172d5dde (tasks: user_repo), 429a1ed8 (tasks:
whitelist_repo), a963793d (tasks: alert_sink) and f5551b01 (tasks: inactive_users).
"""
from typing import Any, Dict, List

import pytest

import main
from tests.unit.test_main_wiring_values import _instrumented_boot

pytestmark = pytest.mark.slow


async def test_drive_and_tasks_builders_get_the_graphs_objects(monkeypatch, caplog):
    drive_calls: List[Dict[str, Any]] = []
    tasks_calls: List[Dict[str, Any]] = []
    drive_real, tasks_real = main.build_drive_mcp_or_none, main.build_tasks_mcp_or_none

    def drive(*args: Any, **kwargs: Any) -> Any:
        drive_calls.append(kwargs)
        return drive_real(*args, **kwargs)

    async def tasks(*args: Any, **kwargs: Any) -> Any:
        tasks_calls.append(kwargs)
        return await tasks_real(*args, **kwargs)

    monkeypatch.setattr(main, "build_drive_mcp_or_none", drive)
    monkeypatch.setattr(main, "build_tasks_mcp_or_none", tasks)
    booted = await _instrumented_boot(monkeypatch, caplog)

    [(_, components)] = booted.mcp_builds
    assert components.inactive_users is not None
    [drive_kwargs] = drive_calls
    assert drive_kwargs["inactive_users"] is components.inactive_users
    [tasks_kwargs] = tasks_calls
    assert tasks_kwargs["inactive_users"] is components.inactive_users
    assert tasks_kwargs["user_repo"] is booted.app.user_repo is not None
    assert tasks_kwargs["whitelist_repo"] is booted.app.whitelist_repo is not None
    assert tasks_kwargs["alert_sink"] is booted.app.alert_sink is not None
