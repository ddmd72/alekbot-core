"""`ProjectKeepaliveScheduler` (decisions/project_cache_keepalive.md): the real `GcpTaskQueue` over the Cloud Tasks client
fake that refuses a repeated name; assertions are on the tasks created. The interval comes from the frame, which the
adapters fill (`LLMPort.cache_keepalive_s`): Claude's long lifetime 55 minutes, OpenAI's 30-minute retention 25, none for
Gemini and Grok."""
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

import pytest

from src.adapters.claude_adapter import ClaudeAdapter
from src.adapters.openai_adapter import OpenAIAdapter
from src.domain.llm import CacheLifetime
from src.domain.project import ProjectTurn, RequestFrame, TurnKind
from src.domain.project_keepalive import KEEPALIVE_DEADLINE_S, KEEPALIVE_TASK, KeepalivePing
from src.services.project_keepalive_scheduler import ProjectKeepaliveScheduler
from tests.support.recording_task_queue import make_task_queue

USER, SLUG = "usr-1", "garden-shed"


def _turn(seq: int = 4, at: datetime | None = None) -> ProjectTurn:
    at = at or datetime.now(timezone.utc)
    return ProjectTurn(kind=TurnKind.OWNER, created_at=at, started_at=at, text="Alex wants the shed roof fixed",
                       answer="Roof first.", prompt_text="Roof first.", seq=seq, turn_id=f"C0SHED:{seq}")


def _frame(provider: str = "claude", model: str = "claude-opus-5-5", keepalive_s: int | None = 3300,
           generation: int | None = 1, seq: int = 4) -> RequestFrame:
    return RequestFrame(owner_seq=seq, provider=provider, model=model, thinking_effort="high", system_prompt="SYSTEM",
                        saved_at=datetime.now(timezone.utc), generation=generation, generation_key="lamp-orbit-fern",
                        keepalive_s=keepalive_s)


class Switch:
    def __init__(self) -> None:
        self.on = True

    def __call__(self) -> bool:
        return self.on


@pytest.fixture
def world():
    queue, client = make_task_queue()
    switch = Switch()
    return ProjectKeepaliveScheduler(queue, switch), client, switch


def _tasks(client) -> List[Dict[str, Any]]:
    out = []
    for request in client.create_task_requests:
        task = request["task"]
        out.append({"body": client.created_bodies()[len(out)], "deadline": task["dispatch_deadline"].seconds,
                    "delay": task["schedule_time"].seconds - time.time() if "schedule_time" in task else 0,
                    "name": task["name"]})
    return out


@pytest.mark.parametrize("adapter, model, interval", [
    (ClaudeAdapter(api_key="test-key"), "claude-opus-5-5", 55 * 60),
    (OpenAIAdapter(api_key="test-key"), "gpt-6.1-sol", 25 * 60),
])
async def test_an_owner_turn_enqueues_its_first_ping_at_the_providers_interval(world, adapter, model, interval):
    scheduler, client, _ = world
    keepalive_s = adapter.cache_keepalive_s(model, CacheLifetime.LONG)
    turn = _turn()
    assert await scheduler.after_owner_turn(USER, SLUG, turn, _frame(model=model, keepalive_s=keepalive_s))
    [task] = _tasks(client)
    body = {k: v for k, v in task["body"].items() if k != "task_type"}
    assert task["body"]["task_type"] == KEEPALIVE_TASK
    assert body == {"user_id": USER, "slug": SLUG, "generation": 1, "seq": 4, "provider": "claude", "model": model,
                    "interval_s": interval, "deadline": int((turn.created_at + timedelta(hours=2)).timestamp()),
                    "ping": 1}
    assert interval - 10 < task["delay"] <= interval and task["deadline"] == KEEPALIVE_DEADLINE_S


def test_the_providers_without_a_lifetime_to_extend_declare_no_interval():
    from src.adapters.gemini_adapter import GeminiAdapter
    from src.adapters.grok_adapter import GrokAdapter
    claude, openai = ClaudeAdapter(api_key="test-key"), OpenAIAdapter(api_key="test-key")
    assert claude.cache_keepalive_s("claude-opus-5-5", CacheLifetime.STANDARD) is None   # five-minute entries
    assert openai.cache_keepalive_s("gpt-5.4-mini", CacheLifetime.LONG) is None          # 24-hour retention
    assert GeminiAdapter.cache_keepalive_s(object.__new__(GeminiAdapter), "gemini-3-pro", CacheLifetime.LONG) is None
    assert GrokAdapter.cache_keepalive_s(object.__new__(GrokAdapter), "grok-5", CacheLifetime.LONG) is None


@pytest.mark.parametrize("frame", [None, _frame(keepalive_s=None), _frame(generation=None)])
async def test_a_turn_without_a_frame_an_interval_or_a_generation_enqueues_nothing(world, frame):
    scheduler, client, _ = world
    assert await scheduler.after_owner_turn(USER, SLUG, _turn(), frame) is False
    assert client.create_task_requests == []


async def test_with_the_kill_switch_off_nothing_is_enqueued(world):
    scheduler, client, switch = world
    switch.on = False
    assert await scheduler.after_owner_turn(USER, SLUG, _turn(), _frame()) is False
    ping = KeepalivePing.first(user_id=USER, slug=SLUG, generation=1, seq=4, provider="claude",
                               model="claude-opus-5-5", interval_s=3300, turn_at=datetime.now(timezone.utc))
    assert await scheduler.next_ping(ping) is False
    assert client.create_task_requests == [] and scheduler.enabled() is False


async def test_the_chain_continues_at_the_same_interval_until_the_deadline(world):
    scheduler, client, _ = world
    now = datetime.now(timezone.utc)
    first = KeepalivePing.first(user_id=USER, slug=SLUG, generation=1, seq=4, provider="claude",
                                model="claude-opus-5-5", interval_s=3300, turn_at=now)
    assert await scheduler.next_ping(first)          # 55 min from now is before now + 2 h
    second = first.next()
    late = second.model_copy(update={"deadline": int(now.timestamp()) + 3300 - 5})
    assert await scheduler.next_ping(late) is False   # the next one would fall after the deadline
    [task] = _tasks(client)
    assert task["body"]["ping"] == 2 and 3290 < task["delay"] <= 3300


async def test_one_ping_index_of_one_owner_turn_is_one_task_name(world):
    scheduler, client, _ = world
    turn, frame = _turn(), _frame()
    assert await scheduler.after_owner_turn(USER, SLUG, turn, frame)
    assert await scheduler.after_owner_turn(USER, SLUG, turn, frame)     # a redelivered turn: the queue refuses it
    assert await scheduler.after_owner_turn(USER, SLUG, _turn(seq=5), _frame(seq=5))
    tasks = _tasks(client)
    assert len(tasks) == 2 and tasks[0]["name"] != tasks[1]["name"]
    assert [t["body"]["seq"] for t in tasks] == [4, 5]


async def test_a_failed_enqueue_is_logged_and_never_raised(world, monkeypatch, caplog):
    scheduler, client, _ = world

    def refuse(request, **kwargs):
        raise RuntimeError("queue unavailable")

    monkeypatch.setattr(client, "create_task", refuse)
    assert await scheduler.after_owner_turn(USER, SLUG, _turn(), _frame()) is False
    assert any("not enqueued" in r.getMessage() and r.levelname == "WARNING" for r in caplog.records)


@pytest.mark.parametrize("adapter, model, last", [
    (ClaudeAdapter(api_key="test-key"), "claude-opus-5-5", 1),     # one ping at 0:55 keeps the cache to 1:55
    (OpenAIAdapter(api_key="test-key"), "gpt-6.1-sol", 4),         # 0:25, 0:50, 1:15, 1:40 keep it to 2:10
])
async def test_the_chain_ends_where_the_cache_schedule_ends_it(world, adapter, model, last):
    scheduler, client, _ = world
    interval = adapter.cache_keepalive_s(model, CacheLifetime.LONG)
    ping = KeepalivePing.first(user_id=USER, slug=SLUG, generation=1, seq=4, provider="p", model=model,
                               interval_s=interval, turn_at=datetime.now(timezone.utc))
    chained = [await scheduler.next_ping(ping.model_copy(update={"ping": index})) for index in range(1, last + 2)]
    assert chained == [True] * (last - 1) + [False, False]
    assert [t["body"]["ping"] for t in _tasks(client)] == list(range(2, last + 1))
