"""The engine's two `/worker` task types in the production graph (COACHING_PLATFORM_RFC §5.4.1; P13), sent through the
blueprint main.py serves: with the registration taken back the platform is dark (the tick and the day task post nothing
and touch no claim), and the day task, whose payload names its user, is refused for a locked user at the
`/worker` entry point (CABINET_DEVICE_SESSIONS_RFC §7.8) before it runs. The tick names no user; it reads each user
fresh and skips an inactive one (`test_coaching_day_tick.py`)."""
from pathlib import Path
from typing import Optional

import pytest
from quart import Quart

from src.domain.user import InactiveReason
from src.web.main_service_routes import create_main_service_blueprint
from tests.support.cloud_tasks_fake import FakeCloudTasksClient
from tests.support.prod_graph import ACCOUNT_ID, USER_ID, build, prod_graph  # noqa: F401  (the fixture)
from tests.support.shipped_coaching_types import take_registration_back

pytestmark = pytest.mark.slow       # builds and starts the production graph

ROOT = Path(__file__).resolve().parents[3]
DAY_PAYLOAD = {"task_type": "coaching_day", "user_id": USER_ID, "account_id": ACCOUNT_ID, "slug": "toy-drills",
               "day": "2027-03-08"}


@pytest.fixture
async def dark_graph(monkeypatch):
    """The production graph as built with no coaching type registered."""
    take_registration_back(monkeypatch)
    graph = await build(monkeypatch)
    try:
        yield graph
    finally:
        await graph.app.shutdown()


def _app(graph) -> Quart:
    async def open_gate(_: Optional[str]) -> bool:
        return True

    app = Quart("worker")
    app.register_blueprint(create_main_service_blueprint(
        graph.app.worker_handler, open_gate, static_dir=str(ROOT / "src/web/static"),
        inactive_users=graph.app.inactive_users))
    return app


async def test_with_no_type_registered_both_task_types_run_dark(dark_graph):
    client = _app(dark_graph).test_client()
    tick = await client.post("/worker", json={"task_type": "coaching_day_tick"})
    day = await client.post("/worker", json=DAY_PAYLOAD)
    assert (tick.status_code, await tick.get_json()) == (200, {"skipped": "no_coaching_type"})
    assert (day.status_code, await day.get_json()) == (200, {"skipped": "no_coaching_type"})
    bodies = [b for c in FakeCloudTasksClient.instances for b in c.created_bodies()]
    assert not [b for b in bodies if b.get("task_type") == "coaching_day"]          # the tick enqueued nothing


async def test_a_locked_users_day_task_is_refused_at_the_worker_entry_point(prod_graph):  # noqa: F811
    user = await prod_graph.app.user_repo.get_user(USER_ID)
    user.is_active, user.inactive_reason = False, InactiveReason.DURESS
    await prod_graph.app.user_repo.update_user_fields(user, ("is_active", "inactive_reason"))
    response = await _app(prod_graph).test_client().post("/worker", json=DAY_PAYLOAD)
    assert (response.status_code, await response.get_json()) == (200, {"skipped": "user_inactive"})


CHECK_PAYLOAD = {"task_type": "coaching_plan_check", "user_id": USER_ID, "slug": "toy-drills", "check": "val-1"}


async def test_with_no_type_registered_the_plan_check_runs_dark(dark_graph):
    """P15: a plan check that arrives makes no call (§5.3.6)."""
    response = await _app(dark_graph).test_client().post("/worker", json=CHECK_PAYLOAD)
    assert (response.status_code, await response.get_json()) == (200, {"skipped": "no_coaching_type"})


async def test_a_locked_users_plan_check_is_refused_at_the_worker_entry_point(prod_graph):  # noqa: F811
    user = await prod_graph.app.user_repo.get_user(USER_ID)
    user.is_active, user.inactive_reason = False, InactiveReason.DURESS
    await prod_graph.app.user_repo.update_user_fields(user, ("is_active", "inactive_reason"))
    response = await _app(prod_graph).test_client().post("/worker", json=CHECK_PAYLOAD)
    assert (response.status_code, await response.get_json()) == (200, {"skipped": "user_inactive"})
