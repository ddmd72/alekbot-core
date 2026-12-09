"""The drive fallback alert is per user and day (USER_DRIVE_INDEXING_RFC §25.4.5): its mark lives in the user's month
usage document, so a user's connections share it, and it needs a dollar floor besides the share."""
from typing import List

import pytest

from src.adapters.in_memory_drive_index_repo import InMemoryDriveIndexRepository
from src.domain import drive_index as di
from src.domain.drive_enrichment import ModelUsageMonth
from src.domain.drive_index import DriveSyncState
from src.services.drive_sync_scheduler_service import DriveSyncSchedulerService
from tests.support.drive_connection_service_fake import connection
from tests.support.drive_connection_repo import FakeDriveConnectionRepository
from tests.unit.services.drive_index_fakes import Clock, FakeQueue, legacy_account


class Alerts:
    def __init__(self) -> None:
        self.posts: List[str] = []

    async def post(self, text: str) -> None:
        self.posts.append(text)


@pytest.fixture
def env():
    clock = Clock()
    repo = InMemoryDriveIndexRepository()
    alerts = Alerts()
    connections = FakeDriveConnectionRepository()
    for cid in ("c1", "c2"):
        connections.connections[("u", cid)] = connection("u", cid, provider_account=legacy_account("u"))
        repo.states[cid] = DriveSyncState(user_id="u", connection_id=cid, created_at=clock.now,
                                          last_success_at=clock.now, applied_versions=dict(di.CURRENT_VERSIONS),
                                          described_grew_at=clock.now)
    svc = DriveSyncSchedulerService(repo=repo, queue=FakeQueue(), connections=connections, notifier=None,
                                    alert_sink=alerts, clock=clock)
    return svc, repo, alerts, clock


def _fallback_posts(alerts: Alerts) -> List[str]:
    return [p for p in alerts.posts if "fallback" in p]


def _seed(repo, clock, total: float, fallback: float, **kw) -> str:
    day = clock.now.date().isoformat()
    repo.usage[("u", clock.now.strftime("%Y-%m"))] = ModelUsageMonth(daily={day: (total, fallback)}, **kw)
    return day


async def test_two_connections_of_one_user_post_one_alert_per_day(env):
    svc, repo, alerts, clock = env
    day = _seed(repo, clock, 0.40, 0.30)
    await svc.fan_out()
    assert len(_fallback_posts(alerts)) == 1
    assert repo.usage[("u", clock.now.strftime("%Y-%m"))].fallback_alerted_day == day
    await svc.fan_out()
    assert len(_fallback_posts(alerts)) == 1


async def test_a_share_over_half_below_the_dollar_floor_does_not_alert(env):
    svc, repo, alerts, clock = env
    _seed(repo, clock, 0.08, 0.06)
    await svc.fan_out()
    assert not _fallback_posts(alerts)
    assert repo.usage[("u", clock.now.strftime("%Y-%m"))].fallback_alerted_day == ""


async def test_the_floor_met_with_a_share_at_most_half_does_not_alert(env):
    svc, repo, alerts, clock = env
    _seed(repo, clock, 1.00, 0.40)
    await svc.fan_out()
    assert not _fallback_posts(alerts)


async def test_a_mark_from_an_earlier_day_does_not_suppress_today(env):
    svc, repo, alerts, clock = env
    _seed(repo, clock, 0.40, 0.30, fallback_alerted_day="2000-01-01")
    await svc.fan_out()
    assert len(_fallback_posts(alerts)) == 1
