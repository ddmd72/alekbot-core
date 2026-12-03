"""`ProjectKeepaliveTask` (decisions/project_cache_keepalive.md): every reason a delivery sends nothing, the one ping, the
chain that follows a hit and ends at its deadline, a miss or a failure.

The world is real below the ping call: `FirestoreProjectStore` and `FirestoreLongTurnRegistry` on `kit_db`, the real
`ProjectKeepaliveScheduler` over the real `GcpTaskQueue` and the Cloud Tasks client fake that refuses a repeated name.
The ping call (`run_ping`, the agent in production) is scripted; assertions are on its calls, the tasks created, the
stored project and the one `[ProjectKeepalive]` line."""
import logging
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

import pytest

from src.adapters.firestore_long_turn_registry import FirestoreLongTurnRegistry
from src.adapters.firestore_project_store import FirestoreProjectStore
from src.domain.agent import AgentResponse
from src.domain.llm import UsageMetadata
from src.domain.long_turn import LongTurnRecord
from src.domain.project import (
    Project, ProjectArchive, ProjectExecutionSetting, ProjectTurnDraft, TurnKind,
)
from src.domain.project_keepalive import (
    KEEPALIVE_NO_FRAME, KEEPALIVE_NO_PROJECT, KEEPALIVE_STALE_FRAME, KEEPALIVE_TASK, KEEPALIVE_TURN_MISSING,
    KeepalivePing,
)
from src.domain.user import PerformanceTier
from src.services.project_keepalive_scheduler import ProjectKeepaliveScheduler
from src.services.project_keepalive_task import ProjectKeepaliveTask
from tests.support.recording_task_queue import make_task_queue

INDEXES_FILE = Path(__file__).resolve().parents[3] / "config" / "firestore.indexes.json"
PROJECTS, TURNS = "eval_projects", "eval_long_turns"
USER, ACCOUNT, SLUG, CHANNEL = "usr-1", "acc-1", "garden-shed", "C0SHED"
HIT = UsageMetadata(prompt_tokens=12, cache_read_tokens=41_000, cache_creation_tokens=40, completion_tokens=0)
# An OpenAI ping (30-minute retention, pinged at 25): its chain holds a successor after the first ping, which Claude's
# (one hour, pinged at 55) does not (`project_cache_schedule`).
OPENAI = {"provider": "openai", "model": "gpt-6.1-sol", "interval_s": 1500}
MISS = UsageMetadata(prompt_tokens=12, cache_read_tokens=0, cache_creation_tokens=41_000, completion_tokens=0)


class Switch:
    def __init__(self) -> None:
        self.on = True

    def __call__(self) -> bool:
        return self.on


class World:
    def __init__(self, kit_db) -> None:
        self.db = kit_db(indexes=INDEXES_FILE, groups={PROJECTS: "development_projects",
                                                       TURNS: "development_long_turns"})
        self.store = FirestoreProjectStore(self.db, PROJECTS)
        self.long_turns = FirestoreLongTurnRegistry(self.db, TURNS)
        self.queue, self.client = make_task_queue()
        self.switch = Switch()
        self.scheduler = ProjectKeepaliveScheduler(self.queue, self.switch)
        self.profile: Optional[Any] = SimpleNamespace(is_active=True, account_id=ACCOUNT)
        self.answers: List[Any] = []
        self.calls: List[Dict[str, Any]] = []
        self.task = ProjectKeepaliveTask(store=self.store, users=SimpleNamespace(get_user=self._get_user),
                                         long_turns=self.long_turns, scheduler=self.scheduler,
                                         run_ping=self._run_ping)

    async def _get_user(self, user_id: str):
        return self.profile if user_id == USER else None

    async def _run_ping(self, user_id, account_id, slug, seq, generation) -> AgentResponse:
        self.calls.append({"user_id": user_id, "account_id": account_id, "slug": slug, "seq": seq,
                           "generation": generation})
        if not self.answers:
            raise AssertionError("an unscripted ping")
        answer = self.answers.pop(0)
        if isinstance(answer, UsageMetadata):
            return AgentResponse.success(task_id="t", agent_id="project_keepalive_agent_usr-1", result=answer)
        return answer

    async def create(self) -> None:
        assert await self.store.create_project(Project(
            user_id=USER, slug=SLUG, template="goal", created_at=datetime.now(timezone.utc),
            execution=ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE),
            provenance_key="amber-falcon-river"), state_snapshot="# Shed")
        assert await self.store.set_bound_channel(USER, SLUG, CHANNEL)

    async def owner_turn(self) -> int:
        now = datetime.now(timezone.utc)
        assert await self.store.mark_owner_turn_started(USER, SLUG, now)
        turn = await self.store.append_turn(USER, SLUG, ProjectTurnDraft(
            kind=TurnKind.OWNER, created_at=now, started_at=now, text="Alex wants the shed roof fixed",
            answer="Roof first.", prompt_text="Roof first."), f"turn-{now.timestamp()}")
        assert turn is not None
        return turn.seq

    def ping(self, seq: int, **over: Any) -> Dict[str, Any]:
        base = KeepalivePing.first(user_id=USER, slug=SLUG, generation=0, seq=seq, provider="claude",
                                   model="claude-opus-5-5", interval_s=3300, turn_at=datetime.now(timezone.utc))
        return {"task_type": KEEPALIVE_TASK, **base.model_copy(update=over).to_payload()}

    def enqueued(self) -> List[Dict[str, Any]]:
        return [body for task_type, body in self.client.worker_tasks() if task_type == KEEPALIVE_TASK]


@pytest.fixture
async def world(kit_db):
    w = World(kit_db)
    await w.create()
    return w


def _line(caplog) -> str:
    [line] = [r.getMessage() for r in caplog.records
              if r.getMessage().startswith("[ProjectKeepalive] user=") and r.levelno == logging.INFO]
    return line


async def test_a_ping_of_the_last_owner_turn_is_sent_and_the_next_one_is_enqueued(world, caplog):
    caplog.set_level(logging.INFO)
    seq = await world.owner_turn()
    world.answers = [HIT]
    before = await world.store.get_project(USER, SLUG)

    body, status = await world.task(world.ping(seq, **OPENAI), {})   # Claude's chain ends at its first ping

    assert (status, body) == (200, {"status": "pinged"})
    assert world.calls == [{"user_id": USER, "account_id": ACCOUNT, "slug": SLUG, "seq": seq, "generation": 0}]
    [nxt] = world.enqueued()
    assert nxt["ping"] == 2 and nxt["seq"] == seq and nxt["interval_s"] == 1500
    assert await world.store.get_project(USER, SLUG) == before          # nothing stored
    assert _line(caplog) == (f"[ProjectKeepalive] user=usr-1 slug={SLUG} gen=0 seq={seq} ping=1 provider=openai "
                             f"status=pinged read=41000 written=40 uncached=12 next=yes")


async def test_a_hit_whose_next_ping_would_fall_after_the_deadline_ends_the_chain(world):
    seq = await world.owner_turn()
    world.answers = [HIT]
    deadline = int(time.time()) + 1500 - 10                            # the schedule holds ping 3; the deadline ends it
    body, _ = await world.task(world.ping(seq, deadline=deadline, ping=2, **OPENAI), {})
    assert body == {"status": "pinged"} and world.enqueued() == []


async def test_a_ping_past_its_deadline_sends_nothing(world):
    seq = await world.owner_turn()
    body, status = await world.task(world.ping(seq, deadline=int(time.time()) - 1, ping=3), {})
    assert (status, body) == (200, {"status": "past_deadline"}) and world.calls == [] and world.enqueued() == []


async def test_with_the_kill_switch_off_a_queued_ping_sends_nothing(world):
    seq = await world.owner_turn()
    world.switch.on = False
    body, _ = await world.task(world.ping(seq), {})
    assert body == {"status": "disabled"} and world.calls == [] and world.enqueued() == []


@pytest.mark.parametrize("profile", [None, SimpleNamespace(is_active=False, account_id=ACCOUNT),
                                     SimpleNamespace(is_active=True, account_id=None)])
async def test_an_unknown_inactive_or_accountless_user_gets_no_ping(world, profile):
    seq = await world.owner_turn()
    world.profile = profile
    body, _ = await world.task(world.ping(seq), {})
    assert body == {"status": "user_inactive"} and world.calls == []


async def test_a_project_that_is_gone_closed_or_unbound_gets_no_ping(world):
    seq = await world.owner_turn()
    body, _ = await world.task(world.ping(seq, slug="other-shed"), {})
    assert body == {"status": "no_project"}

    assert await world.store.set_bound_channel(USER, SLUG, None)
    body, _ = await world.task(world.ping(seq), {})
    assert body == {"status": "unbound"}

    await world.store.archive_project(USER, SLUG, ProjectArchive(outcome="dropped",
                                                                 archived_at=datetime.now(timezone.utc)))
    body, _ = await world.task(world.ping(seq), {})
    assert body == {"status": "archived"} and world.calls == []


async def test_a_ping_of_another_generation_gets_no_ping(world):
    seq = await world.owner_turn()
    body, _ = await world.task(world.ping(seq, generation=1), {})
    assert body == {"status": "stale_generation"} and world.calls == []


async def test_a_later_owner_turn_stored_or_under_way_supersedes_the_ping(world):
    seq = await world.owner_turn()
    later = await world.owner_turn()
    body, _ = await world.task(world.ping(seq), {})
    assert body == {"status": "superseded"}

    assert await world.store.mark_owner_turn_started(USER, SLUG, datetime.now(timezone.utc) + timedelta(seconds=1))
    body, _ = await world.task(world.ping(later), {})
    assert body == {"status": "superseded"} and world.calls == []


async def test_a_running_long_turn_of_the_user_holds_the_ping(world):
    seq = await world.owner_turn()
    now = time.time()
    await world.long_turns.start(LongTurnRecord(turn_id="slack:Ev1", user_id=USER, session_id=f"{USER}:{CHANNEL}",
                                                title="price the roofing felt", started_at=now, heartbeat_at=now))
    body, _ = await world.task(world.ping(seq), {})
    assert body == {"status": "long_turn_active"} and world.calls == []


@pytest.mark.parametrize("code, status", [
    (KEEPALIVE_NO_FRAME, "stale_frame"), (KEEPALIVE_STALE_FRAME, "stale_frame"),
    (KEEPALIVE_TURN_MISSING, "stale_frame"), (KEEPALIVE_NO_PROJECT, "no_project"),
])
async def test_a_ping_the_agent_refused_without_a_call_ends_the_chain(world, code, status):
    seq = await world.owner_turn()
    world.answers = [AgentResponse.failure(task_id="t", agent_id="a", error=f"{code}: detail")]
    body, _ = await world.task(world.ping(seq), {})
    assert body == {"status": status} and world.enqueued() == []


async def test_a_failed_call_ends_the_chain_with_a_2xx(world):
    seq = await world.owner_turn()
    world.answers = [AgentResponse.failure(task_id="t", agent_id="a", error="LLMServerError: overloaded")]
    body, status = await world.task(world.ping(seq), {})
    assert (status, body) == (200, {"status": "failed"}) and world.enqueued() == []


async def test_a_ping_that_missed_the_cache_ends_the_chain(world, caplog):
    caplog.set_level(logging.INFO)
    seq = await world.owner_turn()
    world.answers = [MISS]
    body, _ = await world.task(world.ping(seq), {})
    assert body == {"status": "missed"} and world.enqueued() == []
    assert "status=missed read=0 written=41000" in _line(caplog)


async def test_a_redelivered_ping_enqueues_its_successor_once(world):
    seq = await world.owner_turn()
    world.answers = [HIT, HIT]
    payload = world.ping(seq, **OPENAI)                                 # a ping whose chain has a successor
    await world.task(payload, {})
    await world.task(payload, {})
    assert len(world.enqueued()) == 1


@pytest.mark.parametrize("payload", [{"task_type": KEEPALIVE_TASK}, {"task_type": KEEPALIVE_TASK, "user_id": USER},
                                     {"task_type": KEEPALIVE_TASK, "slug": "Not A Slug"}])
async def test_a_malformed_payload_is_refused_with_400(world, payload):
    body, status = await world.task(payload, {})
    assert status == 400 and "error" in body and world.calls == []
